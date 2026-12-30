"""
test_slow_providers.py — Stripe e PayPal che tardano, rifiutano o si ripetono.

Un fornitore lento non ferma il sito: la chiamata gira fuori dal ciclo del server,
senza tenere né il lock del torneo né una connessione. Un rifiuto dice il motivo.
E una notifica ripetuta giorni dopo non riporta "pagato" un rimborso.
"""
import asyncio
import json
import threading
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import stripe
from sqlalchemy import func, select

from backend.app.core.config import get_settings
from backend.app.db import engine, get_db
from backend.app.main import app
from backend.app.models import Payment, PaymentStatus, Registration
from backend.app.services import payments as service

ROOT = Path(__file__).resolve().parent.parent
PASSWORD = "supersecret123"


def _user(client, email, role="player"):
    client.post("/api/auth/register", json={
        "email": email, "display_name": email.split("@")[0], "password": PASSWORD, "role": role})
    login = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _tournament(client, organizer, **extra):
    body = {"name": "Incassi", "format": "Modern", "starts_on": "2027-06-01", "capacity": 32,
            "entry_fee_cents": 1500, "currency": "EUR", "status": "published", "decklist_required": False,
            "pay_at_event": True, "pay_stripe": True, "pay_paypal": True, **extra}
    created = client.post("/api/tournaments", headers=organizer, json=body)
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _payment(db_session, tid) -> Payment:
    db_session.expire_all()
    return db_session.scalar(select(Payment).join(Registration).where(Registration.tournament_id == tid))


@pytest.fixture
def stripe_keys(monkeypatch):
    """Stripe con le chiavi. `pages` sono le sessioni aperte, `closed` quelle chiuse."""
    monkeypatch.setattr(get_settings(), "stripe_secret_key", "sk_test_platform")
    monkeypatch.setattr(get_settings(), "stripe_webhook_secret", "whsec_test")
    calls = SimpleNamespace(pages=[], closed=[], complete=set(), refund_error=None, refunds=[], event=None)

    def create(**kwargs):
        calls.pages.append(f"cs_{len(calls.pages) + 1}")
        return SimpleNamespace(id=calls.pages[-1], url=f"https://checkout.stripe.test/{calls.pages[-1]}")

    def expire(session_id, stripe_account=None):
        if session_id in calls.complete:
            raise stripe.InvalidRequestError("Session is not open", None)
        calls.closed.append(session_id)

    def refund(**kwargs):
        if calls.refund_error:
            raise calls.refund_error
        calls.refunds.append(kwargs["payment_intent"])

    monkeypatch.setattr(stripe.checkout.Session, "create", create)
    monkeypatch.setattr(stripe.checkout.Session, "expire", expire)
    monkeypatch.setattr(stripe.checkout.Session, "retrieve",
                        lambda session_id, stripe_account=None: SimpleNamespace(
                            status="complete" if session_id in calls.complete else "open"))
    monkeypatch.setattr(service, "store_stripe_account", lambda store: "acct_negozio")
    monkeypatch.setattr(stripe.PaymentIntent, "retrieve",
                        lambda intent, stripe_account=None: SimpleNamespace(application_fee_amount=None))
    monkeypatch.setattr(stripe.Refund, "create", refund)
    monkeypatch.setattr(stripe.Webhook, "construct_event", lambda payload, signature, secret: calls.event)
    return calls


# ── Lento ─────────────────────────────────────────────────────────────────

def test_a_slow_stripe_holds_up_neither_the_site_nor_the_other_players(client, db_session, stripe_keys, monkeypatch):
    """Cinque persone pagano insieme e Stripe non risponde: si aspettano tutte lì
    dentro, nello stesso momento. Intanto una pagina qualsiasi si apre, e il
    database non ha né connessioni né lock tenuti per loro.

    Prima la chiamata fermava il ciclo del server, e la seconda iscrizione
    aspettava la prima sul lock del torneo: insieme non ci sarebbero arrivate mai.
    """
    tid = _tournament(client, _user(client, "lento-org@example.com", role="organizer"))
    players = [_user(client, f"lento-{i}@example.com") for i in range(5)]
    db_session.close()
    # Una sessione per richiesta, come in produzione.
    app.dependency_overrides.pop(get_db, None)

    everyone = threading.Barrier(len(players) + 1, timeout=20)
    answered = threading.Event()
    create = stripe.checkout.Session.create

    def slow(**kwargs):
        everyone.wait()
        assert answered.wait(timeout=20)
        return create(**kwargs)

    monkeypatch.setattr(stripe.checkout.Session, "create", slow)
    seen = {}

    async def opening_day():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", timeout=60) as web:
            joins = [asyncio.create_task(web.post(f"/api/tournaments/{tid}/registrations", headers=player,
                                                  json={"payment_method": "stripe"})) for player in players]
            try:
                await asyncio.to_thread(everyone.wait)
                seen["connections"] = engine.pool.checkedout()
                seen["page"] = (await asyncio.wait_for(web.get(f"/api/tournaments/{tid}"), timeout=10)).status_code
            finally:
                answered.set()
            return await asyncio.gather(*joins)

    answers = asyncio.run(opening_day())

    assert [a.status_code for a in answers] == [201] * 5
    assert len({a.json()["checkout_url"] for a in answers}) == 5
    assert seen == {"connections": 0, "page": 200}


def test_stripe_is_not_waited_for_minutes():
    assert stripe.max_network_retries == 1
    assert stripe.default_http_client._timeout == service.PROVIDER_TIMEOUT <= 15


@pytest.mark.parametrize("provider", ["stripe", "paypal"])
def test_a_silent_provider_leaves_nobody_registered(client, db_session, stripe_keys, monkeypatch, provider):
    """Non risponde: lo dice, il posto torna libero, e si può riprovare al banco."""
    def stripe_silent(**kwargs):
        raise stripe.APIConnectionError("timeout")

    def paypal_silent(request):
        raise httpx.ConnectTimeout("timeout")

    monkeypatch.setattr(get_settings(), "paypal_client_id", "id-di-prova")
    monkeypatch.setattr(get_settings(), "paypal_client_secret", "segreto-di-prova")
    monkeypatch.setattr(stripe.checkout.Session, "create", stripe_silent)
    real = httpx.Client
    monkeypatch.setattr(service.httpx, "Client",
                        lambda **kw: real(transport=httpx.MockTransport(paypal_silent), **kw))
    tid = _tournament(client, _user(client, "muto-org@example.com", role="organizer"))
    player = _user(client, "muto@example.com")
    url = f"/api/tournaments/{tid}/registrations"

    answer = client.post(url, headers=player, json={"payment_method": provider})

    name = {"stripe": "Stripe", "paypal": "PayPal"}[provider]
    assert answer.status_code == 502
    assert answer.json()["detail"] == f"{name} non risponde: riprova fra qualche minuto"
    assert db_session.scalar(select(func.count(Registration.id))) == 0
    assert client.post(url, headers=player, json={"payment_method": "at_event"}).status_code == 201


def test_a_seat_freed_by_a_refused_payment_goes_to_the_waitlist(client, db_session, stripe_keys, monkeypatch):
    """Mentre si aspettava Stripe il posto era occupato: se Stripe dice di no,
    chi nel frattempo è finito in lista d'attesa entra."""
    tid = _tournament(client, _user(client, "coda-org@example.com", role="organizer"), capacity=2)
    client.post(f"/api/tournaments/{tid}/registrations", headers=_user(client, "coda-0@example.com"),
                json={"payment_method": "at_event"})
    late = _user(client, "coda-2@example.com")

    def refuse(**kwargs):
        waiting = client.post(f"/api/tournaments/{tid}/registrations", headers=late, json={"payment_method": "at_event"})
        assert waiting.json()["waitlisted"] is True
        raise stripe.InvalidRequestError("No such destination", None)

    monkeypatch.setattr(stripe.checkout.Session, "create", refuse)
    refused = client.post(f"/api/tournaments/{tid}/registrations", headers=_user(client, "coda-1@example.com"),
                          json={"payment_method": "stripe"})

    assert refused.status_code == 502
    assert client.get(f"/api/tournaments/{tid}/my-registration", headers=late).json()["waitlisted"] is False


# ── Le notifiche ripetute ─────────────────────────────────────────────────

def _paypal_order_paid(client, db_session, monkeypatch):
    """Un'iscrizione pagata con PayPal; PayPal è finto e conta gli incassi."""
    from backend.app.routers import payments as router

    settings = get_settings()
    monkeypatch.setattr(settings, "paypal_client_id", "id-di-prova")
    monkeypatch.setattr(settings, "paypal_client_secret", "segreto-di-prova")
    monkeypatch.setattr(settings, "paypal_webhook_id", "WH-PROVA")
    captures = []
    monkeypatch.setattr(service, "create_paypal_checkout",
                        lambda order: service.CheckoutSession("ORDINE-1", "https://paypal.test/approva"))
    monkeypatch.setattr(router, "paypal_webhook_is_authentic", lambda headers, event: True)
    monkeypatch.setattr(router, "capture_paypal_order", lambda order: captures.append(order) or "INCASSO-1")
    tid = _tournament(client, _user(client, "pp-org@example.com", role="organizer"))
    player = _user(client, "pp@example.com")
    client.post(f"/api/tournaments/{tid}/registrations", headers=player, json={"payment_method": "paypal"})
    client.post("/api/payments/paypal/webhook", json=CAPTURED)
    assert _payment(db_session, tid).status == PaymentStatus.PAID
    return tid, player, captures


CAPTURED = {"event_type": "PAYMENT.CAPTURE.COMPLETED", "resource": {
    "id": "INCASSO-1", "supplementary_data": {"related_ids": {"order_id": "ORDINE-1"}}}}
APPROVED = {"event_type": "CHECKOUT.ORDER.APPROVED", "resource": {"id": "ORDINE-1"}}


@pytest.mark.parametrize("status", [PaymentStatus.REFUNDED, PaymentStatus.REFUND_REQUESTED])
def test_an_old_paypal_notification_does_not_undo_a_refund(client, db_session, monkeypatch, status):
    tid, player, captures = _paypal_order_paid(client, db_session, monkeypatch)
    payment = _payment(db_session, tid)
    payment.status = status
    db_session.commit()

    assert client.post("/api/payments/paypal/webhook", json=CAPTURED).status_code == 200
    assert client.post("/api/payments/paypal/webhook", json=APPROVED).status_code == 200
    back = client.post("/api/payments/paypal/capture", headers=player, json={"order_id": "ORDINE-1"})

    assert back.json() == {"status": status}
    assert _payment(db_session, tid).status == status
    assert captures == [], "un ordine rimborsato non si incassa di nuovo"


def test_an_old_stripe_notification_does_not_undo_a_refund(client, db_session, stripe_keys):
    tid = _tournament(client, _user(client, "st-org@example.com", role="organizer"))
    client.post(f"/api/tournaments/{tid}/registrations", headers=_user(client, "st@example.com"),
                json={"payment_method": "stripe"})
    stripe_keys.event = {"type": "checkout.session.completed", "account": "acct_negozio", "data": {"object": {
        "id": "cs_1", "payment_status": "paid", "payment_intent": "pi_1"}}}
    client.post("/api/payments/stripe/webhook", content=b"{}")
    payment = _payment(db_session, tid)
    assert (payment.status, payment.provider_payment_id) == (PaymentStatus.PAID, "pi_1")
    payment.status = PaymentStatus.REFUNDED
    db_session.commit()

    assert client.post("/api/payments/stripe/webhook", content=b"{}").status_code == 200
    assert _payment(db_session, tid).status == PaymentStatus.REFUNDED


def test_a_paypal_notification_that_is_not_json_is_refused(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "paypal_webhook_id", "WH-PROVA")
    for body in (b"non json", b"[]"):
        assert client.post("/api/payments/paypal/webhook", content=body).status_code == 400


# ── I rimborsi ────────────────────────────────────────────────────────────

def _paid_with_stripe(client, db_session, stripe_keys):
    organizer = _user(client, "rimb-org@example.com", role="organizer")
    tid = _tournament(client, organizer)
    client.post(f"/api/tournaments/{tid}/registrations", headers=_user(client, "rimb@example.com"),
                json={"payment_method": "stripe"})
    payment = _payment(db_session, tid)
    payment.status, payment.provider_payment_id = PaymentStatus.PAID, "pi_1"
    db_session.commit()
    return organizer, tid, f"/api/tournaments/{tid}/payments/{payment.id}/refund"


def test_a_refused_refund_says_why_and_can_be_tried_again(client, db_session, stripe_keys, monkeypatch):
    alerts = []
    monkeypatch.setattr("backend.app.main.send_alert", lambda *a, **k: alerts.append(a))
    organizer, tid, url = _paid_with_stripe(client, db_session, stripe_keys)
    stripe_keys.refund_error = stripe.InvalidRequestError(
        "Insufficient funds in Stripe account", None, code="balance_insufficient")

    refused = client.post(url, headers=organizer, json={"approve": True})

    assert refused.status_code == 502
    assert refused.json()["detail"] == "Stripe ha rifiutato il rimborso: Insufficient funds in Stripe account"
    assert refused.json()["errors"] == [{"label": "", "text": "{chi} ha rifiutato il rimborso: {motivo}",
                                         "params": {"chi": "Stripe", "motivo": "Insufficient funds in Stripe account"}}]
    assert alerts == [], "un no di Stripe non è un guasto del sito"
    assert _payment(db_session, tid).status == PaymentStatus.PAID

    stripe_keys.refund_error = None
    assert client.post(url, headers=organizer, json={"approve": True}).json()["status"] == "refunded"
    assert stripe_keys.refunds == ["pi_1"]


def test_money_already_returned_counts_as_refunded(client, db_session, stripe_keys):
    """Rimborsato dal cruscotto di Stripe, o risposta persa al primo tentativo."""
    organizer, tid, url = _paid_with_stripe(client, db_session, stripe_keys)
    stripe_keys.refund_error = stripe.InvalidRequestError(
        "Charge has already been refunded", None, code="charge_already_refunded")

    assert client.post(url, headers=organizer, json={"approve": True}).json()["status"] == "refunded"
    assert _payment(db_session, tid).status == PaymentStatus.REFUNDED


@pytest.mark.parametrize(("issue", "refused"), [("CAPTURE_FULLY_REFUNDED", False), ("REFUND_NOT_ALLOWED", True)])
def test_paypal_refunds_follow_the_same_rules(monkeypatch, issue, refused):
    monkeypatch.setattr(get_settings(), "paypal_client_id", "id-di-prova")
    monkeypatch.setattr(get_settings(), "paypal_client_secret", "segreto-di-prova")

    def paypal(request):
        if request.url.path == "/v1/oauth2/token":
            return httpx.Response(200, json={"access_token": "t"})
        return httpx.Response(422, json={"details": [{"issue": issue}]})

    real = httpx.Client
    monkeypatch.setattr(service.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(paypal), **kw))
    if refused:
        with pytest.raises(service.ProviderError, match=f"PayPal ha rifiutato il rimborso: {issue}"):
            service.refund_paypal_capture("INCASSO-1")
    else:
        service.refund_paypal_capture("INCASSO-1")


# ── Pagare due volte ──────────────────────────────────────────────────────

def _held_with_stripe(client, db_session):
    organizer = _user(client, "banco-org@example.com", role="organizer")
    tid = _tournament(client, organizer)
    player = _user(client, "banco@example.com")
    rid = client.post(f"/api/tournaments/{tid}/registrations", headers=player,
                      json={"payment_method": "stripe"}).json()["id"]
    return organizer, player, tid, f"/api/tournaments/{tid}/registrations/{rid}/mark-paid"


def test_paid_at_the_desk_closes_the_online_page(client, db_session, stripe_keys):
    organizer, _, tid, mark = _held_with_stripe(client, db_session)

    assert client.post(mark, headers=organizer).status_code == 200

    payment = _payment(db_session, tid)
    assert stripe_keys.closed == ["cs_1"]
    assert (payment.provider, payment.status, payment.provider_checkout_id, payment.checkout_url) == (
        "cash", PaymentStatus.PAID, "", "")


def test_the_desk_waits_if_the_player_has_just_paid_online(client, db_session, stripe_keys):
    organizer, _, tid, mark = _held_with_stripe(client, db_session)
    stripe_keys.complete.add("cs_1")

    assert client.post(mark, headers=organizer).status_code == 409

    payment = _payment(db_session, tid)
    assert (payment.provider, payment.status) == ("stripe", PaymentStatus.PENDING)


def test_paying_again_closes_the_page_before_and_a_paid_one_does_not_reopen(client, db_session, stripe_keys):
    _, player, tid, _ = _held_with_stripe(client, db_session)
    again = f"/api/tournaments/{tid}/checkout"

    assert client.post(again, headers=player, json={"provider": "stripe"}).status_code == 200
    assert (stripe_keys.pages, stripe_keys.closed) == (["cs_1", "cs_2"], ["cs_1"])

    payment = _payment(db_session, tid)
    for status in (PaymentStatus.PAID, PaymentStatus.REFUNDED):
        payment.status = status
        db_session.commit()
        assert client.post(again, headers=player, json={"provider": "stripe"}).status_code == 409
        payment = _payment(db_session, tid)
        assert (payment.status, payment.provider_checkout_id) == (status, "cs_2")


def test_the_reasons_are_translated():
    source = (ROOT / "backend/app/services/payments.py").read_text("utf-8")
    phrases = {"{chi} ha rifiutato il pagamento: {motivo}", "{chi} ha rifiutato il rimborso: {motivo}",
               "{chi} ha rifiutato le credenziali: {motivo}", "{chi} non risponde: riprova fra qualche minuto"}
    assert all(phrase in source for phrase in phrases)
    phrases |= {service.PAGE_STILL_OPEN, "{chi} ha rifiutato il collegamento del conto: {motivo}"}
    for language in ("en", "es", "fr", "de"):
        known = json.loads((ROOT / f"frontend/locales/{language}.json").read_text("utf-8"))
        assert sorted(phrases - known.keys()) == [], language
