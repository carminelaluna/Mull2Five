"""
tournament_access.py — Chi può fare cosa su un torneo.

Il ruolo di una persona in un torneo (organizzatore, capojudge, judge) e i
controlli che i router fanno prima di lasciar toccare qualcosa.
"""
import re

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from backend.app.models import (
    Event,
    EventStaff,
    Location,
    Registration,
    StaffRole,
    StoreMember,
    Tournament,
    TournamentStaff,
    TournamentStatus,
    User,
    UserRole,
)
from backend.app.schemas import (
    StaffOut,
)
from backend.app.services.stores import can_create_tournaments, can_organize, store_role

# Dal piu forte al piu debole: serve a scegliere quando un utente ha due
# incarichi, uno sul torneo e uno sull'evento che lo contiene.
_STAFF_RANK = {StaffRole.HEAD_JUDGE: 3, StaffRole.SCOREKEEPER: 2, StaffRole.JUDGE: 1}

# Un numero più lungo di nove cifre non sta nella colonna, e PostgreSQL darebbe errore.
_NUMBER = re.compile(r"[0-9]{1,9}")
_CODE = re.compile(r"[a-z0-9]{1,16}")


def tournament_by_ref(ref: str, db: Session) -> Tournament | None:
    """Il torneo scritto in un link: con il codice, o con il numero dei link di
    prima del 15/12/2026 (QR già stampati, email già partite, motori di ricerca)."""
    if _NUMBER.fullmatch(ref):
        return db.get(Tournament, int(ref))
    if _CODE.fullmatch(ref):
        return db.scalar(select(Tournament).where(Tournament.public_id == ref))
    return None


def staff_role(tournament_id: int, user_id: int, db: Session) -> str | None:
    """Incarico giudicante dell'utente su questo torneo, None se non è nello staff.

    Conta anche la nomina sull'evento che contiene il torneo: a un weekend il
    capojudge si nomina una volta e vale su tutte le tappe. Se qualcuno ha due
    incarichi diversi vince il piu alto — una nomina non puo togliere poteri.
    """
    roles = [
        db.scalar(
            select(TournamentStaff.role).where(
                TournamentStaff.tournament_id == tournament_id,
                TournamentStaff.user_id == user_id,
            )
        )
    ]
    event_id = db.scalar(select(Tournament.event_id).where(Tournament.id == tournament_id))
    if event_id:
        roles.append(
            db.scalar(
                select(EventStaff.role).where(
                    EventStaff.event_id == event_id, EventStaff.user_id == user_id
                )
            )
        )
    found = [r for r in roles if r]
    return max(found, key=lambda r: _STAFF_RANK.get(r, 0)) if found else None


def judges_among(user_ids: list[int], tournament: Tournament, db: Session) -> set[int]:
    """Chi fra questi arbitra il torneo."""
    return tournament_judges(tournament, db) & set(user_ids)


def tournament_judges(tournament: Tournament, db: Session) -> set[int]:
    """Chi arbitra il torneo, con la stessa regola di `staff_role`."""
    rows = list(db.execute(select(TournamentStaff.user_id, TournamentStaff.role).where(
        TournamentStaff.tournament_id == tournament.id)))
    if tournament.event_id:
        rows += db.execute(select(EventStaff.user_id, EventStaff.role).where(
            EventStaff.event_id == tournament.event_id))
    highest: dict[int, StaffRole] = {}
    for user_id, role in rows:
        highest[user_id] = max(highest.get(user_id, role), role, key=lambda r: _STAFF_RANK.get(r, 0))
    return {user_id for user_id, role in highest.items() if role in JUDGES}


def is_tournament_staff(tournament_id: int, user_id: int, db: Session) -> bool:
    return staff_role(tournament_id, user_id, db) is not None


def tournament_role(tournament: Tournament, user: User, db: Session) -> str:
    """Che cosa è questo utente su questo torneo, dal più potente al meno potente."""
    if owns_tournament(tournament, user, db):
        return "organizer"
    role = staff_role(tournament.id, user.id, db)
    if role:
        return role
    is_registered = db.scalar(
        select(func.count(Registration.id)).where(
            Registration.tournament_id == tournament.id,
            Registration.player_id == user.id,
        )
    )
    return "player" if is_registered else "none"


def load_tournament_for_staff(tournament_id: int, user: User, db: Session) -> Tournament:
    """Torneo accessibile da organizzatore proprietario O capojudge O judge.

    Capojudge e judge hanno gli stessi poteri di campo — forzare un risultato, dare
    penalità, allungare il tempo di un tavolo — ma non possono eliminare il torneo
    né vedere i pagamenti (quelli restano dietro load_owned_tournament). Quello che
    distingue il capojudge è la nomina dei judge: vedi load_tournament_for_staff_admin.
    """
    tournament = db.scalar(
        select(Tournament)
        .where(Tournament.id == tournament_id)
        .options(selectinload(Tournament.rounds))
    )
    if not tournament:
        raise HTTPException(status_code=404, detail="Torneo non trovato")
    if owns_tournament(tournament, user, db):
        return tournament
    if is_tournament_staff(tournament_id, user.id, db):
        return tournament
    raise HTTPException(status_code=404, detail="Torneo non trovato")


def visible_tournament(tournament_id: int, user: User | None, db: Session) -> Tournament:
    """Il torneo per una rotta che risponde a chiunque. Una bozza la vede solo chi ci
    lavora: per gli altri è come se non esistesse."""
    tournament = db.get(Tournament, tournament_id)
    if not tournament or (tournament.status == TournamentStatus.DRAFT and not (
        user and (owns_tournament(tournament, user, db) or is_tournament_staff(tournament.id, user.id, db))
    )):
        raise HTTPException(status_code=404, detail="Torneo non trovato")
    return tournament


def owns_tournament(tournament: Tournament, user: User, db: Session) -> bool:
    """Proprietario del torneo, dell'evento che lo contiene, o nello staff del
    negozio che lo organizza. Mai un giocatore: chi non è più organizzatore
    perde anche i tornei che aveva creato."""
    if not can_organize(user):
        return False
    if tournament.organizer_id == user.id:
        return True
    if store_role(user.id, tournament.organization_id, db):
        return True
    if not tournament.event_id:
        return False
    return db.scalar(
        select(Event.organizer_id).where(Event.id == tournament.event_id)
    ) == user.id


def tournament_managers(tournament: Tournament, db: Session) -> list[User]:
    """Le persone per cui `owns_tournament` è vero, admin del sito a parte: chi lo ha
    creato, chi tiene l'evento che lo contiene, lo staff del negozio."""
    ids = {tournament.organizer_id}
    if tournament.event_id:
        ids.add(db.scalar(select(Event.organizer_id).where(Event.id == tournament.event_id)))
    if tournament.organization_id:
        ids.update(db.scalars(select(StoreMember.user_id).where(
            StoreMember.organization_id == tournament.organization_id)))
    ids.discard(None)
    return list(db.scalars(
        select(User).where(User.id.in_(ids), User.role.in_([UserRole.ORGANIZER, UserRole.ADMIN]),
                           User.is_active.is_(True)).order_by(User.id)
    ))


def load_tournament_for_head_judge(
    tournament_id: int, user: User, db: Session
) -> tuple[Tournament, bool]:
    """Torneo accessibile all'organizzatore proprietario o al capojudge.

    È il livello di chi comanda la sala: comporre lo staff e far scorrere i round.
    I judge semplici restano fuori — arbitrano i tavoli, non decidono la struttura
    del torneo. Il bool dice se chi chiama è il proprietario."""
    tournament = db.get(Tournament, tournament_id)
    if not tournament:
        raise HTTPException(status_code=404, detail="Torneo non trovato")
    if owns_tournament(tournament, user, db):
        return tournament, True
    if staff_role(tournament_id, user.id, db) == StaffRole.HEAD_JUDGE:
        return tournament, False
    raise HTTPException(status_code=404, detail="Torneo non trovato")


def ensure_tournament_live(tournament: Tournament) -> None:
    """Un torneo chiuso non ha più round da far scorrere: niente timer, niente
    estensioni. Senza questo un restart resuscitava l'ends_at che la chiusura azzera,
    e il display in negozio ripartiva a contare su un torneo finito."""
    if tournament.status in {TournamentStatus.COMPLETED, TournamentStatus.CANCELLED}:
        raise HTTPException(status_code=409, detail="Il torneo è chiuso")


def ensure_head_judge_seat_free(
    tournament_id: int, db: Session, exclude_staff_id: int | None = None
) -> None:
    """Di capojudge ce n'è uno solo: la catena di comando deve essere inequivocabile."""
    stmt = select(TournamentStaff.id).where(
        TournamentStaff.tournament_id == tournament_id,
        TournamentStaff.role == StaffRole.HEAD_JUDGE,
    )
    if exclude_staff_id is not None:
        stmt = stmt.where(TournamentStaff.id != exclude_staff_id)
    if db.scalar(stmt):
        raise HTTPException(
            status_code=409,
            detail="C'è già un capojudge: rimuovilo o degradalo a judge prima di nominarne un altro",
        )


# Chi decide sui tavoli. Lo scorekeeper no: conferma quello che un altro ha visto.
JUDGES = {StaffRole.HEAD_JUDGE, StaffRole.JUDGE}


def ensure_not_judge(tournament_id: int, user_id: int, db: Session) -> None:
    """Chi arbitra un torneo non ci gioca: si segnerebbe da solo il risultato."""
    if staff_role(tournament_id, user_id, db) in JUDGES:
        raise HTTPException(status_code=409, detail="Chi arbitra questo torneo non può giocarci")


def _is_playing(user_id: int, db: Session, *where) -> bool:
    return db.scalar(
        select(Registration.id).join(Tournament, Tournament.id == Registration.tournament_id)
        .where(Registration.player_id == user_id, Registration.dropped.is_(False), *where).limit(1)
    ) is not None


def ensure_not_player(tournament_id: int, user_id: int, role: str, db: Session) -> None:
    """Il contrario: chi è iscritto non si nomina arbitro. Chi si è ritirato sì."""
    if role in JUDGES and _is_playing(user_id, db, Tournament.id == tournament_id):
        raise HTTPException(status_code=409, detail="È iscritto a questo torneo: chi gioca non può arbitrare")


def ensure_not_player_in_event(event_id: int, user_id: int, role: str, db: Session) -> None:
    """La nomina sulla manifestazione vale su tutte le tappe ancora da finire."""
    if role in JUDGES and _is_playing(
        user_id, db, Tournament.event_id == event_id,
        Tournament.status.not_in([TournamentStatus.COMPLETED, TournamentStatus.CANCELLED]),
    ):
        raise HTTPException(status_code=409, detail="È iscritto a una tappa: chi gioca non può arbitrare")


def staff_out(staff: TournamentStaff, user: User) -> StaffOut:
    return StaffOut(
        id=staff.id, user_id=user.id, role=staff.role,
        display_name=user.display_name, email=user.email,
    )


def load_owned_tournament(tournament_id: int, organizer: User, db: Session) -> Tournament:
    tournament = db.scalar(
        select(Tournament)
        .where(Tournament.id == tournament_id)
        .options(selectinload(Tournament.rounds))  # pairings non servono qui
    )
    if not tournament or not owns_tournament(tournament, organizer, db):
        raise HTTPException(status_code=404, detail="Torneo non trovato")
    return tournament


def check_can_create(user: User, organization_id: int | None, db: Session) -> None:
    if not can_create_tournaments(user, organization_id, db):
        raise HTTPException(status_code=403, detail="I tornei del negozio li crea solo il titolare")


def load_registration_for_tournament(tournament_id: int, registration_id: int, db: Session) -> Registration:
    registration = db.scalar(
        select(Registration)
        .where(Registration.id == registration_id, Registration.tournament_id == tournament_id)
        .options(
            selectinload(Registration.player),
            selectinload(Registration.decklists),
            selectinload(Registration.decklist_revisions),
            selectinload(Registration.payment),
        )
    )
    if not registration:
        raise HTTPException(status_code=404, detail="Iscrizione non trovata")
    return registration


def check_location(location_id: int | None, organizer: User, db: Session) -> None:
    """La sede dev'essere del negozio di chi organizza: non si gioca a casa d'altri."""
    if not location_id:
        return
    from backend.app.routers.tags import org_id_for

    location = db.get(Location, location_id)
    if not location or location.organization_id != org_id_for(organizer, db):
        raise HTTPException(status_code=404, detail="Sede non trovata")
