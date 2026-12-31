"""
tournament_closing.py — Tornei che si fermano senza essere giocati, e posti che scadono.

Annullare restituendo le quote, chiudere quelli di un negozio che non c'è più,
e far scorrere la lista d'attesa quando chi è stato promosso non ha pagato.
Lo chiamano le rotte dei tornei, quelle dell'account e il giro periodico di main.py.
"""
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, joinedload

from backend.app.core.cache import cache_invalidate
from backend.app.models import (
    Announcement,
    Decklist,
    DecklistRevision,
    InviteCode,
    Organization,
    Pairing,
    PairingResultReport,
    Payment,
    PaymentStatus,
    Penalty,
    Registration,
    Round,
    Tournament,
    TournamentStatus,
)
from backend.app.services.notifications import (
    notify_tournament_cancelled,
)
from backend.app.services.payments import (
    refund_now,
)
from backend.app.services.registrations import (
    WAITLIST_PAY_HOURS,
    must_pay_online,
    promote_from_waitlist,
)

MONEY_MOVED = (PaymentStatus.PROCESSING, PaymentStatus.PAID, PaymentStatus.REFUND_REQUESTED, PaymentStatus.REFUNDED)


def money_moved(tournament: Tournament, db: Session) -> bool:
    """Ci sono passati dei soldi: si annulla e non si cancella, le ricevute si tengono.
    Al banco di un torneo gratuito l'iscritto risulta pagato, ma per zero euro."""
    return db.scalar(
        select(Payment.id)
        .join(Registration, Registration.id == Payment.registration_id)
        .where(Registration.tournament_id == tournament.id, Payment.status.in_(MONEY_MOVED),
               Payment.amount_cents > 0)
        .limit(1)
    ) is not None


def erase_tournament(tournament: Tournament, db: Session) -> None:
    """Toglie il torneo e tutto quello che ha dentro. Il commit è di chi chiama."""
    round_ids = db.scalars(select(Round.id).where(Round.tournament_id == tournament.id)).all()
    if round_ids:
        db.execute(delete(PairingResultReport).where(PairingResultReport.pairing_id.in_(select(Pairing.id).where(Pairing.round_id.in_(round_ids)))))
        db.execute(delete(Pairing).where(Pairing.round_id.in_(round_ids)))
    registration_ids = db.scalars(
        select(Registration.id).where(Registration.tournament_id == tournament.id)
    ).all()
    if registration_ids:
        db.execute(delete(Penalty).where(Penalty.registration_id.in_(registration_ids)))
        db.execute(delete(DecklistRevision).where(DecklistRevision.registration_id.in_(registration_ids)))
        db.execute(delete(Decklist).where(Decklist.registration_id.in_(registration_ids)))
        db.execute(delete(Payment).where(Payment.registration_id.in_(registration_ids)))
        db.execute(delete(Registration).where(Registration.id.in_(registration_ids)))
    db.execute(delete(Announcement).where(Announcement.tournament_id == tournament.id))
    db.execute(delete(InviteCode).where(InviteCode.tournament_id == tournament.id))
    db.execute(delete(Round).where(Round.tournament_id == tournament.id))
    db.delete(tournament)


def cancel_with_refunds(tournament: Tournament, db: Session) -> dict:
    """Annulla il torneo, restituisce le quote e avvisa (vedi delete_tournament)."""
    outcome = {"status": TournamentStatus.CANCELLED.value, "refunded": 0, "refund_requested": 0}
    if tournament.status == TournamentStatus.CANCELLED:
        return outcome
    registrations = db.scalars(
        select(Registration)
        .where(Registration.tournament_id == tournament.id)
        .options(joinedload(Registration.payment), joinedload(Registration.player))
    ).unique().all()
    started = tournament.status == TournamentStatus.RUNNING
    to_refund = [r.payment for r in registrations
                 if r.payment and r.payment.status == PaymentStatus.PAID and r.payment.amount_cents]
    now = datetime.now(UTC)
    tournament.status = TournamentStatus.CANCELLED
    for payment in to_refund:
        payment.status = PaymentStatus.REFUND_REQUESTED
        payment.refund_reason = "Torneo annullato dal negozio"
        payment.refund_requested_at = now
    # Prima si scrive la richiesta, poi si muovono i soldi: se il fornitore
    # risponde e qui qualcosa si rompe, resta "Rimborso richiesto", non "Pagato".
    db.commit()
    refunded: set[int] = set()
    for payment in [] if started else to_refund:
        if refund_now(payment, db):
            refunded.add(payment.id)
    outcome["refunded"] = len(refunded)
    outcome["refund_requested"] = len(to_refund) - len(refunded)
    for key in ("tournaments:", f"registrations:{tournament.id}", f"my-reg:{tournament.id}:",
                f"public-display:{tournament.id}"):
        cache_invalidate(key)

    touched = {p.id for p in to_refund}
    notices = []
    for reg in registrations:
        payment = reg.payment
        if payment and payment.id in touched:
            notices.append((reg, "refunded" if payment.id in refunded else "requested",
                            payment.amount_cents / 100))
        elif not reg.dropped:
            asked = payment is not None and payment.status == PaymentStatus.REFUND_REQUESTED
            notices.append((reg, "requested" if asked else None,
                            payment.amount_cents / 100 if payment else 0.0))
    notify_tournament_cancelled(tournament, notices)
    return outcome


def closed_store_tournaments(db: Session) -> list[Tournament]:
    """I tornei non ancora iniziati di un negozio chiuso (`close_store`): non li
    gestisce più nessuno, quindi non si giocheranno."""
    return list(db.scalars(
        select(Tournament)
        .join(Organization, Organization.id == Tournament.organization_id)
        .where(Organization.closed_at.is_not(None),
               Tournament.status.in_([TournamentStatus.DRAFT, TournamentStatus.PUBLISHED]))
        .order_by(Tournament.id)
    ).all())


def cancel_closed_store_tournaments(db: Session, tournaments: list[Tournament] | None = None) -> int:
    """Annulla i tornei che un negozio chiuso aveva in calendario, come
    "Elimina" del back-office quando sono passati dei soldi: quote restituite,
    o "Rimborso richiesto" da decidere all'admin, e un avviso a ogni iscritto.
    Il torneo resta, annullato, per le ricevute. Gira quando l'ultimo
    organizzatore elimina l'account, e ogni dieci minuti per i negozi chiusi
    in altro modo (la migrazione 0017). Ritorna quanti ne ha annullati."""
    found = closed_store_tournaments(db) if tournaments is None else tournaments
    for tournament in found:
        cancel_with_refunds(tournament, db)
    return len(found)


def sweep_waitlist_deadlines(db: Session) -> int:
    """Rimette in lista chi è entrato dalla lista d'attesa, doveva pagare online
    e non l'ha fatto entro WAITLIST_PAY_HOURS; il posto passa al prossimo.
    Ritorna quanti ne ha rimessi in lista. Gira ogni dieci minuti (main.py).

    L'orologio vale solo per chi deve pagare online e finché il torneo non è
    iniziato: per gli altri si ferma e basta. Prima rimetteva in coda anche chi
    paga al banco o gioca gratis, e lo ripromuoveva subito con l'email "completa
    il pagamento" ogni sei ore (24/11/2026).
    """
    cutoff = datetime.now(UTC) - timedelta(hours=WAITLIST_PAY_HOURS)
    promoted = db.scalars(
        select(Registration)
        .where(
            Registration.waitlisted == False,   # noqa: E712
            Registration.dropped == False,       # noqa: E712
            Registration.promoted_at.is_not(None),
        )
        .options(joinedload(Registration.payment), joinedload(Registration.tournament))
    ).all()
    requeued = 0
    touched: dict[int, Tournament] = {}
    for reg in promoted:
        if reg.tournament.status != TournamentStatus.PUBLISHED or not must_pay_online(reg, reg.tournament):
            reg.promoted_at = None   # pagato, niente da pagare online o torneo iniziato: l'orologio si ferma
            continue
        if reg.promoted_at > cutoff or (reg.payment and reg.payment.status == PaymentStatus.PROCESSING):
            continue
        # Non ha pagato in tempo: torna in lista. `promoted_at` resta, e la coda
        # lo mette dietro a chi il posto non l'ha ancora avuto.
        reg.waitlisted = True
        requeued += 1
        touched[reg.tournament_id] = reg.tournament
        cache_invalidate(f"my-reg:{reg.tournament_id}:{reg.player_id}")
    db.commit()
    for tournament in touched.values():
        promote_from_waitlist(tournament, db)
    return requeued
