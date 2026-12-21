"""
test_tournament_day.py — Il giorno del torneo e le iscrizioni che ci arrivano.

Chi gioca e chi resta fuori, come si contano i posti, la lista d'attesa, chi
viene avvisato quando qualcosa cambia. Le persone e i tornei sono inventati.
"""
import hashlib
import hmac
import json
import time
from datetime import UTC, datetime, timedelta

import pytest

from backend.app.core.clock import local_today
from backend.app.core.config import get_settings
from backend.app.models import (
    Pairing,
    Payment,
    PaymentStatus,
    Registration,
    Round,
    Tournament,
    TournamentStatus,
    User,
)
from backend.app.services.never_started import close_never_started
from backend.app.services.registrations import registered_count
from backend.app.services.reminders import reminder_body

DECK = "\n".join(f"4 Carta di prova {i}" for i in range(15))


def _user(client, name, role="player"):
    email = f"{name}@example.com"
    client.post("/api/auth/register", json={
        "email": email, "display_name": name, "password": "supersecret123", "role": role})
    token = client.post("/api/auth/login", json={"email": email, "password": "supersecret123"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _tournament(client, org, **fields):
    created = client.post("/api/tournaments", headers=org, json={
        "name": "Serata di prova", "format": "Modern", "event_type": "locals",
        "starts_on": str(local_today() + timedelta(days=5)), "start_time": "20:30", "capacity": 8,
        "entry_fee_cents": 0, "decklist_required": False, "venue": "Sala Uno", **fields})
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _join(client, tid, headers):
    response = client.post(f"/api/tournaments/{tid}/registrations", headers=headers, json={})
    assert response.status_code == 201, response.text
    return response.json()


def _kinds(client, headers):
    return [n["kind"] for n in client.get("/api/notifications", headers=headers).json()["items"]]


@pytest.fixture
def org(client):
    return _user(client, "giornata-org", role="organizer")


@pytest.fixture
def players(client):
    return [_user(client, f"giornata-p{i}") for i in range(6)]


# ── Chi gioca ─────────────────────────────────────────────────

def test_a_free_tournament_starts_without_marking_anyone_paid(client, org, players):
    tid = _tournament(client, org)
    for p in players[:2]:
        _join(client, tid, p)
    assert client.post(f"/api/tournaments/{tid}/start", headers=org).status_code == 200


def test_before_starting_it_says_who_stays_out_and_why(client, org, players):
    tid = _tournament(client, org, entry_fee_cents=1000)
    regs = [_join(client, tid, p) for p in players[:4]]
    for reg in regs[:2]:
        client.post(f"/api/tournaments/{tid}/registrations/{reg['id']}/mark-paid", headers=org)
    check = client.get(f"/api/tournaments/{tid}/start-check", headers=org).json()
    assert check["playing"] == 2
    assert check["left_out"] == [{"reason": "non ha pagato", "names": ["giornata-p2", "giornata-p3"]}]
    assert client.get(f"/api/tournaments/{tid}/start-check", headers=players[0]).status_code == 403


def test_players_check_themselves_in_only_when_the_organizer_lets_them(client, org, players):
    """L'opzione si accende dalle impostazioni: prima la modifica la ignorava in silenzio."""
    tid = _tournament(client, org, check_in_required=True)
    _join(client, tid, players[0])
    assert client.patch(f"/api/tournaments/{tid}/self-check-in", headers=players[0]).status_code == 409
    saved = client.patch(f"/api/tournaments/{tid}", headers=org, json={"self_check_in_enabled": True})
    assert saved.json()["self_check_in_enabled"] is True
    done = client.patch(f"/api/tournaments/{tid}/self-check-in", headers=players[0])
    assert done.json()["checked_in"] is True


def test_a_broken_list_after_the_start_does_not_drop_the_player(client, org, players, db_session):
    tid = _tournament(client, org, decklist_required=True)
    regs = [_join(client, tid, p) for p in players[:2]]
    for p in players[:2]:
        saved = client.post(f"/api/tournaments/{tid}/decklist", headers=p, json={"raw_text": DECK})
        assert saved.status_code in (200, 201), saved.text
    started = client.post(f"/api/tournaments/{tid}/start", headers=org)
    assert started.status_code == 200, started.text
    reg = db_session.get(Registration, regs[0]["id"])
    reg.decklist.status = "invalid"
    db_session.commit()
    pairing = started.json()["pairings"][0]
    client.patch(f"/api/tournaments/{tid}/pairings/{pairing['id']}/result", headers=org,
                 json={"match_wins_a": 2, "match_wins_b": 0, "draws": 0})
    second = client.post(f"/api/tournaments/{tid}/rounds?force=true", headers=org)
    assert second.status_code in (200, 201), second.text
    assert len(second.json()["pairings"]) == 1


def test_a_closed_tournament_can_be_reopened_by_who_runs_it(client, org, players):
    tid = _tournament(client, org)
    for p in players[:2]:
        _join(client, tid, p)
    assert client.post(f"/api/tournaments/{tid}/reopen", headers=org).status_code == 409
    client.post(f"/api/tournaments/{tid}/start", headers=org)
    client.post(f"/api/tournaments/{tid}/close", headers=org)
    assert client.post(f"/api/tournaments/{tid}/reopen", headers=players[0]).status_code == 403
    reopened = client.post(f"/api/tournaments/{tid}/reopen", headers=org)
    assert reopened.json()["status"] == "running"


def test_reopening_without_rounds(client, org, db_session):
    """Prima della data torna in programma; dopo torna in corso, o il giro dei
    tornei mai avviati lo richiuderebbe entro dieci minuti."""
    tid = _tournament(client, org)
    client.post(f"/api/tournaments/{tid}/close", headers=org)
    assert client.post(f"/api/tournaments/{tid}/reopen", headers=org).json()["status"] == "published"
    client.post(f"/api/tournaments/{tid}/close", headers=org)
    db_session.get(Tournament, tid).starts_on = local_today() - timedelta(days=1)
    db_session.commit()
    assert client.post(f"/api/tournaments/{tid}/reopen", headers=org).json()["status"] == "running"
    # "Solo iscrizioni" non ha turni da giocare: riaperto non servirebbe a niente.
    casual = _tournament(client, org, structure="registration_only")
    client.post(f"/api/tournaments/{casual}/close", headers=org)
    db_session.get(Tournament, casual).starts_on = local_today() - timedelta(days=1)
    db_session.commit()
    assert client.post(f"/api/tournaments/{casual}/reopen", headers=org).status_code == 409


def test_the_standings_leave_out_who_never_played(client, org, players):
    tid = _tournament(client, org, capacity=3)
    regs = [_join(client, tid, p) for p in players[:4]]   # il quarto aspetta in lista
    client.patch(f"/api/tournaments/{tid}/registrations/{regs[2]['id']}/drop?dropped=true", headers=org)
    started = client.post(f"/api/tournaments/{tid}/start", headers=org).json()
    pairing = started["pairings"][0]
    if pairing["player_b_registration_id"]:
        client.patch(f"/api/tournaments/{tid}/pairings/{pairing['id']}/result", headers=org,
                     json={"match_wins_a": 2, "match_wins_b": 1, "draws": 0})
    client.post(f"/api/tournaments/{tid}/close", headers=org)
    names = {row["name"] for row in client.get(f"/api/tournaments/{tid}/official-report", headers=org).json()["rows"]}
    assert "giornata-p2" not in names and len(names) == 3


# ── Posti e lista d'attesa ────────────────────────────────────

def test_waitlisted_and_dropped_players_do_not_count_as_registered(client, org, players, db_session):
    tid = _tournament(client, org, capacity=2)
    regs = [_join(client, tid, p) for p in players[:3]]
    assert regs[2]["waitlisted"]
    assert client.get(f"/api/tournaments/{tid}").json()["registered_players"] == 2
    listed = {t["id"]: t for t in client.get("/api/tournaments").json()}
    assert listed[tid]["registered_players"] == 2
    db_session.get(Registration, regs[0]["id"]).dropped = True
    db_session.commit()
    assert registered_count(tid, db_session) == 1


def test_more_seats_let_in_everyone_who_fits(client, org, players):
    tid = _tournament(client, org, capacity=2)
    regs = [_join(client, tid, p) for p in players]
    client.patch(f"/api/tournaments/{tid}", headers=org, json={"capacity": 5})
    rows = {r["id"]: r for r in client.get(f"/api/tournaments/{tid}/registrations", headers=org).json()}
    assert [rows[r["id"]]["waitlisted"] for r in regs] == [False] * 5 + [True]
    assert "waitlist_in" in _kinds(client, players[4])


def test_who_was_removed_is_not_promoted_and_hears_about_it(client, org, players):
    tid = _tournament(client, org, capacity=2)
    regs = [_join(client, tid, p) for p in players[:4]]
    url = f"/api/tournaments/{tid}/registrations/{{}}/drop?dropped=true"
    client.patch(url.format(regs[2]["id"]), headers=org)   # il primo della fila non c'è più
    client.patch(url.format(regs[0]["id"]), headers=org)
    rows = {r["id"]: r for r in client.get(f"/api/tournaments/{tid}/registrations", headers=org).json()}
    assert rows[regs[2]["id"]]["waitlisted"] and not rows[regs[3]["id"]]["waitlisted"]
    assert "removed" in _kinds(client, players[0])
    assert "waitlist_in" not in _kinds(client, players[2])


def test_a_drop_during_the_tournament_calls_nobody_from_home(client, org, players):
    tid = _tournament(client, org, capacity=2)
    regs = [_join(client, tid, p) for p in players[:3]]
    client.post(f"/api/tournaments/{tid}/start", headers=org)
    client.patch(f"/api/tournaments/{tid}/registrations/{regs[0]['id']}/drop?dropped=true", headers=org)
    assert "waitlist_in" not in _kinds(client, players[2])


# ── Avvisi ────────────────────────────────────────────────────

def test_a_new_date_reaches_who_is_registered(client, org, players):
    tid = _tournament(client, org)
    _join(client, tid, players[0])
    client.patch(f"/api/tournaments/{tid}", headers=org, json={"description": "Portate i dadi"})
    assert "changed" not in _kinds(client, players[0])
    day = local_today() + timedelta(days=9)
    client.patch(f"/api/tournaments/{tid}", headers=org, json={"starts_on": str(day)})
    note = client.get("/api/notifications", headers=players[0]).json()["items"][0]
    assert note["kind"] == "changed"
    assert note["body"] == f"{day:%d/%m/%Y} · 20:30 · Sala Uno"


def test_deleting_a_tournament_tells_who_was_registered(client, org, players):
    tid = _tournament(client, org)
    _join(client, tid, players[0])
    assert client.delete(f"/api/tournaments/{tid}", headers=org).status_code == 204
    note = client.get("/api/notifications", headers=players[0]).json()["items"][0]
    assert (note["kind"], note["context"], note["url"]) == ("cancelled", "Serata di prova", "")


def test_a_registration_only_event_is_closed_not_cancelled(client, org, players, db_session):
    tid = _tournament(client, org, structure="registration_only")
    _join(client, tid, players[0])
    tournament = db_session.get(Tournament, tid)
    tournament.starts_on = local_today() - timedelta(days=10)
    tournament.created_at = datetime.now(UTC) - timedelta(days=20)
    db_session.commit()
    close_never_started(db_session)
    db_session.refresh(tournament)
    assert tournament.status == TournamentStatus.COMPLETED
    assert "cancelled" not in _kinds(client, players[0])


def test_the_reminder_says_the_real_price_and_where_to_pay(client, org, db_session):
    tid = _tournament(client, org, entry_fee_cents=2500)
    text = reminder_body("Ada", db_session.get(Tournament, tid), 1500)
    assert "15.00 EUR" in text and "al banco" in text and "pagina del torneo." not in text
    assert "da pagare" not in reminder_body("Ada", db_session.get(Tournament, tid), 0)


# ── Soldi e numeri ────────────────────────────────────────────

def test_the_income_report_sums_what_was_paid(client, org, players, db_session):
    tid = _tournament(client, org, entry_fee_cents=2000)
    reg = _join(client, tid, players[0])
    client.post(f"/api/tournaments/{tid}/registrations/{reg['id']}/mark-paid", headers=org)
    payment = db_session.query(Payment).filter_by(registration_id=reg["id"]).one()
    assert payment.status == PaymentStatus.PAID
    payment.amount_cents = 1200
    db_session.commit()
    row = next(r for r in client.get("/api/tournaments/reports/mine", headers=org).json() if r["tournament_id"] == tid)
    assert (row["paid_count"], row["revenue_cents"]) == (1, 1200)


def test_the_fee_cannot_go_under_the_early_bird(client, org):
    tid = _tournament(client, org, entry_fee_cents=2000, early_bird_cents=1500,
                      early_bird_until=str(local_today() + timedelta(days=2)))
    assert client.patch(f"/api/tournaments/{tid}", headers=org, json={"entry_fee_cents": 1000}).status_code == 422
    assert client.patch(f"/api/tournaments/{tid}", headers=org, json={"entry_fee_cents": 1800}).status_code == 200


def test_a_bye_is_not_a_win_for_the_deck(client, org, players, db_session):
    tid = _tournament(client, org)
    reg = _join(client, tid, players[0])
    db_session.get(Registration, reg["id"]).archetype = "Mazzo di prova"
    round_ = Round(tournament_id=tid, number=1)
    db_session.add(round_)
    db_session.flush()
    db_session.add(Pairing(round_id=round_.id, table_number=1, player_a_registration_id=reg["id"],
                           result="A", match_wins_a=2))
    db_session.commit()
    [row] = client.get(f"/api/tournaments/{tid}/meta-stats", headers=org).json()
    assert (row["players"], row["wins"], row["win_rate"]) == (1, 0, 0.0)


# ── Chi può ───────────────────────────────────────────────────

def test_discount_codes_are_for_who_runs_the_tournament_not_for_judges(client, org, players):
    tid = _tournament(client, org, entry_fee_cents=1000)
    added = client.post(f"/api/tournaments/{tid}/staff", headers=org,
                        json={"email": "giornata-p0@example.com", "role": "judge"})
    assert added.status_code == 201, added.text
    code = {"code": "PROVA", "percent_off": 100}
    assert client.post(f"/api/tournaments/{tid}/discount-codes", headers=players[0], json=code).status_code in (403, 404)
    assert client.post(f"/api/tournaments/{tid}/discount-codes", headers=org, json=code).status_code == 201


def test_a_judge_does_not_touch_a_closed_tournament(client, org, players):
    tid = _tournament(client, org)
    client.post(f"/api/tournaments/{tid}/staff", headers=org,
                json={"email": "giornata-p5@example.com", "role": "judge"})
    for p in players[:2]:
        _join(client, tid, p)
    pairing = client.post(f"/api/tournaments/{tid}/start", headers=org).json()["pairings"][0]
    url, score = f"/api/tournaments/{tid}/pairings/{pairing['id']}/result", {"match_wins_a": 2, "match_wins_b": 0, "draws": 0}
    assert client.patch(url, headers=players[5], json=score).status_code == 200
    client.post(f"/api/tournaments/{tid}/close", headers=org)
    assert client.patch(url, headers=players[5], json={**score, "match_wins_b": 1}).status_code == 409


def test_a_draft_is_seen_only_by_who_prepares_it(client, org, players):
    tid = _tournament(client, org, status="draft")
    assert client.get(f"/api/tournaments/{tid}").status_code == 404
    assert client.get(f"/api/tournaments/{tid}", headers=players[0]).status_code == 404
    assert client.get(f"/api/tournaments/{tid}", headers=org).status_code == 200
    assert client.get(f"/api/tournaments/{tid}/ical").status_code == 404
    assert tid not in [t["id"] for t in client.get("/api/tournaments").json()]
    assert tid in [t["id"] for t in client.get("/api/tournaments/mine", headers=org).json()]


def test_a_private_circuit_keeps_its_standings(client, org, players):
    season = client.post("/api/seasons", headers=org, json={"name": "Lega di prova", "is_public": False})
    assert season.status_code == 201, season.text
    url = f"/api/seasons/{season.json()['id']}/leaderboard"
    assert client.get(url).status_code == 404
    assert client.get(url, headers=players[0]).status_code == 404
    assert client.get(url, headers=org).status_code == 200


def test_the_only_owner_of_a_staffed_store_stays_organizer(client, org, db_session):
    from backend.app.models import StoreMember

    _tournament(client, org)
    owner = db_session.query(User).filter_by(email="giornata-org@example.com").one()
    client.delete(f"/api/tournaments/{client.get('/api/tournaments/mine', headers=org).json()[0]['id']}", headers=org)
    store = db_session.query(StoreMember).filter_by(user_id=owner.id).one()
    _user(client, "giornata-collega", role="organizer")
    mate = db_session.query(User).filter_by(email="giornata-collega@example.com").one()
    db_session.add(StoreMember(organization_id=store.organization_id, user_id=mate.id))
    _user(client, "giornata-admin")
    admin = db_session.query(User).filter_by(email="giornata-admin@example.com").one()
    admin.role = "admin"
    db_session.commit()
    token = client.post("/api/auth/login", json={"email": admin.email, "password": "supersecret123"}).json()
    headers = {"Authorization": f"Bearer {token['access_token']}"}
    assert client.delete(f"/api/admin/organizers/{owner.id}", headers=headers).status_code == 409


# ── Calendario e richieste senza senso ────────────────────────

def test_the_calendar_file_has_the_time_and_survives_long_descriptions(client, org):
    tid = _tournament(client, org, starts_on="2027-07-10", start_time="20:30",
                      description="Prima riga\nSeconda riga; con virgole, e " + "è" * 80)
    text = client.get(f"/api/tournaments/{tid}/ical").content.decode()
    assert "DTSTART:20270710T183000Z" in text and "DTSTAMP:" in text
    assert "Prima riga\\nSeconda riga\\; con virgole\\, e " in text.replace("\r\n ", "")
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))


def test_impossible_values_are_the_callers_fault(client, org):
    assert client.get(f"/api/tournaments/{10 ** 30}").status_code == 422
    assert client.post("/api/tournaments", headers=org, content=b"x" * (2 * 1024 * 1024 + 1)).status_code == 413

    def pieces():
        for _ in range(40):
            yield b"x" * 64 * 1024
    assert client.post("/api/auth/login", content=pieces()).status_code == 413


def test_names_and_passwords_must_be_real(client, org):
    def sign_up(**fields):
        return client.post("/api/auth/register", json={
            "email": "nomi@example.com", "display_name": "Ada", "password": "supersecret123", **fields}).status_code
    assert sign_up(display_name="    ") == 422
    assert sign_up(password="        ") == 422
    assert sign_up(password="aaaaaaaa") == 422
    tid = _tournament(client, org, name="Serata\ndi prova")
    assert client.get(f"/api/tournaments/{tid}").json()["name"] == "Serata di prova"


# ── Le notifiche di Stripe, firmate come le manda Stripe ──────

def test_stripe_notifications_pay_once_and_only_with_the_money(client, org, players, db_session, monkeypatch):
    """I test che sostituiscono `construct_event` mandano dizionari: gli oggetti
    veri di Stripe non lo sono, e ogni pagamento riuscito dava un errore."""
    monkeypatch.setattr(get_settings(), "stripe_webhook_secret", "whsec_prova")
    tid = _tournament(client, org, entry_fee_cents=1500)
    reg = _join(client, tid, players[0])
    payment = Payment(registration_id=reg["id"], provider="stripe", provider_checkout_id="cs_prova", amount_cents=1500)
    db_session.add(payment)
    db_session.commit()

    def notify(kind, payment_status):
        body = json.dumps({"id": "evt_prova", "object": "event", "type": kind, "data": {"object": {
            "id": "cs_prova", "object": "checkout.session", "payment_status": payment_status,
            "payment_intent": "pi_prova"}}})
        now = int(time.time())
        signature = hmac.new(b"whsec_prova", f"{now}.{body}".encode(), hashlib.sha256).hexdigest()
        sent = client.post("/api/payments/stripe/webhook", content=body,
                           headers={"stripe-signature": f"t={now},v1={signature}"})
        assert sent.status_code == 200, sent.text
        db_session.refresh(payment)
        return payment.status

    assert notify("checkout.session.completed", "unpaid") == PaymentStatus.PENDING
    assert notify("checkout.session.async_payment_succeeded", "paid") == PaymentStatus.PAID
    assert payment.provider_payment_id == "pi_prova"
    payment.status = PaymentStatus.REFUNDED
    db_session.commit()
    assert notify("checkout.session.completed", "paid") == PaymentStatus.REFUNDED
