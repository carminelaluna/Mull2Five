"""
my_tournaments.py — I tornei visti da una persona: quelli che organizza e quelli che gioca.

Gli elenchi di chi è entrato (organizzati, iscrizioni, storico), il profilo
pubblico di un giocatore, e gli avvisi e i conti di tutti i tornei insieme.
Va incluso prima di tournaments.py: `/mine` non deve finire in `/{tournament_id}`.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from backend.app.db import get_db
from backend.app.models import (
    Event,
    EventStaff,
    Payment,
    PaymentStatus,
    Registration,
    Tournament,
    TournamentStaff,
    TournamentStatus,
    User,
    UserRole,
)
from backend.app.schemas import (
    EloOut,
    MyRegistrationOut,
    OrganizedTournamentRow,
    PlayerBreakdownRow,
    PlayerHistoryRowOut,
    PlayerPublicProfileOut,
    TournamentOut,
    TournamentReportOut,
    WarningOut,
)
from backend.app.security import get_current_user, require_organizer
from backend.app.services.elo import my_elo
from backend.app.services.pairings import (
    calculate_standings,
)
from backend.app.services.registrations import (
    counts_as_registered,
    registered_count,
)
from backend.app.services.stores import (
    can_organize,
    managed_tournaments,
)
from backend.app.services.tournament_views import (
    registration_out,
    tournament_with_counts,
)
from backend.app.services.warnings import build_context, tournament_warnings

router = APIRouter(prefix="/tournaments", tags=["tournaments"])


@router.get("/mine", response_model=list[TournamentOut])
def my_tournaments(
    working: bool = False,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> list[TournamentOut]:
    """I tornei di chi chiama. Con `working` solo quelli in cui lavora (li gestisce
    o è nello staff): back-office e Regia non elencano quelli che gioca soltanto."""
    # I propri, quelli del negozio e quelli dentro i propri eventi.
    organizer_stmt = select(Tournament).where(can_organize(user), or_(
        managed_tournaments(user, db),
        Tournament.event_id.in_(select(Event.id).where(Event.organizer_id == user.id)),
    ))
    registered_stmt = (
        select(Tournament)
        .join(Registration)
        .where(Registration.player_id == user.id)
        .distinct()
    )
    # Senza questa terza query un capojudge/judge non troverebbe il torneo che deve
    # arbitrare: non lo organizza e non ci è iscritto. La nomina può stare sulla
    # manifestazione e valere per tutte le tappe, come in `staff_role`.
    staff_stmt = select(Tournament).where(or_(
        Tournament.id.in_(select(TournamentStaff.tournament_id).where(TournamentStaff.user_id == user.id)),
        Tournament.event_id.in_(select(EventStaff.event_id).where(EventStaff.user_id == user.id)),
    ))
    managed = {item.id for item in db.scalars(organizer_stmt).all()}
    ids = set(managed)
    if not working:
        ids.update(item.id for item in db.scalars(registered_stmt).all())
    ids.update(item.id for item in db.scalars(staff_stmt).all())
    if not ids:
        return []
    links = dict(db.execute(select(Tournament.id, Tournament.online_link).where(Tournament.id.in_(ids))).all())
    return [
        t.model_copy(update={"can_manage": t.id in managed, "online_link": links.get(t.id) or ""})
        for t in tournament_with_counts(
            select(Tournament).where(Tournament.id.in_(ids)), db, private_events=working)
    ]


@router.get("/me/registrations", response_model=list[MyRegistrationOut])
def my_registrations_list(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[MyRegistrationOut]:
    """Le iscrizioni di chi chiama, con il loro torneo: una richiesta sola.
    Prima la pagina chiedeva tutti i tornei e poi la propria iscrizione a uno a
    uno: con molti tornei erano centinaia di richieste, e il limite per IP le
    bloccava."""
    registrations = db.scalars(
        select(Registration)
        .where(Registration.player_id == user.id)
        .options(
            joinedload(Registration.player),
            joinedload(Registration.decklists),
            joinedload(Registration.payment),
            joinedload(Registration.tournament),
        )
    ).unique().all()
    if not registrations:
        return []
    ids = {reg.tournament_id for reg in registrations}
    tournaments = {t.id: t for t in tournament_with_counts(select(Tournament).where(Tournament.id.in_(ids)), db)}
    rows = [
        MyRegistrationOut(tournament=tournaments[reg.tournament_id], registration=registration_out(reg))
        for reg in registrations
        if reg.tournament_id in tournaments and not _cancelled_before_start(reg, reg.tournament)
    ]
    # I tornei più vicini per primi, come li legge la pagina.
    rows.sort(key=lambda row: (row.tournament.starts_on, row.tournament.start_time or ""), reverse=True)
    return rows


def _cancelled_before_start(registration: Registration, tournament: Tournament) -> bool:
    """Annullata (o ritirata dal negozio) prima che il torneo cominci: non è più
    tra i suoi tornei. Resta una riga solo se c'era un pagamento, per i conti.
    Chi si ritira a torneo in corso invece lo vede ancora, con "Ritirato".

    Un torneo con pagamenti non si cancella, si annulla (delete_tournament): chi
    era ancora iscritto lo vede "Annullato", chi aveva già annullato no.
    """
    return registration.dropped and tournament.status in {TournamentStatus.PUBLISHED, TournamentStatus.CANCELLED}


@router.get("/me/history", response_model=list[PlayerHistoryRowOut])
def my_history(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[PlayerHistoryRowOut]:
    """Storico tornei del giocatore: piazzamento, record e punti per ogni torneo giocato."""
    regs = db.scalars(
        select(Registration)
        .where(Registration.player_id == user.id)
        .options(joinedload(Registration.tournament))
    ).all()
    rows: list[PlayerHistoryRowOut] = []
    for reg in regs:
        t = reg.tournament
        if not t:
            continue
        placement = None
        record = ""
        points = 0
        # Calcola piazzamento solo per tornei iniziati/conclusi
        if t.status in {TournamentStatus.RUNNING, TournamentStatus.COMPLETED}:
            standings = calculate_standings(t.id, db)
            mine = next((s for s in standings if s.registration_id == reg.id), None)
            if mine:
                placement = mine.position
                record = mine.record
                points = mine.points
        rows.append(PlayerHistoryRowOut(
            tournament_id=t.id, public_id=t.public_id, tournament_name=t.name, starts_on=t.starts_on,
            format=t.format, status=t.status, placement=placement, record=record, points=points,
        ))
    rows.sort(key=lambda r: str(r.starts_on), reverse=True)
    return rows


@router.get("/me/elo", response_model=EloOut)
def read_my_elo(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> EloOut:
    """Il proprio Elo. Mai nel profilo pubblico: è una pagina che legge chiunque."""
    return my_elo(user, db)


@router.get("/players/{public_id}/public-history", response_model=PlayerPublicProfileOut)
def player_public_history(
    public_id: str,
    db: Session = Depends(get_db),
) -> PlayerPublicProfileOut:
    """Profilo pubblico di un giocatore: storico e statistiche aggregate, calcolate
    solo dai tornei con classifica pubblica. Nessuna autenticazione richiesta.

    Si cerca per identificativo pubblico, non per email: un link condiviso non
    rivela l'indirizzo di nessuno e non si può chiedere "questa email gioca?"."""
    player = db.scalar(select(User).where(User.public_id == public_id))
    if not player:
        raise HTTPException(status_code=404, detail="Giocatore non trovato")
    regs = db.scalars(
        select(Registration)
        .where(Registration.player_id == player.id)
        .options(joinedload(Registration.tournament))
    ).all()
    rows: list[PlayerHistoryRowOut] = []
    tot_pts = wins = draws = losses = 0
    # Record per formato e per archetipo: {etichetta: [tornei, V, P, S]}.
    per_format: dict[str, list[int]] = {}
    per_archetype: dict[str, list[int]] = {}
    for reg in regs:
        t = reg.tournament
        if not t or not t.standings_public:
            continue
        if t.status not in {TournamentStatus.RUNNING, TournamentStatus.COMPLETED}:
            continue
        standings = calculate_standings(t.id, db)
        mine = next((s for s in standings if s.registration_id == reg.id), None)
        if not mine:
            continue
        # calculate_standings scrive il record come "vittorie/sconfitte/pareggi"
        # (services/standings.py), non V/P/S: letto nell'ordine sbagliato, il
        # profilo mostrava le sconfitte come patte.
        try:
            w, ls, d = (int(x) for x in str(mine.record).split("/"))
        except (ValueError, AttributeError):
            w = d = ls = 0
        wins += w
        draws += d
        losses += ls
        tot_pts += mine.points
        # Il mazzo si dice quando si possono vedere le liste: a torneo in corso un avversario
        # leggerebbe qui che cosa ha davanti.
        shown = t.status == TournamentStatus.COMPLETED and t.decklists_public
        archetype = reg.archetype.strip() if shown else ""
        for conto, etichetta in ((per_format, t.format), (per_archetype, archetype)):
            if not etichetta:
                continue   # l'archetipo spesso non c'è: non si inventa una riga "senza nome"
            riga = conto.setdefault(etichetta, [0, 0, 0, 0])
            riga[0] += 1
            riga[1] += w
            riga[2] += d
            riga[3] += ls
        rows.append(PlayerHistoryRowOut(
            tournament_id=t.id, tournament_name=t.name, starts_on=t.starts_on,
            format=t.format, status=t.status, placement=mine.position,
            record=mine.record, points=mine.points, event_type=t.event_type,
            invited=t.status == TournamentStatus.COMPLETED and mine.position <= t.invites,
        ))
    rows.sort(key=lambda r: str(r.starts_on), reverse=True)

    # Tornei organizzati (pubblicati/in corso/conclusi) — sezione profilo organizzatore.
    organized: list[OrganizedTournamentRow] = []
    org_tournaments = db.scalars(
        select(Tournament)
        .where(
            Tournament.organizer_id == player.id,
            Tournament.status.in_([
                TournamentStatus.PUBLISHED, TournamentStatus.RUNNING, TournamentStatus.COMPLETED,
            ]),
        )
        .order_by(Tournament.starts_on.desc())
    ).all()
    for t in org_tournaments:
        count = registered_count(t.id, db)
        organized.append(OrganizedTournamentRow(
            tournament_id=t.id, public_id=t.public_id, name=t.name, format=t.format, starts_on=t.starts_on,
            status=t.status, registered_players=count,
        ))

    return PlayerPublicProfileOut(
        display_name=player.display_name, public_id=player.public_id,
        # Chi tiene il sito non si indica a tutti: per la pagina è un organizzatore.
        role=UserRole.ORGANIZER if player.role == UserRole.ADMIN else player.role,
        tournaments_played=len(rows), total_points=tot_pts,
        wins=wins, draws=draws, losses=losses, rows=rows, organized=organized,
        by_format=_breakdown(per_format), by_archetype=_breakdown(per_archetype),
    )


def _breakdown(conti: dict[str, list[int]]) -> list[PlayerBreakdownRow]:
    """Da {etichetta: [tornei, V, P, S]} alle righe ordinate per win rate.

    In cima chi vince di più, ma a parità di percentuale prima chi ha giocato di
    più: un 100% su un match solo non deve scavalcare un 100% su dieci."""
    righe = [
        PlayerBreakdownRow(
            label=etichetta, tournaments=tornei, wins=w, draws=d, losses=ls,
            win_rate=round(w / (w + d + ls) * 100, 1) if (w + d + ls) else 0.0,
        )
        for etichetta, (tornei, w, d, ls) in conti.items()
    ]
    righe.sort(key=lambda r: (-r.win_rate, -r.tournaments, r.label))
    return righe


@router.get("/warnings/mine", response_model=dict[int, list[WarningOut]])
def my_warnings(
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> dict[int, list[WarningOut]]:
    """Gli avvisi di tutti i propri tornei aperti, in una chiamata: la lista
    eventi mostra il contatore su ogni scheda."""
    tournaments = db.scalars(
        select(Tournament).where(
            managed_tournaments(organizer, db),
            Tournament.status.not_in([TournamentStatus.COMPLETED, TournamentStatus.CANCELLED]),
        )
    ).all()
    ctx = build_context(list(tournaments), db)
    found = {t.id: tournament_warnings(t, ctx) for t in tournaments}
    return {tid: items for tid, items in found.items() if items}


@router.get("/reports/mine", response_model=list[TournamentReportOut])
def my_reports(
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> list[TournamentReportOut]:
    """Report incassi/presenze per tutti i tornei dell'organizzatore.

    L'incasso è la somma dei pagamenti, non i paganti per la quota piena: con
    i codici sconto quel conto dava più di quanto si era preso."""
    tournaments = db.scalars(
        select(Tournament).where(managed_tournaments(organizer, db))
    ).all()
    ids = [t.id for t in tournaments]
    registered = dict(db.execute(
        select(Registration.tournament_id, func.count(Registration.id))
        .where(Registration.tournament_id.in_(ids), counts_as_registered())
        .group_by(Registration.tournament_id)
    ).all()) if ids else {}
    income = {tid: (count, cents or 0) for tid, count, cents in db.execute(
        select(Registration.tournament_id, func.count(Payment.id), func.sum(Payment.amount_cents))
        .join(Payment, Payment.registration_id == Registration.id)
        .where(Registration.tournament_id.in_(ids), Payment.status == PaymentStatus.PAID)
        .group_by(Registration.tournament_id)
    ).all()} if ids else {}
    reports = []
    for tournament in tournaments:
        paid, cents = income.get(tournament.id, (0, 0))
        reports.append(TournamentReportOut(
            tournament_id=tournament.id,
            tournament_name=tournament.name,
            starts_on=tournament.starts_on,
            format=tournament.format,
            registrations=registered.get(tournament.id, 0),
            paid_count=paid,
            revenue_cents=cents,
            currency=tournament.currency,
        ))
    reports.sort(key=lambda r: r.starts_on, reverse=True)
    return reports
