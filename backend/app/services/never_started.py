"""
never_started.py — I tornei pubblicati che nessuno ha mai avviato.

Tre giorni dopo la data si cancellano, con iscritti e liste (29/12/2026). Prima
finivano fra i conclusi, e la home li mostrava come giocati, con zero risultati.
Se ci sono passati dei soldi restano fra gli annullati, perché le ricevute si
tengono: **da qui i soldi non si muovono mai** e ai giocatori non si scrive, perché
la serata può esserci stata altrove. I rimborsi li decide chi gestisce il torneo.

Il giorno prima lo si dice a chi lo gestisce, che è l'unico a sapere com'è andata:
se si è giocato altrove lo chiude lui, e resta fra i conclusi. Senza quell'avviso non
si cancella: una data scritta con l'anno sbagliato lo toglieva entro dieci minuti.
"""
from datetime import UTC, datetime, timedelta

from sqlalchemy import ColumnElement, and_, exists, or_, select, update
from sqlalchemy.orm import Session

from backend.app.core.cache import cache_invalidate
from backend.app.core.clock import local_today
from backend.app.models import (
    AuditLog,
    Notification,
    Round,
    Tournament,
    TournamentStatus,
    TournamentStructure,
)
from backend.app.services.audit import write_audit
from backend.app.services.inbox import event_url, notify
from backend.app.services.notifications import notify_never_started
from backend.app.services.tournament_access import tournament_managers
from backend.app.services.tournament_closing import erase_tournament, money_moved

# Chi ne inserisce uno già giocato ha gli stessi giorni per iscrivere e avviare.
REMOVE_AFTER_DAYS = 3
# Un giorno per accorgersene: il giro passa ogni dieci minuti, e non spacca il minuto.
NOTICE = timedelta(hours=23)
CLOSED_BY_SITE = "Mai avviato: chiuso dal sito"


def _waiting_since(days: int) -> ColumnElement[bool]:
    """Pubblicati, mai avviati, e passati `days` giorni sia dalla data sia da quando
    sono nati: uno inserito con una data vecchia spariva entro dieci minuti, mentre
    ci si iscrivevano i giocatori. Le bozze no: non le vede nessuno."""
    return (
        (Tournament.status == TournamentStatus.PUBLISHED)
        & (Tournament.starts_on <= local_today() - timedelta(days=days))
        & (Tournament.created_at < datetime.now(UTC) - timedelta(days=days))
    )


def _left_among_the_finished() -> ColumnElement[bool]:
    """Quelli che il sito metteva fra i conclusi fino al 29/12/2026. Se poi qualcuno li
    ha riaperti, decide lui. Scorciatoia: passato in produzione, si può togliere."""
    def logged(*what) -> ColumnElement[bool]:
        return exists().where(AuditLog.tournament_id == Tournament.id, *what)
    return and_(
        Tournament.status == TournamentStatus.COMPLETED,
        Tournament.structure != TournamentStructure.REGISTRATION_ONLY,
        ~exists().where(Round.tournament_id == Tournament.id),
        logged(AuditLog.action == "tournament_closed", AuditLog.detail == CLOSED_BY_SITE),
        ~logged(AuditLog.action == "tournament_reopened"),
    )


def remove_never_started(db: Session) -> int:
    """Toglie quelli a cui il tempo è finito. Ritorna quanti. Gira ogni dieci minuti."""
    removed = 0
    for tournament in db.scalars(
        select(Tournament).where(or_(_waiting_since(REMOVE_AFTER_DAYS), _left_among_the_finished()))
        .order_by(Tournament.id)
    ).all():
        tournament_id, name = tournament.id, tournament.name
        # "Solo iscrizioni" turni non ne ha: si chiude così, e non c'è niente da dire.
        planned = tournament.structure == TournamentStructure.REGISTRATION_ONLY
        managers = [user.id for user in tournament_managers(tournament, db)]
        if (tournament.status == TournamentStatus.PUBLISHED and not planned and managers
                and not _warned(tournament, db, NOTICE)):
            continue
        # Se proprio adesso qualcuno lo avvia, vince lui.
        done = db.execute(
            update(Tournament).where(Tournament.id == tournament_id, Tournament.status == tournament.status)
            .values(status=TournamentStatus.COMPLETED if planned else TournamentStatus.CANCELLED)
            .execution_options(synchronize_session=False)
        ).rowcount
        if not done:
            db.commit()
            continue
        kept = planned or money_moved(tournament, db)
        if kept:
            write_audit(db, tournament_id, tournament.organizer_id, "tournament_closed",
                        CLOSED_BY_SITE if planned else "Mai avviato, con delle quote: annullato dal sito")
        else:
            erase_tournament(tournament, db)
        db.commit()
        removed += 1
        for key in ("tournaments:", f"registrations:{tournament_id}", f"my-reg:{tournament_id}:",
                    f"public-display:{tournament_id}", f"standings:{tournament_id}"):
            cache_invalidate(key)
        if not planned:
            notify(db, managers, "cancelled", context=name, url=event_url(tournament_id) if kept else "")
    return removed


def warn_never_started(db: Session) -> int:
    """Avvisa chi gestisce i tornei che domani si cancellano. Una volta sola: lo dice
    la campanella, dove l'avviso resta. Ritorna per quanti tornei."""
    warned = 0
    for tournament in db.scalars(
        select(Tournament).where(
            _waiting_since(REMOVE_AFTER_DAYS - 1),
            Tournament.structure != TournamentStructure.REGISTRATION_ONLY)
        .order_by(Tournament.id)
    ).all():
        if _warned(tournament, db):
            continue
        managers = tournament_managers(tournament, db)
        if managers:
            notify_never_started(tournament, managers)
            warned += 1
    return warned


def _warned(tournament: Tournament, db: Session, ago: timedelta = timedelta()) -> bool:
    """Avvisato, almeno `ago` fa, da quando è passata questa data: spostato in avanti,
    si ricomincia."""
    return db.scalar(select(Notification.id).where(
        Notification.kind == "not_started",
        Notification.url == event_url(tournament.id),
        Notification.created_at <= datetime.now(UTC) - ago,
        Notification.created_at >= datetime.combine(tournament.starts_on, datetime.min.time(), tzinfo=UTC),
    ).limit(1)) is not None
