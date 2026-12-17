"""
never_started.py — I tornei pubblicati che nessuno ha mai avviato.

Un negozio può raccogliere qui le iscrizioni e fare i turni altrove: per il sito
quel torneo non parte mai. Prima, tre giorni dopo la data, si annullava da solo:
"torneo annullato" a tutti e le quote da restituire, anche se la serata c'era stata
(17/12/2026). Adesso, se qualcuno ci contava, va fra i conclusi: nessun rimborso e
nessun avviso ai giocatori. Si annulla solo quello senza iscritti, dove non c'è
niente da restituire: **da qui i soldi non si muovono mai**.

Il giorno prima lo si dice a chi lo gestisce, che è l'unico a sapere com'è andata:
se non si è giocato lo elimina, e allora sì che le quote tornano indietro.
"""
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import ColumnElement, exists, or_, select, update
from sqlalchemy.orm import Session

from backend.app.core.cache import cache_invalidate
from backend.app.core.clock import local_today
from backend.app.models import (
    Notification,
    Payment,
    PaymentStatus,
    Registration,
    Tournament,
    TournamentStatus,
    TournamentStructure,
)
from backend.app.services.audit import write_audit
from backend.app.services.inbox import event_url, notify
from backend.app.services.notifications import notify_never_started
from backend.app.services.tournament_access import tournament_managers

# Chi ne inserisce uno già giocato ha gli stessi giorni per iscrivere e avviare.
CLOSE_AFTER_DAYS = 3


def _waiting_since(days: int) -> ColumnElement[bool]:
    """Pubblicati, mai avviati, e passati `days` giorni sia dalla data sia da quando
    sono nati: uno inserito con una data vecchia spariva entro dieci minuti, mentre
    ci si iscrivevano i giocatori. Le bozze no: non le vede nessuno."""
    return (
        (Tournament.status == TournamentStatus.PUBLISHED)
        & (Tournament.starts_on < local_today() - timedelta(days=days))
        & (Tournament.created_at < datetime.now(UTC) - timedelta(days=days))
    )


def close_never_started(db: Session) -> int:
    """Chiude quelli a cui il tempo è finito. Ritorna quanti. Gira ogni dieci minuti."""
    has_players = exists().where(
        Registration.tournament_id == Tournament.id,
        or_(Registration.dropped.is_(False),
            exists().where(Payment.registration_id == Registration.id, Payment.status == PaymentStatus.PAID)),
    )
    closed = 0
    for tournament, expected in db.execute(
        select(Tournament, has_players).where(_waiting_since(CLOSE_AFTER_DAYS)).order_by(Tournament.id)
    ).all():
        # "Solo iscrizioni" turni non ne ha: si chiude così, e non c'è niente da dire.
        planned = tournament.structure == TournamentStructure.REGISTRATION_ONLY
        status = TournamentStatus.COMPLETED if expected or planned else TournamentStatus.CANCELLED
        # Se proprio adesso qualcuno lo avvia, vince lui.
        done = db.execute(
            update(Tournament).where(Tournament.id == tournament.id, Tournament.status == TournamentStatus.PUBLISHED)
            .values(status=status).execution_options(synchronize_session=False)
        ).rowcount
        if done:
            write_audit(db, tournament.id, tournament.organizer_id, "tournament_closed",
                        "Mai avviato: chiuso dal sito" if status == TournamentStatus.COMPLETED
                        else "Mai avviato e senza iscritti: annullato dal sito")
        db.commit()
        if not done:
            continue
        closed += 1
        for key in ("tournaments:", f"registrations:{tournament.id}", f"my-reg:{tournament.id}:",
                    f"public-display:{tournament.id}", f"standings:{tournament.id}"):
            cache_invalidate(key)
        if planned:
            continue
        kind, detail = ("not_started", "closed") if status == TournamentStatus.COMPLETED else ("cancelled", "")
        notify(db, [user.id for user in tournament_managers(tournament, db)], kind,
               context=tournament.name, detail=detail, url=event_url(tournament.id))
    return closed


def warn_never_started(db: Session) -> int:
    """Avvisa chi gestisce i tornei che domani si chiudono. Una volta sola: lo dice
    la campanella, dove l'avviso resta. Ritorna per quanti tornei."""
    warned = 0
    for tournament in db.scalars(
        select(Tournament).where(
            _waiting_since(CLOSE_AFTER_DAYS - 1), ~_waiting_since(CLOSE_AFTER_DAYS),
            Tournament.structure != TournamentStructure.REGISTRATION_ONLY)
        .order_by(Tournament.id)
    ).all():
        if _already_warned(tournament.id, tournament.starts_on, db):
            continue
        managers = tournament_managers(tournament, db)
        if managers:
            notify_never_started(tournament, managers)
            warned += 1
    return warned


def _already_warned(tournament_id: int, starts_on: date, db: Session) -> bool:
    """Avvisato da quando è passata questa data: spostato in avanti, si ricomincia."""
    return db.scalar(select(Notification.id).where(
        Notification.kind == "not_started",
        Notification.url == event_url(tournament_id),
        Notification.created_at >= datetime.combine(starts_on, datetime.min.time(), tzinfo=UTC),
    ).limit(1)) is not None
