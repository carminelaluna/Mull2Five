"""
tournament_exports.py — Quello che di un torneo si porta via: calendario, QR, report ufficiale, CSV.
"""
import io
from datetime import UTC, datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from backend.app.core.clock import local_zone
from backend.app.core.csv_text import SafeWriter
from backend.app.db import get_db
from backend.app.games import get_game
from backend.app.models import (
    Registration,
    Round,
    Tournament,
    TournamentStatus,
    User,
)
from backend.app.routers.site import site_url
from backend.app.schemas import (
    OfficialReportOut,
    OfficialReportRowOut,
)
from backend.app.security import get_current_user, require_organizer
from backend.app.services.pairings import (
    calculate_standings,
)
from backend.app.services.registration_qr import KINDS, qr_image, registration_url
from backend.app.services.tournament_access import (
    load_owned_tournament,
    load_tournament_for_staff,
)

router = APIRouter(prefix="/tournaments", tags=["tournaments"])


def _ical_escape(value: str) -> str:
    """RFC 5545, 3.3.11. L'a capo va scritto: una descrizione su due righe
    rompeva il file, e il calendario lo rifiutava."""
    escaped = value.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;")
    return "\\n".join(escaped.splitlines())


def _ical_fold(line: str) -> str:
    """Le righe oltre i 75 byte vanno spezzate, mai a metà di un carattere."""
    out, size = [], 0
    for char in line:
        width = len(char.encode())
        if size + width > 74:
            out.append("\r\n ")
            size = 1
        out.append(char)
        size += width
    return "".join(out)


# Quanto dura un evento sul calendario: la fine vera non la sa nessuno.
ICAL_HOURS = 4


def _ical_when(tournament: Tournament) -> list[str]:
    """Con l'ora, se c'è, nel fuso del negozio; senza, il giorno intero."""
    if not tournament.start_time:
        return [f"DTSTART;VALUE=DATE:{tournament.starts_on:%Y%m%d}"]
    begins = datetime.combine(tournament.starts_on, time.fromisoformat(tournament.start_time), tzinfo=local_zone())
    return [f"DT{name}:{moment.astimezone(UTC):%Y%m%dT%H%M%SZ}"
            for name, moment in (("START", begins), ("END", begins + timedelta(hours=ICAL_HOURS)))]


def tournament_to_vevent(tournament: Tournament, link: str = "") -> str:
    """`link` va anche nella descrizione: Google Calendar non mostra il campo URL."""
    description = "\n".join(part for part in (tournament.description or tournament.format, link) if part)
    return "".join(f"{_ical_fold(line)}\r\n" for line in (
        "BEGIN:VEVENT",
        f"UID:mull2five-tournament-{tournament.id}@mull2five",
        f"DTSTAMP:{datetime.now(UTC):%Y%m%dT%H%M%SZ}",
        *_ical_when(tournament),
        f"SUMMARY:{_ical_escape(tournament.name)} ({_ical_escape(tournament.format)})",
        f"LOCATION:{_ical_escape(tournament.place)}",
        f"DESCRIPTION:{_ical_escape(description)}",
        *([f"URL:{link}"] if link else []),
        "END:VEVENT",
    ))


def ical(events: list[str], name: str = "") -> str:
    title = f"{_ical_fold(f'X-WR-CALNAME:{_ical_escape(name)}')}\r\n" if name else ""
    return f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Mull2Five//IT\r\n{title}{''.join(events)}END:VCALENDAR\r\n"


def official_report(tournament: Tournament, db: Session) -> OfficialReportOut:
    game = get_game(tournament.game)
    ids = dict(db.execute(
        select(Registration.id, Registration.wizards_account).where(Registration.tournament_id == tournament.id)
    ).all())
    done = tournament.status == TournamentStatus.COMPLETED
    rows = [
        OfficialReportRowOut(
            position=row.position, registration_id=row.registration_id, name=row.name,
            publisher_id=(ids.get(row.registration_id) or "").strip(), record=row.record, points=row.points,
            invited=done and row.position <= tournament.invites,
        )
        for row in calculate_standings(tournament.id, db)
    ]
    return OfficialReportOut(
        tournament_id=tournament.id, name=tournament.name, format=tournament.format,
        starts_on=tournament.starts_on, status=tournament.status, event_type=tournament.event_type,
        sanction_id=tournament.sanction_id, sanction_label=game.sanction_label,
        publisher_id_label=game.publisher_id_label, players=len(rows),
        rounds=db.scalar(select(func.count(Round.id)).where(Round.tournament_id == tournament.id)) or 0,
        invites=tournament.invites, rows=rows, missing_ids=[row.name for row in rows if not row.publisher_id],
    )


@router.get("/{tournament_id}/official-report", response_model=OfficialReportOut)
def get_official_report(
    tournament_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> OfficialReportOut:
    """Il report per l'editore: classifica con gli ID dei giocatori e gli inviti."""
    return official_report(load_tournament_for_staff(tournament_id, user, db), db)


@router.get("/{tournament_id}/official-report.csv")
def official_report_csv(
    tournament_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> Response:
    report = official_report(load_tournament_for_staff(tournament_id, user, db), db)
    buffer = io.StringIO()
    writer = SafeWriter(buffer, delimiter=";")
    writer.writerow(["Posizione", "Giocatore", report.publisher_id_label, "Record", "Punti", "Invito"])
    for row in report.rows:
        writer.writerow([row.position, row.name, row.publisher_id, row.record, row.points, "sì" if row.invited else ""])
    name = f"report-{report.sanction_id or tournament_id}.csv".replace(" ", "-")
    return Response(content=buffer.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/{tournament_id}/ical")
def tournament_ical(tournament_id: int, db: Session = Depends(get_db)) -> Response:
    """File .ics per 'Aggiungi al calendario' — pubblico."""
    tournament = db.get(Tournament, tournament_id)
    if not tournament or tournament.status in {TournamentStatus.CANCELLED, TournamentStatus.DRAFT}:
        raise HTTPException(status_code=404, detail="Torneo non trovato")
    return Response(
        content=ical([tournament_to_vevent(tournament)]),
        media_type="text/calendar",
        headers={"Content-Disposition": f'attachment; filename="torneo-{tournament_id}.ics"'},
    )


@router.get("/{tournament_id}/registration-qr.{kind}")
def registration_qr(
    tournament_id: int, kind: str, request: Request, download: bool = False, da: str = "",
    db: Session = Depends(get_db),
) -> Response:
    """Il QR che apre l'iscrizione al torneo, da stampare o condividere — pubblico.

    Pubblico come la pagina a cui porta: contiene solo il suo indirizzo. Anche su una
    bozza, che chi organizza stampa prima di pubblicare: il QR lo chiede un <img>, che
    non dice chi è entrato, e della bozza non rivela niente.
    """
    if kind not in KINDS:
        raise HTTPException(status_code=404, detail="Formato non disponibile: svg o png")
    tournament = db.get(Tournament, tournament_id)
    if not tournament or tournament.status == TournamentStatus.CANCELLED:
        raise HTTPException(status_code=404, detail="Torneo non trovato")
    headers = {"Cache-Control": "public, max-age=3600"}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="iscrizione-torneo-{tournament_id}.{kind}"'
    return Response(
        content=qr_image(registration_url(site_url(request), tournament.ref, da), kind),
        media_type=KINDS[kind], headers=headers,
    )


@router.get("/calendar/feed.ics")
def calendar_feed(db: Session = Depends(get_db)) -> Response:
    """Feed iCal di tutti i tornei pubblicati — da far seguire ai regular."""
    tournaments = db.scalars(
        select(Tournament).where(
            Tournament.status.in_([TournamentStatus.PUBLISHED, TournamentStatus.RUNNING])
        )
    ).all()
    body = ical([tournament_to_vevent(t) for t in tournaments], name="Mull2Five — Tornei")
    return Response(content=body, media_type="text/calendar")


@router.get("/{tournament_id}/export.csv")
def export_results_csv(
    tournament_id: int,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> Response:
    """Export CSV iscritti + risultati round per round (per Wizards EventLink)."""
    tournament = load_owned_tournament(tournament_id, organizer, db)
    registrations = db.scalars(
        select(Registration)
        .where(Registration.tournament_id == tournament_id)
        .options(joinedload(Registration.player), joinedload(Registration.entry_option))
    ).all()
    tickets = any(r.entry_option for r in registrations)   # senza biglietti il foglio è quello di sempre
    reg_names = {r.id: r.player.display_name for r in registrations}

    rounds = db.scalars(
        select(Round)
        .where(Round.tournament_id == tournament_id)
        .options(selectinload(Round.pairings))
        .order_by(Round.number)
    ).all()

    buffer = io.StringIO()
    writer = SafeWriter(buffer)
    writer.writerow(["# Torneo", tournament.name, tournament.format, str(tournament.starts_on)])
    writer.writerow([])
    writer.writerow(["## Iscritti"])
    writer.writerow(["Nome", "Wizards Account", "Archetipo", "Check-in", "Drop", "Waitlist", *(["Biglietto"] if tickets else [])])
    for reg in registrations:
        writer.writerow([
            reg.player.display_name, reg.wizards_account, reg.archetype,
            "si" if reg.checked_in else "no",
            "si" if reg.dropped else "no",
            "si" if reg.waitlisted else "no",
            *([reg.entry_option.name if reg.entry_option else ""] if tickets else []),
        ])
    writer.writerow([])
    writer.writerow(["## Risultati"])
    four = tournament.table_size > 2
    writer.writerow(["Round", "Tavolo", "Posto 1", "Posto 2", "Posto 3", "Posto 4", "Vincitore"] if four else
                    ["Round", "Tavolo", "Giocatore A", "Giocatore B", "Risultato", "Games A", "Games B", "Pareggi"])
    for rnd in rounds:
        for p in sorted(rnd.pairings, key=lambda x: x.table_number):
            if four:
                names = [reg_names.get(rid, "?") for rid in p.seated_ids]
                names += ["BYE"] * (len(names) == 1)
                writer.writerow([rnd.number, p.table_number, *(names + ["", ""])[:4],
                                 "Patta" if p.result == "D" else reg_names.get(p.winner_id, "")])
                continue
            writer.writerow([
                rnd.number, p.table_number,
                reg_names.get(p.player_a_registration_id, "?"),
                reg_names.get(p.player_b_registration_id, "BYE") if p.player_b_registration_id else "BYE",
                p.result, p.match_wins_a, p.match_wins_b, p.draws,
            ])

    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="torneo-{tournament_id}-risultati.csv"'},
    )
