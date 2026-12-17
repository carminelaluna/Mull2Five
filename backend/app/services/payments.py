"""
payments.py — Quanto si paga, e i discorsi con Stripe e PayPal.

Tutto quello che parla con un fornitore è `def`, mai `async def`: la libreria di
Stripe è sincrona, e chiamata da una funzione async fermava il server intero per
tutta la durata della risposta. Prima di chiamare si chiude la transazione
(`db.commit()`): un fornitore lento non deve tenere né un lock né una connessione.
"""
import base64
import logging
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date

import httpx
import stripe
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.clock import local_today
from backend.app.core.config import get_settings
from backend.app.models import Organization, Payment, PaymentStatus, Registration, Tournament

logger = logging.getLogger(__name__)

# Chi sceglie di pagare online ha il posto per questi minuti; se non paga,
# l'iscrizione sparisce. Trenta è il minimo che Stripe accetta per far scadere
# una sessione di pagamento.
PAYMENT_HOLD_MINUTES = 30
# La sessione Stripe scade un minuto dopo (Stripe vuole almeno trenta minuti da
# adesso), e l'iscrizione si toglie solo dopo altri cinque: così nessuno paga
# un posto che nel frattempo è stato tolto.
STRIPE_SESSION_MINUTES = PAYMENT_HOLD_MINUTES + 1
HOLD_GRACE_MINUTES = 5

# Quanto si aspetta un fornitore, in secondi. Stripe da sé ne aspetterebbe 80, e
# riproverebbe due volte: quattro minuti con un thread fermo per ogni giocatore.
PROVIDER_TIMEOUT = 10
stripe.default_http_client = stripe.RequestsClient(timeout=PROVIDER_TIMEOUT)
stripe.max_network_retries = 1

# Un pagamento che può ancora diventare "pagato". Uno rimborsato no: una notifica
# vecchia, ripetuta dal fornitore, non lo riporta indietro.
UNPAID = (PaymentStatus.PENDING, PaymentStatus.FAILED)


class ProviderError(HTTPException):
    """Stripe o PayPal hanno detto no, o non rispondono. `detail` è la frase intera
    in italiano, `text` e `params` la stessa a pezzi, per il sito che la traduce."""

    def __init__(self, text: str, **params: str):
        self.text, self.params = text, params
        super().__init__(status_code=502, detail=text.format(**params))


@contextmanager
def stripe_call(refusal: str) -> Iterator[None]:
    """Intorno a ogni chiamata a Stripe: un no, o un silenzio, diventa una frase
    per chi ha premuto il pulsante invece di "Errore interno" e un allarme."""
    settings = get_settings()
    if not settings.stripe_secret_key:
        raise HTTPException(status_code=503, detail="Stripe non è configurato")
    stripe.api_key = settings.stripe_secret_key
    try:
        yield
    except stripe.APIConnectionError as exc:
        logger.error("Stripe non risponde: %s", exc)
        raise ProviderError("{chi} non risponde: riprova fra qualche minuto", chi="Stripe") from exc
    except stripe.StripeError as exc:
        logger.error("%s (%s)", refusal, exc)
        raise ProviderError(refusal, chi="Stripe", motivo=exc.user_message or exc.code or type(exc).__name__) from exc


@contextmanager
def paypal_client() -> Iterator[httpx.Client]:
    """Il client per PayPal: se non risponde lo dice, come `stripe_call`."""
    try:
        with httpx.Client(timeout=PROVIDER_TIMEOUT) as client:
            yield client
    except httpx.TransportError as exc:
        logger.error("PayPal non risponde: %s", type(exc).__name__)
        raise ProviderError("{chi} non risponde: riprova fra qualche minuto", chi="PayPal") from exc


@dataclass(frozen=True)
class CheckoutSession:
    provider_checkout_id: str
    checkout_url: str
    payee: str = ""      # "stripe:acct_…" / "paypal:email" se l'incasso va al negozio


ONLINE_METHODS = ("pay_stripe", "pay_paypal")


def online_payments_enabled() -> bool:
    return get_settings().online_payments_enabled


def in_person_only(values: dict) -> dict:
    """I metodi di pagamento di un torneo come li vuole il sito.

    Con ONLINE_PAYMENTS_ENABLED spento Stripe e PayPal non si accendono, e chi
    aveva scelto solo quelli paga al banco, l'unico modo che resta. Lo usano
    tutte le strade che salvano un torneo: modulo e modelli, duplica e ripeti,
    import del calendario.
    """
    if online_payments_enabled():
        return values
    removed = [key for key in ONLINE_METHODS if values.get(key)]
    if not removed:
        return values
    cleaned = {**values, **dict.fromkeys(removed, False)}
    if not cleaned.get("pay_at_event"):
        cleaned["pay_at_event"] = True
    return cleaned


def payment_methods(tournament) -> list[str]:
    """Come si può pagare questo torneo adesso, su questo sito.

    Un torneo salvato prima che i pagamenti online si spegnessero può avere
    ancora Stripe o PayPal segnati: con ONLINE_PAYMENTS_ENABLED spento non contano.
    """
    methods = ["at_event"] if tournament.pay_at_event else []
    if online_payments_enabled():
        methods += [name for name, on in (("stripe", tournament.pay_stripe), ("paypal", tournament.pay_paypal)) if on]
    return methods


def entry_fee_now(tournament, today: date | None = None) -> int:
    """Quanto costa iscriversi adesso: la quota early bird finché è aperta, poi
    quella piena.

    Un solo posto dove si decide il prezzo. Il giorno di scadenza è compreso, e
    il giorno è quello del negozio (core/clock), non UTC: alle 00:30 in Italia
    l'early bird di ieri è finito, e per UTC sarebbe ancora aperto.
    """
    if tournament.early_bird_cents is None or tournament.early_bird_until is None:
        return tournament.entry_fee_cents
    oggi = today or local_today()
    return tournament.early_bird_cents if oggi <= tournament.early_bird_until else tournament.entry_fee_cents


def amount_due(registration, tournament=None) -> int:
    """Quanto deve pagare questo iscritto: la quota di adesso, meno il suo codice.

    Il codice resta attaccato all'iscrizione (`discount_code_id`), quindi il
    conto torna uguale anche settimane dopo, anche se intanto quel codice è
    stato esaurito o cancellato: chi si è iscritto con lo sconto lo tiene.
    """
    base = entry_fee_now(tournament or registration.tournament)
    code = getattr(registration, "discount_code", None)
    if code is None:
        return base
    sconto = round(base * code.percent_off / 100) if code.percent_off else code.cents_off
    return max(0, base - sconto)


def is_settled(registration, tournament=None) -> bool:
    """Con i soldi è a posto: ha pagato, o non ha niente da pagare.

    Un torneo gratuito non partiva: ogni iscritto risultava "non ha pagato", e
    andava segnato come pagante uno per uno. Vale anche per chi ha un codice che
    copre tutta la quota. Un rimborso, chiesto o fatto, non è a posto.
    """
    payment = registration.payment
    if payment and payment.status == PaymentStatus.PAID:
        return True
    if payment and payment.status in (PaymentStatus.REFUND_REQUESTED, PaymentStatus.REFUNDED):
        return False
    return amount_due(registration, tournament) <= 0


def platform_fee(amount_cents: int) -> int:
    return round(amount_cents * get_settings().platform_fee_percent / 100)


def store_stripe_account(store: Organization | None) -> str:
    """L'account Stripe del negozio, se è collegato e può già incassare."""
    return store.stripe_account_id if store and store.stripe_account_id and store.stripe_charges_enabled else ""


def cancel_url(tournament: Tournament) -> str:
    """Dove torna chi annulla il pagamento: la pagina del torneo, che toglie
    l'iscrizione tenuta per lui e gli dice che non è iscritto."""
    frontend_url = str(get_settings().frontend_url).rstrip("/")
    return f"{frontend_url}/event.html?id={tournament.ref}&pagamento=annullato"


@dataclass(frozen=True)
class CheckoutOrder:
    """Quello che il fornitore deve sapere, già letto dal database: mentre si
    aspetta la sua risposta non si legge più niente."""
    body: dict
    payee: str = ""


def start_checkout(registration: Registration, provider: str, db: Session) -> Payment:
    """Apre il pagamento online di un'iscrizione e lo salva.

    Lo usano l'iscrizione con pagamento online e il pulsante "Paga" delle
    iscrizioni. Fa commit prima di chiamare il fornitore: l'iscrizione nuova è
    già scritta, e se il fornitore rifiuta la toglie chi chiama.
    """
    registration_id = registration.id
    _ensure_unpaid(registration.payment)
    if registration.payment and not close_open_page(registration.payment, db):
        raise HTTPException(status_code=409, detail=PAGE_STILL_OPEN)
    tournament = registration.tournament
    amount, currency = amount_due(registration, tournament), tournament.currency

    settings = get_settings()
    keys_missing = (not settings.stripe_secret_key) if provider == "stripe" else (
        not settings.paypal_client_id or not settings.paypal_client_secret)
    sandbox = settings.payment_sandbox_mock and keys_missing
    session = None
    if not sandbox:
        # L'incasso va al negozio del torneo, se ha collegato i suoi conti.
        store = db.get(Organization, tournament.organization_id) if tournament.organization_id else None
        order = stripe_order(registration, store) if provider == "stripe" else paypal_order(registration, store)
        db.commit()
        session = create_stripe_checkout(order) if provider == "stripe" else create_paypal_checkout(order)
        # Intanto il giocatore può aver annullato, o aver pagato al banco.
        registration = db.scalar(select(Registration).where(Registration.id == registration_id)
                                 .execution_options(populate_existing=True))
        if not registration or (registration.payment and registration.payment.status not in UNPAID):
            db.commit()
            if provider == "stripe":
                close_stripe_checkout(session.provider_checkout_id)
            raise HTTPException(status_code=409, detail="L'iscrizione è cambiata mentre si apriva il pagamento: ricarica la pagina")

    payment = registration.payment or Payment(registration_id=registration_id)
    payment.provider = provider
    payment.amount_cents = amount
    payment.currency = currency
    db.add(payment)
    db.flush()
    if sandbox:
        # Il checkout finto dello sviluppo: niente chiavi, niente soldi.
        frontend_url = str(settings.frontend_url).rstrip("/")
        payment.provider_checkout_id = f"sandbox-{provider}-{payment.id}"
        payment.checkout_url = f"{frontend_url}/sandbox-checkout.html?payment_id={payment.id}&provider={provider}"
        payment.payee = ""
    else:
        payment.provider_checkout_id = session.provider_checkout_id
        payment.checkout_url = session.checkout_url
        payment.payee = session.payee
    db.commit()
    return payment


def _ensure_unpaid(payment: Payment | None) -> None:
    """Chi ha già pagato non paga due volte, e un rimborso non si ripaga da solo."""
    if payment is None or payment.status in UNPAID:
        return
    if payment.status == PaymentStatus.PAID:
        raise HTTPException(status_code=409, detail="Questa iscrizione è già pagata")
    raise HTTPException(status_code=409, detail="Su questa iscrizione c'è un rimborso: per pagare di nuovo chiedi all'organizzatore")


PAGE_STILL_OPEN = ("La pagina di pagamento Stripe aperta prima non si chiude: forse il giocatore ha appena pagato. "
                   "Riprova fra un minuto")


def close_open_page(payment: Payment, db: Session) -> bool:
    """Vero se da questo pagamento non possono più arrivare soldi con Stripe.

    Va chiamata prima di buttare via i riferimenti di una pagina aperta: chi
    pagasse lì dopo, pagherebbe a vuoto. PayPal non serve chiuderlo: l'incasso lo
    chiede il sito, e senza riferimento non lo chiede.
    """
    session_id = payment.provider_checkout_id
    if payment.provider != "stripe" or not session_id.startswith("cs_"):
        return True
    db.commit()
    return close_stripe_checkout(session_id)


def close_stripe_checkout(session_id: str) -> bool:
    """Vero se la pagina di pagamento Stripe non può più incassare: chiusa
    adesso, o già scaduta da sola. Falso se è stata pagata o se Stripe non
    risponde: allora l'iscrizione non va tolta.
    """
    stripe.api_key = get_settings().stripe_secret_key
    try:
        stripe.checkout.Session.expire(session_id)
        return True
    except stripe.APIConnectionError:
        return False
    except stripe.StripeError:
        try:
            return stripe.checkout.Session.retrieve(session_id).status == "expired"
        except stripe.StripeError:
            return False


def stripe_order(registration: Registration, store: Organization | None = None) -> CheckoutOrder:
    tournament = registration.tournament
    frontend_url = str(get_settings().frontend_url).rstrip("/")
    amount = amount_due(registration, tournament)
    extra: dict = {}
    payee = ""
    account = store_stripe_account(store)
    if account:
        # Destination charge: l'incasso va al negozio; la piattaforma tiene la sua quota, se c'è.
        intent: dict = {"transfer_data": {"destination": account}}
        fee = platform_fee(amount)
        if fee:
            intent["application_fee_amount"] = fee
        extra["payment_intent_data"] = intent
        payee = f"stripe:{account}"
    body = {
        "mode": "payment",
        "success_url": f"{frontend_url}/grazie.html?t={tournament.ref}&pagamento=ok",
        "cancel_url": cancel_url(tournament),
        "line_items": [
            {
                "price_data": {
                    "currency": tournament.currency.lower(),
                    "product_data": {"name": tournament.name},
                    "unit_amount": amount,
                },
                "quantity": 1,
            }
        ],
        "metadata": {"registration_id": registration.id, "tournament_id": tournament.id},
        **extra,
    }
    return CheckoutOrder(body, payee)


def create_stripe_checkout(order: CheckoutOrder) -> CheckoutSession:
    with stripe_call("{chi} ha rifiutato il pagamento: {motivo}"):
        session = stripe.checkout.Session.create(
            # Scade poco dopo il posto tenuto: dopo, questa pagina non incassa più.
            expires_at=int(time.time()) + STRIPE_SESSION_MINUTES * 60,
            **order.body,
        )
    return CheckoutSession(provider_checkout_id=session.id, checkout_url=session.url, payee=order.payee)


def paypal_order(registration: Registration, store: Organization | None) -> CheckoutOrder:
    """L'ordine PayPal: se il negozio ha la sua email PayPal, l'incasso va lì (payee)."""
    settings = get_settings()
    tournament = registration.tournament
    frontend_url = str(settings.frontend_url).rstrip("/")
    unit: dict = {
        "reference_id": str(registration.id),
        "amount": {"currency_code": tournament.currency, "value": f"{amount_due(registration, tournament) / 100:.2f}"},
        "description": tournament.name,
    }
    store_email = store.paypal_email if store else ""
    if store_email:
        unit["payee"] = {"email_address": store_email}
    body = {
        "intent": "CAPTURE",
        "purchase_units": [unit],
        "application_context": {
            # Si paga su PayPal ("Paga ora"), non "Continua" verso un riepilogo nostro:
            # al ritorno l'ordine si incassa e basta.
            "user_action": "PAY_NOW",
            "return_url": f"{frontend_url}/grazie.html?t={tournament.ref}&pagamento=ok",
            "cancel_url": cancel_url(tournament),
        },
    }
    return CheckoutOrder(body, f"paypal:{store_email}" if store_email else "")


def _paypal_refusal(risposta: httpx.Response, refusal: str) -> ProviderError:
    """PayPal ha detto no: il suo motivo nei log e a chi ha premuto il pulsante.

    Prima diventava un 500 muto, e sullo staging (23/11/2026) "PayPal non va"
    non diceva se erano le credenziali, il beneficiario o altro.
    """
    try:
        corpo = risposta.json()
    except ValueError:
        corpo = {}
    dettagli = corpo.get("details") or [{}]
    motivo = dettagli[0].get("issue") or corpo.get("name") or corpo.get("error") or str(risposta.status_code)
    logger.error("%s: HTTP %s %s", refusal, risposta.status_code, risposta.text[:500])
    return ProviderError(refusal, chi="PayPal", motivo=motivo)


def paypal_base_url() -> str:
    """Sandbox o produzione, secondo `PAYPAL_ENV`."""
    return ("https://api-m.sandbox.paypal.com"
            if get_settings().paypal_env == "sandbox"
            else "https://api-m.paypal.com")


def paypal_access_token(client: httpx.Client) -> str:
    """Un token da spendere subito, con le credenziali dell'applicazione."""
    settings = get_settings()
    if not settings.paypal_client_id or not settings.paypal_client_secret:
        raise HTTPException(status_code=503, detail="PayPal non è configurato")
    credenziali = f"{settings.paypal_client_id}:{settings.paypal_client_secret}".encode()
    risposta = client.post(
        f"{paypal_base_url()}/v1/oauth2/token",
        headers={"Authorization": f"Basic {base64.b64encode(credenziali).decode()}"},
        data={"grant_type": "client_credentials"},
    )
    if risposta.is_error:
        raise _paypal_refusal(risposta, "{chi} ha rifiutato le credenziali: {motivo}")
    return risposta.json()["access_token"]


def paypal_webhook_is_authentic(headers: Mapping[str, str], event: dict) -> bool:
    """Chiede a PayPal se quella notifica l'ha mandata davvero lui.

    L'endpoint delle notifiche è pubblico: senza questa domanda, chiunque ne
    conosca l'indirizzo può dichiarare pagata l'iscrizione di chiunque. La firma
    si verifica contro l'identificativo del webhook, che sta nel cruscotto di
    PayPal e che il server non pubblica mai.
    """
    settings = get_settings()
    if not settings.paypal_webhook_id:
        return False
    intestazioni = {
        "auth_algo": headers.get("paypal-auth-algo", ""),
        "cert_url": headers.get("paypal-cert-url", ""),
        "transmission_id": headers.get("paypal-transmission-id", ""),
        "transmission_sig": headers.get("paypal-transmission-sig", ""),
        "transmission_time": headers.get("paypal-transmission-time", ""),
    }
    if not all(intestazioni.values()):
        return False
    with paypal_client() as client:
        token = paypal_access_token(client)
        risposta = client.post(
            f"{paypal_base_url()}/v1/notifications/verify-webhook-signature",
            headers={"Authorization": f"Bearer {token}"},
            json={**intestazioni, "webhook_id": settings.paypal_webhook_id, "webhook_event": event},
        )
    risposta.raise_for_status()
    return risposta.json().get("verification_status") == "SUCCESS"


def capture_paypal_order(order_id: str) -> str:
    """Incassa un ordine approvato, e restituisce l'identificativo dell'incasso.

    L'ordine nasce con `intent: CAPTURE`: l'approvazione del compratore **non**
    muove i soldi, serve questa chiamata. Finché mancava, un'iscrizione
    risultava pagata e il negozio non vedeva un euro. L'identificativo che torna
    serve anche a rimborsare: quello dell'ordine non basta.
    """
    with paypal_client() as client:
        token = paypal_access_token(client)
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        risposta = client.post(f"{paypal_base_url()}/v2/checkout/orders/{order_id}/capture", headers=headers)
        # Lo incassano in due: il ritorno del giocatore e la notifica di PayPal.
        # Chi arriva secondo trova l'ordine già incassato e lo rilegge.
        if risposta.status_code == 422 and "ORDER_ALREADY_CAPTURED" in risposta.text:
            risposta = client.get(f"{paypal_base_url()}/v2/checkout/orders/{order_id}", headers=headers)
    risposta.raise_for_status()
    incassi = risposta.json().get("purchase_units", [{}])[0].get("payments", {}).get("captures", [])
    # Solo un incasso concluso: uno "PENDING" (verifiche di PayPal) non è ancora denaro.
    return incassi[0]["id"] if incassi and incassi[0].get("status") == "COMPLETED" else ""


def create_paypal_checkout(order: CheckoutOrder) -> CheckoutSession:
    with paypal_client() as client:
        access_token = paypal_access_token(client)
        order_response = client.post(
            f"{paypal_base_url()}/v2/checkout/orders",
            headers={"Authorization": f"Bearer {access_token}"},
            json=order.body,
        )
    if order_response.is_error:
        raise _paypal_refusal(order_response, "{chi} ha rifiutato il pagamento: {motivo}")
    created = order_response.json()
    approve_url = next(
        (link["href"] for link in created.get("links", []) if link.get("rel") == "approve"),
        "",
    )
    return CheckoutSession(provider_checkout_id=created["id"], checkout_url=approve_url, payee=order.payee)


def refund_at_provider(payment: Payment, db: Session) -> bool:
    """Restituisce i soldi dal fornitore che li ha incassati.

    Vero se il rimborso è partito, o se era un pagamento di prova e non c'è
    niente da restituire. Falso se il sito non può farlo da sé: pagato al banco,
    o incassato sul PayPal del negozio, che rimborsa da lì. Se il fornitore
    rifiuta o tace risale un `ProviderError` col motivo, e il pagamento resta
    com'era: si può riprovare, perché un rimborso già fatto vale come riuscito.

    È l'unico posto che muove i soldi indietro: lo usano il rimborso deciso
    dall'organizzatore e l'annullamento del giocatore. Prima l'annullamento
    segnava "rimborsato" senza chiamare nessuno (24/11/2026).
    """
    settings = get_settings()
    provider, reference, payee = payment.provider, payment.provider_payment_id, payment.payee
    db.commit()
    if provider == "stripe":
        if not settings.stripe_secret_key or not reference:
            return settings.payment_sandbox_mock
        refund_stripe_payment(reference, to_store=payee.startswith("stripe:"))
        return True
    if provider == "paypal":
        if payee.startswith("paypal:"):
            return False
        if settings.payment_sandbox_mock:
            return True
        refund_paypal_capture(reference)
        return True
    return False


def refund_now(payment: Payment, db: Session) -> bool:
    """Prova a restituire un pagamento già segnato "Rimborso richiesto".

    Vero se il rimborso è partito, e allora il pagamento diventa "Rimborsato".
    Falso se resta da decidere all'organizzatore: pagato al banco, incassato sul
    PayPal del negozio, o rifiutato dal fornitore (il motivo va nei log).
    La richiesta si scrive prima di chiamare: se poi qualcosa si rompe resta un
    rimborso da decidere, mai soldi senza traccia.
    """
    try:
        done = refund_at_provider(payment, db)
    except Exception:
        logger.exception("Rimborso del pagamento %s non partito: resta da decidere", payment.id)
        return False
    if done:
        payment.status = PaymentStatus.REFUNDED
        db.commit()
    return done


def refund_stripe_payment(payment_intent: str, to_store: bool) -> None:
    # Pagato al negozio: il rimborso riprende il bonifico e restituisce la quota della piattaforma.
    store_paid = {"reverse_transfer": True, "refund_application_fee": True} if to_store else {}
    with stripe_call("{chi} ha rifiutato il rimborso: {motivo}"):
        try:
            stripe.Refund.create(payment_intent=payment_intent, **store_paid)
        except stripe.InvalidRequestError as exc:
            # I soldi sono già tornati: un doppio clic, o una risposta persa per strada.
            if exc.code != "charge_already_refunded":
                raise


def refund_paypal_capture(capture_id: str) -> None:
    if not capture_id:
        raise HTTPException(status_code=409, detail="Manca l'identificativo dell'incasso PayPal")
    with paypal_client() as client:
        access_token = paypal_access_token(client)
        risposta = client.post(
            f"{paypal_base_url()}/v2/payments/captures/{capture_id}/refund",
            headers={"Authorization": f"Bearer {access_token}"},
            json={},
        )
    if risposta.is_error and "CAPTURE_FULLY_REFUNDED" not in risposta.text:
        raise _paypal_refusal(risposta, "{chi} ha rifiutato il rimborso: {motivo}")
