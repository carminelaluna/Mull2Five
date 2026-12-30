"""
test_store_payments.py — Gli incassi online vanno al negozio.

Stripe Connect: il negozio collega il suo conto e i pagamenti con carta si fanno
lì sopra (direct charge), con la quota della piattaforma se c'è. Senza conto si
paga al banco. PayPal: l'email PayPal del negozio è il beneficiario dell'ordine. Stripe qui è finto: nessuna chiamata esce dal test.
"""
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest
import stripe
from stripe.v2.core import AccountLinkService, AccountService

from backend.app.core.config import get_settings
from backend.app.models import Organization, Payment, Registration
from backend.app.services.registrations import release_unpaid_holds


def _register_user(client, email, role="player"):
    client.post("/api/auth/register", json={
        "email": email, "display_name": email.split("@")[0],
        "password": "supersecret123", "role": role,
    })
    login = client.post("/api/auth/login", json={"email": email, "password": "supersecret123"})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _store(client, email="pay-owner@example.com", name="Carte e Draghi"):
    owner = _register_user(client, email, role="organizer")
    slug = client.post("/api/organizations/mine", headers=owner, json={"name": name, "city": "Pavia"}).json()["slug"]
    return owner, slug


def _tournament(client, owner, **extra):
    body = {
        "name": "Modern del venerdì", "format": "Modern",
        "starts_on": str(date.today() + timedelta(days=6)), "start_time": "20:00",
        "capacity": 16, "entry_fee_cents": 2000, "currency": "EUR", "status": "published",
        "pay_at_event": True, "pay_stripe": True, "pay_paypal": True, "decklist_required": False,
    }
    body.update(extra)
    created = client.post("/api/tournaments", headers=owner, json=body)
    assert created.status_code == 201, created.text
    return created.json()["id"]


@pytest.fixture
def fake_stripe(monkeypatch):
    """Un finto Stripe: registra le chiamate e risponde come l'API vera."""
    settings = get_settings()
    monkeypatch.setattr(settings, "stripe_secret_key", "sk_test_platform")
    monkeypatch.setattr(settings, "stripe_webhook_secret", "whsec_test")
    calls: dict = {"charges_enabled": True}

    def account_create(_service, params):
        calls["account"] = params
        return SimpleNamespace(id="acct_store1")

    def account_link_create(_service, params):
        calls["link"] = params
        return SimpleNamespace(url="https://connect.stripe.test/onboarding")

    def session_create(**kwargs):
        calls["session"] = kwargs
        return SimpleNamespace(id="cs_1", url="https://checkout.stripe.test/cs_1")

    def session_expire(session_id, stripe_account=None):
        calls["expired"] = (session_id, stripe_account)

    def refund_create(**kwargs):
        calls["refund"] = kwargs
        return SimpleNamespace(id="re_1")

    monkeypatch.setattr(AccountService, "create", account_create)
    monkeypatch.setattr(AccountLinkService, "create", account_link_create)
    monkeypatch.setattr(stripe.Account, "retrieve",
                        lambda account_id: SimpleNamespace(id=account_id, charges_enabled=calls["charges_enabled"]))
    monkeypatch.setattr(stripe.checkout.Session, "create", session_create)
    monkeypatch.setattr(stripe.checkout.Session, "expire", session_expire)
    monkeypatch.setattr(stripe.PaymentIntent, "retrieve",
                        lambda intent, stripe_account=None: SimpleNamespace(application_fee_amount=calls.get("fee")))
    monkeypatch.setattr(stripe.Refund, "create", refund_create)
    monkeypatch.setattr(stripe.Webhook, "construct_event", lambda payload, signature, secret: calls["event"])
    return calls


def _connect(client, owner, slug):
    assert client.post(f"/api/organizations/{slug}/stripe/connect", headers=owner).status_code == 200
    return client.post(f"/api/organizations/{slug}/stripe/refresh", headers=owner).json()


def test_the_owner_connects_the_store_stripe_account(client, fake_stripe):
    owner, slug = _store(client)
    status = client.get(f"/api/organizations/{slug}/payments", headers=owner).json()
    assert (status["stripe_available"], status["stripe_status"]) == (True, "none")

    link = client.post(f"/api/organizations/{slug}/stripe/connect", headers=owner).json()
    assert link["url"] == "https://connect.stripe.test/onboarding"
    # Commissioni, contestazioni e saldo negativo restano fra il negozio e Stripe.
    account = fake_stripe["account"]
    assert account["defaults"]["responsibilities"] == {"fees_collector": "stripe", "losses_collector": "stripe"}
    assert account["dashboard"] == "full"
    assert account["configuration"]["merchant"]["capabilities"]["card_payments"] == {"requested": True}
    assert fake_stripe["link"]["account"] == "acct_store1"
    assert client.get(f"/api/organizations/{slug}/payments", headers=owner).json()["stripe_status"] == "pending"

    assert client.post(f"/api/organizations/{slug}/stripe/refresh", headers=owner).json()["stripe_status"] == "active"

    # Stripe avvisa se l'account non può più incassare.
    _stripe_says(client, fake_stripe, "account.updated", {"id": "acct_store1", "charges_enabled": False})
    assert client.get(f"/api/organizations/{slug}/payments", headers=owner).json()["stripe_status"] == "pending"

    staff = _register_user(client, "pay-staff@example.com", role="organizer")
    client.post(f"/api/organizations/{slug}/members", headers=owner, json={"email": "pay-staff@example.com", "role": "organizer"})
    assert client.post(f"/api/organizations/{slug}/stripe/connect", headers=staff).status_code == 403


def _stripe_says(client, fake_stripe, kind, obj, account="acct_store1", **event):
    fake_stripe["event"] = {"type": kind, "account": account, "data": {"object": obj}, **event}
    return client.post("/api/payments/stripe/webhook", content=b"{}", headers={"stripe-signature": "t=1"})


def _paying_by_card(client, name):
    """Un negozio col conto collegato, e un giocatore con la pagina Stripe aperta."""
    owner, slug = _store(client, f"{name}-owner@example.com", f"Negozio {name}")
    assert _connect(client, owner, slug)["stripe_status"] == "active"
    tid = _tournament(client, owner)
    player = _register_user(client, f"{name}-player@example.com")
    client.post(f"/api/tournaments/{tid}/registrations", headers=player, json={})
    payment = client.post(f"/api/tournaments/{tid}/checkout", headers=player, json={"provider": "stripe"}).json()
    return owner, slug, tid, player, payment


PAGATA = {"id": "cs_1", "payment_intent": "pi_1"}


def test_card_payments_are_made_on_the_store_account(client, fake_stripe, monkeypatch):
    """Incassa il negozio, che paga le commissioni di Stripe; a noi va la percentuale intera."""
    monkeypatch.setattr(get_settings(), "platform_fee_percent", 5.0)
    owner, _, tid, _, payment = _paying_by_card(client, "diretto")
    assert payment["checkout_url"] == "https://checkout.stripe.test/cs_1"
    assert fake_stripe["session"]["stripe_account"] == "acct_store1"
    assert fake_stripe["session"]["payment_intent_data"] == {"application_fee_amount": 100}   # il 5% di 20 €

    fake_stripe["fee"] = 100
    _stripe_says(client, fake_stripe, "checkout.session.completed", PAGATA)
    refunded = client.post(f"/api/tournaments/{tid}/payments/{payment['id']}/refund", headers=owner, json={"approve": True})
    assert refunded.status_code == 200 and refunded.json()["status"] == "refunded"
    assert fake_stripe["refund"] == {"payment_intent": "pi_1", "stripe_account": "acct_store1", "refund_application_fee": True}


def test_without_a_fee_the_refund_does_not_ask_for_it_back(client, fake_stripe, monkeypatch):
    """Chiedere indietro una percentuale che non c'è può far rifiutare tutto il rimborso."""
    monkeypatch.setattr(get_settings(), "platform_fee_percent", 0.0)
    owner, _, tid, _, payment = _paying_by_card(client, "zero")
    assert "payment_intent_data" not in fake_stripe["session"]

    _stripe_says(client, fake_stripe, "checkout.session.completed", PAGATA)
    monkeypatch.setattr(get_settings(), "platform_fee_percent", 5.0)   # cambiata dopo: conta quella di allora
    client.post(f"/api/tournaments/{tid}/payments/{payment['id']}/refund", headers=owner, json={"approve": True})
    assert fake_stripe["refund"] == {"payment_intent": "pi_1", "stripe_account": "acct_store1"}


def test_only_the_account_that_was_paid_can_say_so(client, fake_stripe, db_session):
    """Le notifiche arrivano dai conti di tutti i negozi: quella di un altro non vale."""
    *_, payment = _paying_by_card(client, "altrui")

    _stripe_says(client, fake_stripe, "checkout.session.completed", PAGATA, account="acct_altro")
    assert _pagamento(db_session, payment["id"]).status != "paid"

    _stripe_says(client, fake_stripe, "checkout.session.completed", PAGATA)
    assert _pagamento(db_session, payment["id"]).status == "paid"


# ── I metodi lenti (addebito SEPA, Multibanco): i soldi arrivano dopo giorni ──

IN_CORSO = {**PAGATA, "payment_status": "unpaid"}
SOLDI_ARRIVATI = {**PAGATA, "payment_status": "paid"}


def _posto_tenuto(client, name, **extra):
    """Un iscritto che ha scelto un metodo lento, un'ora dopo aver chiuso la pagina."""
    owner, slug = _store(client, f"{name}-owner@example.com", f"Negozio {name}")
    assert _connect(client, owner, slug)["stripe_status"] == "active"
    tid = _tournament(client, owner, **extra)
    player = _register_user(client, f"{name}-player@example.com")
    body = {"payment_method": "stripe"}
    reg = client.post(f"/api/tournaments/{tid}/registrations", headers=player, json=body).json()
    return owner, tid, player, reg["id"]


def _scade(db_session, reg_id):
    db_session.expire_all()
    db_session.get(Registration, reg_id).payment_due_by = datetime.now(UTC) - timedelta(hours=1)
    db_session.commit()


def _mia(client, tid, player):
    return client.get(f"/api/tournaments/{tid}/my-registration", headers=player)


def test_a_slow_payment_keeps_the_seat_until_the_money_comes(client, fake_stripe, db_session):
    """Dopo mezz'ora spariva l'iscrizione col suo pagamento: chi aveva pagato
    restava fuori, e dei soldi non c'era traccia (30/12/2026)."""
    _, tid, player, reg_id = _posto_tenuto(client, "lento")

    _stripe_says(client, fake_stripe, "checkout.session.completed", IN_CORSO)
    _scade(db_session, reg_id)

    assert release_unpaid_holds(db_session) == 0
    assert _mia(client, tid, player).json()["payment_status"] == "processing"
    _stripe_says(client, fake_stripe, "checkout.session.async_payment_succeeded", SOLDI_ARRIVATI)
    mia = _mia(client, tid, player).json()
    assert (mia["payment_status"], mia["payment_due_by"]) == ("paid", None)
    # Una notifica in ritardo non lo riporta indietro.
    _stripe_says(client, fake_stripe, "checkout.session.completed", IN_CORSO)
    assert _mia(client, tid, player).json()["payment_status"] == "paid"


def test_a_slow_payment_that_fails_frees_the_seat_and_says_so(client, fake_stripe):
    _, tid, player, _ = _posto_tenuto(client, "fallito", capacity=2)
    client.post(f"/api/tournaments/{tid}/registrations", json={"payment_method": "at_event"},
                headers=_register_user(client, "fallito-b@example.com"))
    waiting = _register_user(client, "fallito-c@example.com")
    client.post(f"/api/tournaments/{tid}/registrations", headers=waiting, json={"payment_method": "at_event"})
    assert _mia(client, tid, waiting).json()["waitlisted"] is True
    _stripe_says(client, fake_stripe, "checkout.session.completed", IN_CORSO)

    _stripe_says(client, fake_stripe, "checkout.session.async_payment_failed", IN_CORSO)

    assert _mia(client, tid, player).status_code == 404
    assert _mia(client, tid, waiting).json()["waitlisted"] is False
    inbox = client.get("/api/notifications", headers=player).json()
    assert [n["kind"] for n in inbox["items"]][0] == "payment_failed"
    again = client.post(f"/api/tournaments/{tid}/registrations", headers=player, json={"payment_method": "at_event"})
    assert again.status_code == 201


def test_money_for_a_cancelled_registration_asks_for_a_refund(client, fake_stripe, db_session):
    _, tid, player, _ = _posto_tenuto(client, "ripensato")
    _stripe_says(client, fake_stripe, "checkout.session.completed", IN_CORSO)
    client.post(f"/api/tournaments/{tid}/my-registration/cancel", headers=player)

    _stripe_says(client, fake_stripe, "checkout.session.async_payment_succeeded", SOLDI_ARRIVATI)

    payment = db_session.query(Payment).one()
    db_session.refresh(payment)
    assert (payment.status, payment.provider_payment_id) == ("refund_requested", "pi_1")
    assert payment.refund_requested_at is not None


def test_removing_the_unpaid_leaves_who_is_paying(client, fake_stripe):
    owner, tid, *_ = _posto_tenuto(client, "togli")
    _stripe_says(client, fake_stripe, "checkout.session.completed", IN_CORSO)
    assert client.post(f"/api/tournaments/{tid}/drop-unpaid", headers=owner).json()["dropped"] == []


def test_money_without_a_registration_leaves_a_trace(client, fake_stripe, caplog):
    ours = {**SOLDI_ARRIVATI, "id": "cs_sparita", "metadata": {"registration_id": "77"}}
    _stripe_says(client, fake_stripe, "checkout.session.completed", ours)
    assert any("cs_sparita" in m and "acct_store1" in m for m in caplog.messages)
    # Il negozio vende anche altro, dallo stesso conto: quelle non ci riguardano.
    caplog.clear()
    _stripe_says(client, fake_stripe, "checkout.session.completed", {**SOLDI_ARRIVATI, "id": "cs_maglietta"})
    assert not [m for m in caplog.messages if "cs_maglietta" in m]


def test_a_test_notification_changes_nothing_on_the_live_site(client, fake_stripe, monkeypatch):
    """Stripe manda le prove dei conti collegati anche all'indirizzo vero."""
    owner, slug = _store(client, "prova-owner@example.com", "Negozio di prova")
    _connect(client, owner, slug)
    monkeypatch.setattr(get_settings(), "stripe_secret_key", "finta_live_")
    off = {"id": "acct_store1", "charges_enabled": False}

    _stripe_says(client, fake_stripe, "account.updated", off, livemode=False)
    assert client.get(f"/api/organizations/{slug}/payments", headers=owner).json()["stripe_status"] == "active"
    _stripe_says(client, fake_stripe, "account.updated", off, livemode=True)
    assert client.get(f"/api/organizations/{slug}/payments", headers=owner).json()["stripe_status"] == "pending"


def test_a_store_that_leaves_from_stripe_is_disconnected_here_too(client, fake_stripe):
    owner, slug, tid, *_ = _paying_by_card(client, "uscito")
    assert client.get(f"/api/tournaments/{tid}").json()["pay_stripe"] is True

    _stripe_says(client, fake_stripe, "account.application.deauthorized", {"id": "ca_piattaforma"})

    assert client.get(f"/api/organizations/{slug}/payments", headers=owner).json()["stripe_status"] == "none"
    assert client.get(f"/api/tournaments/{tid}").json()["pay_stripe"] is False


def test_a_payment_already_open_stays_on_its_account_after_disconnecting(client, fake_stripe, db_session):
    """Il conto si legge dal pagamento: il negozio intanto può averlo scollegato."""
    owner, slug, tid, player, payment = _paying_by_card(client, "scollegato")
    assert client.delete(f"/api/organizations/{slug}/stripe", headers=owner).status_code == 204

    client.post(f"/api/tournaments/{tid}/my-registration/cancel", headers=player)
    assert fake_stripe["expired"] == ("cs_1", "acct_store1")

    *_, payment = _paying_by_card(client, "scollegato2")
    _stripe_says(client, fake_stripe, "checkout.session.completed", PAGATA)
    assert _pagamento(db_session, payment["id"]).status == "paid"


def test_a_store_without_stripe_is_paid_at_the_desk(client, fake_stripe):
    """Non incassa nessuno al posto suo: la carta non si offre finché non collega il conto."""
    owner, slug = _store(client, "pay-owner3@example.com", "Dadi e Mana")
    assert client.get("/api/organizations/mine", headers=owner).json()["takes_cards"] is False
    tid = _tournament(client, owner, pay_at_event=False, pay_paypal=False)
    saved = client.get(f"/api/tournaments/{tid}").json()
    assert (saved["pay_at_event"], saved["pay_stripe"]) == (True, False)

    _connect(client, owner, slug)
    assert client.get("/api/organizations/mine", headers=owner).json()["takes_cards"] is True
    assert client.patch(f"/api/tournaments/{tid}", headers=owner, json={"pay_stripe": True}).json()["pay_stripe"] is True


def test_a_tournament_whose_store_disconnects_stops_offering_the_card(client, fake_stripe):
    owner, slug = _store(client, "stacca-owner@example.com", "Stacca e Gioca")
    _connect(client, owner, slug)
    tid = _tournament(client, owner, pay_paypal=False)
    player = _register_user(client, "stacca-player@example.com")
    client.delete(f"/api/organizations/{slug}/stripe", headers=owner)

    join = client.post(f"/api/tournaments/{tid}/registrations", headers=player, json={"payment_method": "stripe"})
    assert join.status_code == 422
    client.post(f"/api/tournaments/{tid}/registrations", headers=player, json={})
    refused = client.post(f"/api/tournaments/{tid}/checkout", headers=player, json={"provider": "stripe"})
    assert refused.status_code == 409 and "session" not in fake_stripe
    warnings = {w["code"] for w in client.get(f"/api/tournaments/{tid}/warnings", headers=owner).json()}
    assert "store_stripe_not_connected" in warnings
    # Il modulo manda la casella spenta perché la vede spenta: ricollegando, la carta torna.
    client.patch(f"/api/tournaments/{tid}", headers=owner, json={"pay_at_event": True, "pay_stripe": False})
    _connect(client, owner, slug)
    assert client.get(f"/api/tournaments/{tid}").json()["pay_stripe"] is True


def test_paypal_is_not_offered_until_it_is_switched_on(client, monkeypatch):
    """Dal PayPal del negozio la percentuale non si può trattenere: parte spento."""
    monkeypatch.setattr(get_settings(), "paypal_payments_enabled", False)
    owner, slug = _store(client, "nopaypal@example.com", "Senza PayPal")
    tid = _tournament(client, owner)
    assert client.get(f"/api/tournaments/{tid}").json()["pay_paypal"] is False
    assert client.get("/api/payments/options").json()["paypal"] is False
    assert client.get(f"/api/organizations/{slug}/payments", headers=owner).json()["paypal_available"] is False

    player = _register_user(client, "nopaypal-player@example.com")
    client.post(f"/api/tournaments/{tid}/registrations", headers=player, json={})
    refused = client.post(f"/api/tournaments/{tid}/checkout", headers=player, json={"provider": "paypal"})
    assert refused.status_code == 409


def test_paypal_orders_pay_the_store_account(client, db_session):
    from backend.app.services.payments import paypal_order

    owner, slug = _store(client, "pay-owner4@example.com", "Mana Store")
    saved = client.put(f"/api/organizations/{slug}/paypal", headers=owner, json={"paypal_email": "cassa@negozio.it"})
    assert saved.status_code == 200 and saved.json()["paypal_email"] == "cassa@negozio.it"
    tid = _tournament(client, owner)
    player = _register_user(client, "pay-player4@example.com")
    client.post(f"/api/tournaments/{tid}/registrations", headers=player, json={})

    registration = db_session.query(Registration).filter_by(tournament_id=tid).one()
    store = db_session.query(Organization).filter_by(slug=slug).one()
    unit = paypal_order(registration, store).body["purchase_units"][0]
    assert unit["payee"] == {"email_address": "cassa@negozio.it"}
    assert unit["amount"] == {"currency_code": "EUR", "value": "20.00"}
    assert "payee" not in paypal_order(registration, None).body["purchase_units"][0]


@pytest.fixture
def paypal(monkeypatch):
    """Un finto PayPal: dice se la firma è buona e registra gli incassi."""
    from backend.app.routers import payments as router_pagamenti
    from backend.app.services import payments as servizio
    from backend.app.services.payments import CheckoutSession

    settings = get_settings()
    monkeypatch.setattr(settings, "paypal_client_id", "id-di-prova")
    monkeypatch.setattr(settings, "paypal_client_secret", "segreto-di-prova")
    monkeypatch.setattr(settings, "paypal_webhook_id", "WH-PROVA")
    stato = {"firma_valida": True, "incassi": [], "ricevute": 0}

    def checkout(order):
        return CheckoutSession(provider_checkout_id="ORDINE-1", checkout_url="https://paypal.test/approva")

    def verifica(headers, event):
        return stato["firma_valida"]

    def incassa(order_id):
        stato["incassi"].append(order_id)
        if stato.get("errore"):
            raise stato["errore"]
        return stato.get("incasso", "INCASSO-1")

    monkeypatch.setattr(servizio, "create_paypal_checkout", checkout)
    monkeypatch.setattr(router_pagamenti, "paypal_webhook_is_authentic", verifica)
    monkeypatch.setattr(router_pagamenti, "capture_paypal_order", incassa)
    monkeypatch.setattr(router_pagamenti, "notify_payment_confirmed",
                        lambda *a, **k: stato.__setitem__("ricevute", stato["ricevute"] + 1))
    return stato


def _iscritto_con_ordine_paypal(client, email="pp-player@example.com"):
    """Un giocatore iscritto con un ordine PayPal in attesa."""
    owner, _ = _store(client, f"owner-{email}", "Tana del Drago")
    tid = _tournament(client, owner)
    player = _register_user(client, email)
    client.post(f"/api/tournaments/{tid}/registrations", headers=player, json={})
    pagamento = client.post(f"/api/tournaments/{tid}/checkout", headers=player,
                            json={"provider": "paypal"})
    assert pagamento.status_code in (200, 201), pagamento.text
    return owner, tid, pagamento.json()["id"]


APPROVATO = {"event_type": "CHECKOUT.ORDER.APPROVED", "resource": {"id": "ORDINE-1"}}
INCASSATO = {
    "event_type": "PAYMENT.CAPTURE.COMPLETED",
    "resource": {"id": "INCASSO-1",
                 "supplementary_data": {"related_ids": {"order_id": "ORDINE-1"}}},
}


def _pagamento(db_session, pid):
    """La riga vera, riletta dal database: è lo stato persistito che conta."""
    db_session.expire_all()
    return db_session.get(Payment, pid)


def test_a_forged_paypal_notification_pays_for_nobody(client, paypal, db_session):
    """L'endpoint è pubblico: senza verifica, chiunque dichiarava pagata
    l'iscrizione di chiunque. È la voce 4 del TODO."""
    owner, tid, pid = _iscritto_con_ordine_paypal(client, "pp-falso@example.com")
    paypal["firma_valida"] = False

    risposta = client.post("/api/payments/paypal/webhook", json=INCASSATO)

    assert risposta.status_code == 400
    assert _pagamento(db_session, pid).status != "paid"
    assert paypal["ricevute"] == 0


def test_without_a_webhook_id_paypal_notifications_are_refused(client, paypal, monkeypatch):
    """Senza l'identificativo non c'è niente contro cui verificare la firma:
    meglio rifiutare che fidarsi."""
    monkeypatch.setattr(get_settings(), "paypal_webhook_id", None)
    assert client.post("/api/payments/paypal/webhook", json=INCASSATO).status_code == 503


def test_an_approved_order_is_captured_and_not_yet_paid(client, paypal, db_session):
    """Approvato vuol dire che il compratore ha detto sì, non che i soldi sono
    arrivati: l'ordine ha `intent: CAPTURE` e va incassato. Prima nessuno lo
    faceva, e il negozio non vedeva un euro."""
    owner, tid, pid = _iscritto_con_ordine_paypal(client, "pp-approva@example.com")

    assert client.post("/api/payments/paypal/webhook", json=APPROVATO).status_code == 200

    assert paypal["incassi"] == ["ORDINE-1"]
    assert _pagamento(db_session, pid).status != "paid"
    assert paypal["ricevute"] == 0


def test_the_capture_is_what_marks_it_paid_and_can_be_refunded(client, paypal, db_session):
    owner, tid, pid = _iscritto_con_ordine_paypal(client, "pp-incassa@example.com")

    assert client.post("/api/payments/paypal/webhook", json=INCASSATO).status_code == 200

    riga = _pagamento(db_session, pid)
    assert riga.status == "paid"
    assert paypal["ricevute"] == 1
    # L'identificativo dell'incasso, non quello dell'ordine: l'ordine non si rimborsa.
    assert riga.provider_payment_id == "INCASSO-1"


def test_the_same_notification_twice_sends_one_receipt(client, paypal, db_session):
    """PayPal può ripetere una notifica: due ricevute per un pagamento solo
    sarebbero un errore visibile al giocatore."""
    owner, tid, pid = _iscritto_con_ordine_paypal(client, "pp-doppio@example.com")

    client.post("/api/payments/paypal/webhook", json=INCASSATO)
    client.post("/api/payments/paypal/webhook", json=INCASSATO)

    assert _pagamento(db_session, pid).status == "paid"
    assert paypal["ricevute"] == 1


def _giocatore_con_ordine_paypal(client, email):
    """Come sopra, ma restituisce anche le credenziali del giocatore."""
    owner, _ = _store(client, f"owner-{email}", "Tana del Drago")
    tid = _tournament(client, owner)
    player = _register_user(client, email)
    client.post(f"/api/tournaments/{tid}/registrations", headers=player, json={})
    pagamento = client.post(f"/api/tournaments/{tid}/checkout", headers=player, json={"provider": "paypal"})
    assert pagamento.status_code in (200, 201), pagamento.text
    return player, pagamento.json()["id"]


def test_coming_back_from_paypal_captures_and_pays(client, paypal, db_session):
    """Il guasto dello staging (23/11/2026): approvato su PayPal e mai incassato,
    perché l'incasso aspettava una notifica. Ora lo fa il ritorno del giocatore."""
    player, pid = _giocatore_con_ordine_paypal(client, "pp-ritorno@example.com")

    risposta = client.post("/api/payments/paypal/capture", headers=player, json={"order_id": "ORDINE-1"})

    assert risposta.status_code == 200 and risposta.json()["status"] == "paid"
    riga = _pagamento(db_session, pid)
    assert riga.status == "paid" and riga.provider_payment_id == "INCASSO-1"
    assert paypal["incassi"] == ["ORDINE-1"] and paypal["ricevute"] == 1


def test_the_return_and_the_notification_send_one_receipt(client, paypal, db_session):
    """Ritorno e notifica arrivano tutti e due: un pagamento, una ricevuta."""
    player, pid = _giocatore_con_ordine_paypal(client, "pp-entrambi@example.com")

    client.post("/api/payments/paypal/capture", headers=player, json={"order_id": "ORDINE-1"})
    client.post("/api/payments/paypal/webhook", json=INCASSATO)
    client.post("/api/payments/paypal/capture", headers=player, json={"order_id": "ORDINE-1"})

    assert _pagamento(db_session, pid).status == "paid"
    assert paypal["ricevute"] == 1
    assert paypal["incassi"] == ["ORDINE-1"]   # già pagato: non si richiama PayPal


def test_someone_else_cannot_capture_your_order(client, paypal, db_session):
    """L'ordine è nell'indirizzo, quindi si può copiare: conta di chi è l'iscrizione."""
    _, pid = _giocatore_con_ordine_paypal(client, "pp-mio@example.com")
    estraneo = _register_user(client, "pp-estraneo@example.com")

    risposta = client.post("/api/payments/paypal/capture", headers=estraneo, json={"order_id": "ORDINE-1"})

    assert risposta.status_code == 404
    assert paypal["incassi"] == [] and _pagamento(db_session, pid).status != "paid"


def test_a_pending_capture_is_not_paid_yet(client, paypal, db_session):
    """PayPal può tenere l'incasso in sospeso: finché non è concluso non è denaro."""
    player, pid = _giocatore_con_ordine_paypal(client, "pp-sospeso@example.com")
    paypal["incasso"] = ""

    risposta = client.post("/api/payments/paypal/capture", headers=player, json={"order_id": "ORDINE-1"})

    assert risposta.status_code == 200 and risposta.json()["status"] != "paid"
    assert paypal["ricevute"] == 0


def test_an_order_paypal_refuses_to_capture_says_so(client, paypal, db_session):
    """Chi chiude PayPal senza pagare torna con un ordine non approvato: un
    messaggio, non un 500."""
    import httpx

    player, pid = _giocatore_con_ordine_paypal(client, "pp-rifiutato@example.com")
    richiesta = httpx.Request("POST", "https://api-m.sandbox.paypal.com/v2/checkout/orders/ORDINE-1/capture")
    paypal["errore"] = httpx.HTTPStatusError(
        "422", request=richiesta, response=httpx.Response(422, request=richiesta))

    risposta = client.post("/api/payments/paypal/capture", headers=player, json={"order_id": "ORDINE-1"})

    assert risposta.status_code == 409
    assert _pagamento(db_session, pid).status != "paid"


def test_capture_rereads_an_order_already_captured(monkeypatch):
    """Il secondo che incassa (ritorno o notifica) trova ORDER_ALREADY_CAPTURED:
    rilegge l'ordine e ne prende l'incasso, invece di fallire."""
    import httpx

    from backend.app.services import payments as servizio

    settings = get_settings()
    monkeypatch.setattr(settings, "paypal_client_id", "id-di-prova")
    monkeypatch.setattr(settings, "paypal_client_secret", "segreto-di-prova")
    ordine = {"purchase_units": [{"payments": {"captures": [{"id": "INCASSO-9", "status": "COMPLETED"}]}}]}

    def paypal_finto(request):
        if request.url.path == "/v1/oauth2/token":
            return httpx.Response(200, json={"access_token": "t"})
        if request.method == "POST":
            return httpx.Response(422, json={"details": [{"issue": "ORDER_ALREADY_CAPTURED"}]})
        return httpx.Response(200, json=ordine)

    vero = httpx.Client
    monkeypatch.setattr(servizio.httpx, "Client",
                        lambda **kw: vero(transport=httpx.MockTransport(paypal_finto), **kw))

    assert servizio.capture_paypal_order("ORDINE-9") == "INCASSO-9"


def test_a_refused_paypal_order_says_why(client, monkeypatch):
    """Sullo staging il checkout PayPal dava un 500 muto. Ora dice il motivo di PayPal."""
    import httpx

    from backend.app.services import payments as servizio

    settings = get_settings()
    monkeypatch.setattr(settings, "paypal_client_id", "id-di-prova")
    monkeypatch.setattr(settings, "paypal_client_secret", "segreto-di-prova")
    monkeypatch.setattr(settings, "payment_sandbox_mock", False)

    def paypal_finto(request):
        if request.url.path == "/v1/oauth2/token":
            return httpx.Response(200, json={"access_token": "t"})
        return httpx.Response(422, json={"name": "UNPROCESSABLE_ENTITY",
                                         "details": [{"issue": "PAYEE_ACCOUNT_INVALID"}]})

    vero = httpx.Client
    monkeypatch.setattr(servizio.httpx, "Client",
                        lambda **kw: vero(transport=httpx.MockTransport(paypal_finto), **kw))
    owner, _ = _store(client, "owner-pp-rifiuto@example.com", "Tana del Drago")
    tid = _tournament(client, owner)
    player = _register_user(client, "pp-rifiuto@example.com")
    client.post(f"/api/tournaments/{tid}/registrations", headers=player, json={})

    risposta = client.post(f"/api/tournaments/{tid}/checkout", headers=player, json={"provider": "paypal"})

    assert risposta.status_code == 502
    assert "PAYEE_ACCOUNT_INVALID" in risposta.json()["detail"]


def test_paypal_credentials_refused_say_so(monkeypatch):
    """Credenziali sbagliate: lo dice, invece di un 500."""
    import httpx
    from fastapi import HTTPException

    from backend.app.services import payments as servizio

    settings = get_settings()
    monkeypatch.setattr(settings, "paypal_client_id", "id-di-prova")
    monkeypatch.setattr(settings, "paypal_client_secret", "segreto-di-prova")

    rifiuta = httpx.MockTransport(lambda r: httpx.Response(401, json={"error": "invalid_client"}))
    with httpx.Client(transport=rifiuta) as client, pytest.raises(HTTPException) as errore:
        servizio.paypal_access_token(client)
    assert errore.value.status_code == 502 and "invalid_client" in errore.value.detail
