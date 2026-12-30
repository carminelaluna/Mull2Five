"""
registrations.py — I pezzi sugli iscritti che servono a piu di un router.

Le domande di un torneo, quante penalita ha gia preso un giocatore, la
promozione dalla lista d'attesa e l'annullamento di un'iscrizione: li usano sia
il router del torneo sia quello degli iscritti (e chi elimina l'account), quindi
non possono stare ne in uno ne nell'altro.
"""
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, delete, exists, func, or_, select, update
from sqlalchemy.orm import Session, joinedload

from backend.app.core.cache import cache_invalidate
from backend.app.core.clock import local_today
from backend.app.core.config import get_settings
from backend.app.models import (
    DiscountCode,
    Pairing,
    Payment,
    PaymentStatus,
    Penalty,
    Registration,
    RegistrationField,
    Tournament,
    TournamentStatus,
)
from backend.app.services.email import Sender, send_email
from backend.app.services.email_texts import Say, speak_to
from backend.app.services.inbox import event_url, notify
from backend.app.services.payments import (
    HOLD_GRACE_MINUTES,
    amount_due,
    close_open_page,
    payment_methods,
    refund_now,
)
from backend.app.services.recipients import reachable

logger = logging.getLogger(__name__)

CANCEL_REFUND_HOURS = 24   # annullando prima di così, chi ha pagato chiede il rimborso


def fields_of(tournament_id: int, db: Session) -> list[RegistrationField]:
    return list(db.scalars(
        select(RegistrationField).where(RegistrationField.tournament_id == tournament_id)
        .order_by(RegistrationField.position, RegistrationField.id)
    ).all())


def prior_penalties(player_ids: list[int], tournament_id: int):
    """Le penalità degli stessi giocatori negli altri tornei. Le note restano del
    torneo che le ha scritte: sono appunti dello staff, non penalità."""
    return (
        select(Penalty, Registration.player_id)
        .join(Registration, Registration.id == Penalty.registration_id)
        .where(Registration.player_id.in_(player_ids), Penalty.tournament_id != tournament_id, Penalty.kind != "note")
    )


WAITLIST_PAY_HOURS = 6   # ore per pagare online dopo la promozione dalla lista d'attesa (#32)


def must_pay_online(registration: Registration, tournament: Tournament) -> bool:
    """Chi entra dalla lista d'attesa deve pagare online per tenersi il posto?

    Solo allora ha WAITLIST_PAY_HOURS per farlo: c'è una quota, non l'ha ancora
    pagata, e il torneo non accetta il banco. Al banco o gratis il posto è suo e
    basta; prima tornava in coda ogni sei ore anche lì (24/11/2026).
    """
    if registration.payment and registration.payment.status == PaymentStatus.PAID:
        return False
    methods = payment_methods(tournament)
    return bool(methods) and "at_event" not in methods and amount_due(registration, tournament) > 0


def lock_seats(tournament_id: int, db: Session) -> None:
    """I posti di un torneo li conta una richiesta alla volta, fino al commit.

    Contare i posti liberi e poi iscrivere sono due passi. Senza questo lock due
    persone che prendono l'ultimo posto nello stesso istante lo trovano libero
    tutte e due, ed entrano tutte e due; lo stesso per l'ultimo uso di un codice
    sconto. Si blocca la riga del torneo: chi arriva secondo aspetta il commit
    del primo, e poi conta i posti che restano. Va chiamato prima di contare.
    SQLite il FOR UPDATE non lo conosce, ma lì le scritture vanno già in fila.
    """
    db.execute(select(Tournament.id).where(Tournament.id == tournament_id).with_for_update())


def taken_seats(tournament_id: int, db: Session) -> int:
    """I posti occupati: chi aspetta in lista o si è ritirato non ne occupa.
    Per decidere se c'è posto va chiamata dopo `lock_seats`."""
    return db.scalar(
        select(func.count(Registration.id)).where(
            Registration.tournament_id == tournament_id,
            Registration.waitlisted.is_(False),
            Registration.dropped.is_(False),
        )
    ) or 0


def counts_as_registered():
    """La condizione SQL di «iscritti» in ogni pagina: chi ha un posto, più chi si è
    ritirato dopo aver giocato. Chi aspetta in lista o ha annullato no: contandoli,
    un torneo con un posto libero risultava pieno e la pagina non faceva iscrivere."""
    played = exists().where(or_(
        Pairing.player_a_registration_id == Registration.id,
        Pairing.player_b_registration_id == Registration.id,
    ))
    return and_(Registration.waitlisted.is_(False), or_(Registration.dropped.is_(False), played))


def registered_count(tournament_id: int, db: Session) -> int:
    return db.scalar(
        select(func.count(Registration.id))
        .where(Registration.tournament_id == tournament_id, counts_as_registered())
    ) or 0


def promote_from_waitlist(tournament: Tournament, db: Session) -> int:
    """Fa entrare chi aspetta, uno per ogni posto libero. Ritorna quanti.

    Solo prima dell'inizio: un ritiro a torneo in corso mandava "Sei dentro!" a
    chi era a casa. Ne entrava anche uno solo per volta, pure con la capienza
    alzata di quattro posti, e fra loro chi era già stato tolto.

    Chi aveva già avuto il posto e non l'ha pagato in tempo aspetta dietro agli
    altri: ha ancora `promoted_at` (sweep_waitlist_deadlines), e la coda lo
    mette in fondo. Prima tornava primo e veniva ripromosso subito.
    """
    if tournament.status not in (TournamentStatus.DRAFT, TournamentStatus.PUBLISHED):
        return 0
    lock_seats(tournament.id, db)
    free = tournament.capacity - taken_seats(tournament.id, db)
    promoted = list(db.scalars(
        select(Registration)
        .where(
            Registration.tournament_id == tournament.id,
            Registration.waitlisted.is_(True),
            Registration.dropped.is_(False),
        )
        .order_by(Registration.promoted_at.is_not(None), Registration.created_at, Registration.id)
        .limit(free)
        .options(joinedload(Registration.player))
    ).all()) if free > 0 else []
    if not promoted:
        return 0
    on_clock: dict[int, bool] = {}
    for registration in promoted:
        registration.waitlisted = False
        # L'orologio parte solo per chi deve pagare online, e solo prima dell'inizio (#32).
        on_clock[registration.id] = (
            tournament.status == TournamentStatus.PUBLISHED and must_pay_online(registration, tournament))
        registration.promoted_at = datetime.now(UTC) if on_clock[registration.id] else None
    db.commit()
    cache_invalidate("tournaments:")
    cache_invalidate(f"registrations:{tournament.id}")
    for registration in promoted:
        must_pay = on_clock[registration.id]
        cache_invalidate(f"my-reg:{tournament.id}:{registration.player_id}")
        notify(db, [registration.player_id], "waitlist_in", context=tournament.name,
               detail=str(WAITLIST_PAY_HOURS) if must_pay else "", url=event_url(tournament.id))
        if not reachable([registration]):
            continue
        try:
            say = speak_to(registration.player)
            send_email(
                registration.player.email,
                say("{torneo} — Sei dentro!", torneo=tournament.name),
                _promotion_text(registration, tournament, say),
                sender=Sender.PAYMENTS if must_pay else Sender.GENERAL,
            )
        except Exception:  # noqa: BLE001 — il posto è già suo, e la campanella gliel'ha detto
            logger.exception("Email di promozione non mandata (iscrizione %s)", registration.id)
    return len(promoted)


def _promotion_text(registration: Registration, tournament: Tournament, say: Say) -> str:
    """L'email di chi entra dalla lista d'attesa.

    Se il posto scade, questa email è l'unico modo in cui il giocatore può
    scoprirlo: senza il link e l'ora tornerebbe in coda senza aver mai saputo di
    avere un orologio addosso. Se non scade, non gli si chiede di pagare.
    """
    pagina = f"{str(get_settings().frontend_url).rstrip('/')}/event.html?id={tournament.ref}"
    paragraphs = [
        say("Ciao {nome},", nome=registration.player.display_name),
        say("si è liberato un posto per «{torneo}» e sei stato promosso dalla lista d'attesa.",
            torneo=tournament.name),
    ]
    if registration.promoted_at:
        deadline = registration.promoted_at + timedelta(hours=WAITLIST_PAY_HOURS)
        return "\n\n".join((
            *paragraphs,
            say("Il posto resta tuo per {ore} ore: completa il pagamento entro il {giorno} alle {ora} UTC, "
                "altrimenti torni in fondo alla coda e il posto passa al prossimo.",
                ore=WAITLIST_PAY_HOURS, giorno=f"{deadline:%d/%m}", ora=f"{deadline:%H:%M}"),
            say("Paga qui: {pagina}", pagina=pagina),
        ))
    quota = amount_due(registration, tournament)
    if quota and "at_event" in payment_methods(tournament):
        paragraphs.append(say("Sei iscritto. La quota (€{quota}) la paghi al banco, il giorno del torneo.",
                              quota=f"{quota / 100:.2f}"))
    else:
        paragraphs.append(say("Sei iscritto."))
    return "\n\n".join((*paragraphs, say("Pagina del torneo: {pagina}", pagina=pagina)))


def release_hold(registration: Registration, db: Session) -> None:
    """Toglie l'iscrizione di chi aveva scelto di pagare online e non ha pagato.

    Non era iscritto, quindi la riga sparisce — e con lei, per le chiavi
    esterne, il pagamento aperto, le risposte e la lista — così può riprovare:
    un'iscrizione solo ritirata gli direbbe "Sei già iscritto". Il codice sconto
    torna disponibile. Il commit lo fa chi chiama.
    """
    if registration.discount_code_id:
        # Il conto lo fa il database, non Python: leggere, togliere uno e
        # riscrivere perderebbe l'uso aggiunto nel frattempo da un'iscrizione.
        db.execute(
            update(DiscountCode)
            .where(DiscountCode.id == registration.discount_code_id, DiscountCode.uses > 0)
            .values(uses=DiscountCode.uses - 1)
        )
    paired = db.scalar(
        select(Pairing.id).where(or_(
            Pairing.player_a_registration_id == registration.id,
            Pairing.player_b_registration_id == registration.id,
        )).limit(1)
    )
    if paired:
        # Iscritto tardi a un torneo in corso e già abbinato: la riga serve agli
        # abbinamenti, quindi si ritira invece di sparire.
        registration.dropped = True
        registration.payment_due_by = None
        return
    db.execute(delete(Registration).where(Registration.id == registration.id))


def money_moved(payment: Payment | None) -> bool:
    """Vero se su questo pagamento è passato denaro, o sta arrivando, anche se poi è tornato indietro.
    Al banco di un torneo gratuito l'iscritto risulta pagato, ma per zero euro."""
    return bool(payment and payment.amount_cents
                and payment.status not in (PaymentStatus.PENDING, PaymentStatus.FAILED))


def delete_unpaid(registration: Registration, db: Session) -> bool:
    """Toglie del tutto un'iscrizione su cui non è passato denaro.

    Sparisce dalle sue iscrizioni e dalla pagina del torneo, e può iscriversi
    di nuovo. Falso se resta: ha pagato (o è in rimborso), e quella riga serve
    ai conti; oppure Stripe non chiude la pagina di pagamento ancora aperta
    (già pagata, per esempio), e allora decide la notifica del pagamento.
    """
    payment = registration.payment
    if money_moved(payment):
        return False
    if payment:
        registration_id = registration.id
        if not close_open_page(payment, db):
            return False
        registration = db.get(Registration, registration_id)
        if registration is None:
            return True   # l'ha tolta il giro dei pagamenti scaduti, mentre si aspettava Stripe
    was_active = not registration.waitlisted and not registration.dropped
    tournament, player_id = registration.tournament, registration.player_id
    release_hold(registration, db)
    db.commit()
    cache_invalidate("tournaments:")
    cache_invalidate(f"registrations:{tournament.id}")
    cache_invalidate(f"my-reg:{tournament.id}:{player_id}")
    if was_active:
        promote_from_waitlist(tournament, db)
    return True


def cancel_before_start(registration: Registration, db: Session) -> dict:
    """Annulla un'iscrizione a un torneo non ancora iniziato.

    Si chiama da una funzione non `async`: il rimborso aspetta il fornitore.
    """
    # Niente pagato (al banco, o online non completato): l'iscrizione sparisce
    # e può iscriversi di nuovo. Prima restava "ritirata": la vedeva ancora tra
    # i suoi tornei, e riprovando gli si diceva "Sei già iscritto" (23/11/2026).
    if delete_unpaid(registration, db):
        return {"status": "cancelled", "refunded": False, "refund_requested": False}

    tournament, payment = registration.tournament, registration.payment
    start_dt = tournament.starts_at
    in_time = start_dt is None or datetime.now(UTC) <= start_dt - timedelta(hours=CANCEL_REFUND_HOURS)
    to_refund = payment is not None and payment.status == PaymentStatus.PAID and in_time
    if to_refund:
        # Prima si scrive la richiesta, poi si chiama il fornitore: se dopo
        # qualcosa si rompe resta un rimborso da decidere, mai soldi senza traccia.
        payment.status = PaymentStatus.REFUND_REQUESTED
        payment.refund_reason = "Annullamento self-service"
        payment.refund_requested_at = datetime.now(UTC)

    # Niente hard-delete (le relazioni non hanno cascade: lascerebbe pagamento/lista
    # orfani con FK NOT NULL). Marca come ritirato e libera il posto, come il drop.
    was_active = not registration.waitlisted and not registration.dropped
    registration.dropped = True
    registration.waitlisted = False
    db.commit()
    cache_invalidate(f"registrations:{tournament.id}")
    cache_invalidate(f"my-reg:{tournament.id}:{registration.player_id}")
    refunded = to_refund and refund_now(payment, db)
    if was_active:
        promote_from_waitlist(tournament, db)
    return {"status": "cancelled", "refunded": refunded, "refund_requested": to_refund and not refunded}


def leave_tournaments(player_ids: list[int], db: Session) -> None:
    """Chi elimina l'account non gioca più: lascia il posto nei tornei in
    calendario, come se annullasse l'iscrizione, e si ritira da quelli in corso.
    I tornei già giocati, o passati senza essere stati avviati, restano com'erano,
    e così le iscrizioni da cui si era già ritirato.
    """
    open_ids = db.scalars(
        select(Registration.id).join(Tournament).where(
            Registration.player_id.in_(player_ids),
            Registration.dropped.is_(False),
            or_(
                Tournament.status == TournamentStatus.RUNNING,
                and_(Tournament.status.in_([TournamentStatus.DRAFT, TournamentStatus.PUBLISHED]),
                     Tournament.starts_on >= local_today()),
            ),
        )
    ).all()
    for registration_id in open_ids:
        try:
            registration = db.get(Registration, registration_id)
            if registration.tournament.status == TournamentStatus.RUNNING:
                registration.dropped, registration.waitlisted = True, False
                db.commit()
                cache_invalidate(f"registrations:{registration.tournament_id}")
                cache_invalidate(f"my-reg:{registration.tournament_id}:{registration.player_id}")
            else:
                cancel_before_start(registration, db)
        except Exception:
            # Un'iscrizione che non si annulla non ferma l'eliminazione dell'account.
            db.rollback()
            logger.exception("Iscrizione %s non annullata eliminando l'account", registration_id)


def release_unpaid_holds(db: Session, tournament_id: int | None = None) -> int:
    """Toglie le iscrizioni con pagamento online non arrivato in tempo, e
    promuove chi aspetta in lista. Ritorna quante ne ha tolte.

    Gira in background ogni due minuti e prima di ogni iscrizione al torneo,
    così un posto tenuto e non pagato non fa dire "pieno" a chi arriva dopo.
    """
    limite = datetime.now(UTC) - timedelta(minutes=HOLD_GRACE_MINUTES)
    query = (
        select(Registration)
        .where(Registration.payment_due_by.is_not(None))
        .options(joinedload(Registration.payment), joinedload(Registration.tournament))
    )
    if tournament_id is not None:
        query = query.where(Registration.tournament_id == tournament_id)
    released = 0
    touched: dict[int, Tournament] = {}
    for reg in db.scalars(query).unique().all():
        if reg.payment and reg.payment.status == PaymentStatus.PAID:
            reg.payment_due_by = None   # ha pagato: l'orologio si ferma
            continue
        if reg.payment and reg.payment.status == PaymentStatus.PROCESSING:
            continue   # i soldi sono in viaggio: decide la notifica di Stripe
        due = reg.payment_due_by
        if due.tzinfo is None:
            due = due.replace(tzinfo=UTC)
        if due > limite:
            continue
        touched[reg.tournament_id] = reg.tournament
        cache_invalidate(f"my-reg:{reg.tournament_id}:{reg.player_id}")
        release_hold(reg, db)
        released += 1
    db.commit()
    for tournament in touched.values():
        cache_invalidate(f"registrations:{tournament.id}")
        promote_from_waitlist(tournament, db)
    if released:
        cache_invalidate("tournaments:")
    return released
