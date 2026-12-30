import json
import logging
from datetime import UTC, datetime

import httpx
import stripe
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session, joinedload

from backend.app.core.cache import cache_invalidate
from backend.app.core.config import get_settings
from backend.app.db import get_db
from backend.app.models import (
    Organization,
    Payment,
    PaymentStatus,
    Registration,
    TournamentStatus,
    User,
)
from backend.app.schemas import PaypalCaptureIn, SandboxPaymentOut
from backend.app.security import get_current_user
from backend.app.services.notifications import (
    notify_payment_confirmed,
    notify_payment_failed,
    notify_registration_confirmed,
)
from backend.app.services.payments import UNPAID, capture_paypal_order, paypal_webhook_is_authentic
from backend.app.services.registrations import delete_unpaid

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/payments", tags=["payments"])


async def raw_body(request: Request) -> bytes:
    """Il corpo così com'è, per le notifiche firmate. Leggerlo è l'unica cosa che
    vuole `async`: le notifiche sono `def`, perché aspettano database e fornitori."""
    return await request.body()


def _mark_paid(db: Session, payment: Payment, provider_payment_id: str) -> bool:
    """Segna pagato, una volta sola. Vero se lo ha fatto questa chiamata.

    È l'unico posto che lo fa per i pagamenti online. Stripe e PayPal ripetono le
    notifiche, anche giorni dopo, e il ritorno del giocatore può arrivare insieme
    a una di loro: la condizione sta nell'UPDATE, così la seconda non rimanda la
    ricevuta e un rimborso non torna "pagato" (17/12/2026).
    """
    changed = db.execute(
        update(Payment)
        .where(Payment.id == payment.id, Payment.status.in_(UNPAID))
        .values(status=PaymentStatus.PAID, provider_payment_id=provider_payment_id, paid_at=datetime.now(UTC))
        .execution_options(synchronize_session=False)
    ).rowcount
    db.commit()
    db.refresh(payment)
    if changed:
        _on_payment_paid(db, payment)
    elif provider_payment_id and payment.provider_payment_id != provider_payment_id:
        logger.error("Pagamento %s: arrivato l'incasso %s, ma era già %s con %s",
                     payment.id, provider_payment_id, payment.status, payment.provider_payment_id or "niente")
    return bool(changed)


def _on_payment_paid(db: Session, payment: Payment) -> None:
    """Un pagamento è appena diventato PAID: la ricevuta al giocatore e via i
    timer che lo rimetterebbero in lista d'attesa o gli toglierebbero il posto."""
    reg = db.scalar(
        select(Registration)
        .where(Registration.id == payment.registration_id)
        .options(joinedload(Registration.player), joinedload(Registration.tournament))
    )
    if not reg:
        return
    if (reg.tournament.status == TournamentStatus.CANCELLED
            or (reg.dropped and reg.tournament.status in (TournamentStatus.DRAFT, TournamentStatus.PUBLISHED))):
        # Annullata mentre i soldi erano in viaggio: vanno restituiti, e lo decide chi organizza.
        payment.status = PaymentStatus.REFUND_REQUESTED
        payment.refund_reason = "Pagamento arrivato dopo l'annullamento"
        payment.refund_requested_at = datetime.now(UTC)
        db.commit()
        cache_invalidate(f"my-reg:{reg.tournament_id}:{reg.player_id}")
        cache_invalidate(f"registrations:{reg.tournament_id}")
        return
    # Aveva scelto di pagare online all'iscrizione: è iscritto adesso.
    just_registered = reg.payment_due_by is not None
    reg.promoted_at = None
    reg.payment_due_by = None
    db.add(reg)
    db.commit()
    cache_invalidate(f"my-reg:{reg.tournament_id}:{reg.player_id}")
    cache_invalidate(f"registrations:{reg.tournament_id}")
    if just_registered:
        notify_registration_confirmed(reg)
    notify_payment_confirmed(reg, payment.amount_cents / 100)


def _on_its_way(db: Session, payment: Payment) -> None:
    """Pagato con un metodo lento (SEPA, Multibanco): il posto resta suo finché Stripe
    non dice com'è finita. Prima spariva dopo mezz'ora, col pagamento (30/12/2026)."""
    db.execute(update(Payment).where(Payment.id == payment.id, Payment.status == PaymentStatus.PENDING)
               .values(status=PaymentStatus.PROCESSING).execution_options(synchronize_session=False))
    db.commit()
    _forget_cached(db, payment)


def _payment_failed(db: Session, payment: Payment) -> None:
    """Il pagamento lento non è arrivato. Chi si era iscritto pagando online perde il
    posto e può riprovare; agli altri la quota resta da pagare."""
    failed = db.execute(
        update(Payment).where(Payment.id == payment.id, Payment.status.in_(UNPAID))
        # Senza riferimento alla pagina: da lì non può arrivare altro, e ne può aprire una nuova.
        .values(status=PaymentStatus.FAILED, provider_checkout_id="", checkout_url="")
        .execution_options(synchronize_session=False)
    ).rowcount
    db.commit()
    if not failed:
        return
    _forget_cached(db, payment)
    registration = payment.registration
    if registration.payment_due_by is None:
        return
    if not registration.dropped:
        notify_payment_failed(registration)
    delete_unpaid(registration, db)


def _forget_cached(db: Session, payment: Payment) -> None:
    db.refresh(payment)
    reg = payment.registration
    cache_invalidate(f"my-reg:{reg.tournament_id}:{reg.player_id}")
    cache_invalidate(f"registrations:{reg.tournament_id}")


@router.get("/options")
def payment_options() -> dict[str, bool | float]:
    """Se su questo sito si paga anche online o solo al banco: il back-office
    nasconde Stripe e PayPal quando sono spenti (ONLINE_PAYMENTS_ENABLED). La
    percentuale che tiene la piattaforma la dice «Per chi organizza»."""
    settings = get_settings()
    return {"online": settings.online_payments_enabled, "paypal": settings.paypal_payments_enabled,
            "platform_fee_percent": settings.platform_fee_percent}


@router.post("/sandbox/{payment_id}/complete", response_model=SandboxPaymentOut)
def complete_sandbox_payment(payment_id: int, db: Session = Depends(get_db)) -> SandboxPaymentOut:
    settings = get_settings()
    if not settings.payment_sandbox_mock:
        raise HTTPException(status_code=404, detail="I pagamenti di prova sono spenti")
    payment = db.get(Payment, payment_id)
    if not payment or not payment.provider_checkout_id.startswith("sandbox-"):
        raise HTTPException(status_code=404, detail="Pagamento di prova non trovato")
    _mark_paid(db, payment, f"{payment.provider_checkout_id}-paid")
    return SandboxPaymentOut(id=payment.id, status=payment.status)


def _field(obj, key: str):
    """Un campo di un oggetto di Stripe, o None. Le parentesi vanno sempre: dalla
    versione 13 della libreria gli oggetti non sono più dizionari, e `.get` dava
    errore su ogni notifica vera (i test mandano dizionari, e passavano)."""
    try:
        return obj[key]
    except KeyError:
        return None


STORE_ACCOUNT_EVENTS = ("account.updated", "account.application.deauthorized")
STRIPE_FAILED_EVENT = "checkout.session.async_payment_failed"
STRIPE_PAYMENT_EVENTS = ("checkout.session.completed", "checkout.session.async_payment_succeeded", STRIPE_FAILED_EVENT)


@router.post("/stripe/webhook")
def stripe_webhook(
    payload: bytes = Depends(raw_body),
    stripe_signature: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    settings = get_settings()
    if not settings.stripe_webhook_secret:
        raise HTTPException(status_code=503, detail="La notifica Stripe non è configurata")
    try:
        event = stripe.Webhook.construct_event(payload, stripe_signature, settings.stripe_webhook_secret)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Notifica Stripe non valida") from exc

    # Le prove fatte sui conti collegati arrivano anche all'indirizzo vero.
    if _field(event, "livemode") is False and "_live_" in (settings.stripe_secret_key or ""):
        return {"status": "ok"}
    # Il conto collegato da cui arriva: i pagamenti si fanno lì, non sul nostro.
    account_id = _field(event, "account") or ""

    if event["type"] in STORE_ACCOUNT_EVENTS and account_id:
        store = db.scalar(select(Organization).where(Organization.stripe_account_id == account_id))
        if store:
            if event["type"] == "account.updated":
                # Può incassare o no (verifiche Stripe in sospeso).
                store.stripe_charges_enabled = bool(_field(event["data"]["object"], "charges_enabled"))
            else:
                # Ci ha scollegati dal suo pannello Stripe: qui non si può più incassare.
                store.stripe_account_id, store.stripe_charges_enabled = "", False
            db.commit()
            cache_invalidate("tournaments:")

    if event["type"] in STRIPE_PAYMENT_EVENTS:
        session = event["data"]["object"]
        # Con un metodo lento la pagina si chiude prima dei soldi: com'è finita lo dice
        # un altro evento, giorni dopo.
        arrived = _field(session, "payment_status") != "unpaid"
        payment = db.scalar(
            select(Payment).where(Payment.provider_checkout_id == session["id"], Payment.provider == "stripe",
                                  # Un negozio non può dire pagato quello che non è passato dal suo conto.
                                  Payment.payee == (f"stripe:{account_id}" if account_id else ""))
        )
        if payment is None:
            # Il negozio può vendere altro dallo stesso conto: le nostre hanno l'iscrizione nei metadati.
            registration_id = _field(_field(session, "metadata") or {}, "registration_id")
            if arrived and registration_id:
                logger.error("Stripe: incassata la pagina %s sul conto %s, ma l'iscrizione %s non ha più il suo "
                             "pagamento: da rimborsare a mano da Stripe", session["id"], account_id, registration_id)
        elif event["type"] == STRIPE_FAILED_EVENT:
            _payment_failed(db, payment)
        elif arrived:
            _mark_paid(db, payment, _field(session, "payment_intent") or "")
        else:
            _on_its_way(db, payment)
    return {"status": "ok"}


def _paypal_payment(db: Session, order_id: str) -> Payment | None:
    if not order_id:
        return None
    return db.scalar(
        select(Payment).where(Payment.provider_checkout_id == order_id, Payment.provider == "paypal")
    )


@router.post("/paypal/webhook")
def paypal_webhook(request: Request, payload: bytes = Depends(raw_body), db: Session = Depends(get_db)) -> dict[str, str]:
    """Le notifiche di PayPal, verificate prima di dar loro retta.

    Due cose mancavano, e insieme facevano entrare i giocatori senza pagare. La
    firma non si controllava, e l'endpoint è pubblico: bastava conoscerne
    l'indirizzo per dichiarare pagata l'iscrizione di chiunque. E
    `CHECKOUT.ORDER.APPROVED` veniva scambiato per un incasso, mentre dice solo
    che il compratore ha dato l'ok: l'ordine nasce con `intent: CAPTURE`, i
    soldi si muovono quando qualcuno li prende — e nessuno li prendeva.
    """
    settings = get_settings()
    if not settings.paypal_webhook_id:
        raise HTTPException(status_code=503, detail="La notifica PayPal non è configurata")
    try:
        event = json.loads(payload)
        genuine = isinstance(event, dict) and paypal_webhook_is_authentic(request.headers, event)
    except ValueError:
        genuine = False
    if not genuine:
        raise HTTPException(status_code=400, detail="Notifica PayPal non valida")

    tipo = event.get("event_type", "")
    resource = event.get("resource", {})

    if tipo == "CHECKOUT.ORDER.APPROVED":
        # Approvato, non incassato: qui si prendono i soldi. Nessun "pagato"
        # ancora — lo dirà la notifica dell'incasso. Se il pagamento è già stato
        # rimborsato la notifica è vecchia, e non si incassa di nuovo.
        ordine = resource.get("id", "")
        pagamento = _paypal_payment(db, ordine)
        due = pagamento is not None and pagamento.status in UNPAID
        db.commit()   # niente connessione ferma mentre PayPal risponde
        if due:
            try:
                capture_paypal_order(ordine)
            except httpx.HTTPStatusError as exc:
                # Un errore fa riprovare PayPal più tardi; non è un guasto del sito.
                logger.error("PayPal non ha incassato l'ordine %s: HTTP %s %s",
                             ordine, exc.response.status_code, exc.response.text[:500])
                raise HTTPException(status_code=502, detail="PayPal non ha incassato l'ordine") from exc
        return {"status": "ok"}

    if tipo == "PAYMENT.CAPTURE.COMPLETED":
        ordine = resource.get("supplementary_data", {}).get("related_ids", {}).get("order_id", "")
        pagamento = _paypal_payment(db, ordine)
        if pagamento:
            # L'identificativo dell'incasso, non quello dell'ordine: è questo
            # che serve per rimborsare.
            _mark_paid(db, pagamento, resource.get("id", ""))
    return {"status": "ok"}


@router.post("/paypal/capture")
def paypal_capture(
    payload: PaypalCaptureIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Il giocatore torna da PayPal: si incassa adesso, invece di aspettare la notifica.

    Sullo staging, il 23/11/2026, il pagamento restava "in attesa": l'incasso
    partiva solo da `CHECKOUT.ORDER.APPROVED`, e se quella notifica tardava o
    non arrivava i soldi non si muovevano. Ora lo fa il ritorno, come vuole
    PayPal; la notifica resta come rete. Il "pagato" lo decide la risposta di
    PayPal all'incasso, non l'indirizzo: chi inventa un `token` non incassa niente.
    """
    payment = db.scalar(
        select(Payment)
        .join(Registration)
        .where(
            Payment.provider_checkout_id == payload.order_id,
            Payment.provider == "paypal",
            Registration.player_id == user.id,
        )
    )
    if not payment:
        raise HTTPException(status_code=404, detail="Pagamento non trovato")
    if payment.status in UNPAID:
        db.commit()   # niente connessione ferma mentre PayPal risponde
        try:
            capture_id = capture_paypal_order(payload.order_id)
        except httpx.HTTPStatusError as exc:
            # Di solito un ordine non approvato: il giocatore ha chiuso PayPal prima di pagare.
            raise HTTPException(status_code=409, detail="PayPal non ha confermato il pagamento") from exc
        if capture_id:
            _mark_paid(db, payment, capture_id)
    return {"status": payment.status}
