"""
test_desk_and_inputs.py — Al banco (pagamenti, ritiri, chi torna dopo un
rimborso), i dati impossibili nei moduli e gli schermi in sala.
"""
from datetime import timedelta

import pytest

from backend.app.core.clock import local_today
from backend.app.models import AuditLog, Organization, Payment, PaymentStatus, Registration
from tests.test_judges_and_copies import _enrol, _login, _staff, _tournament


@pytest.fixture
def org(client):
    return _login(client, "banco@example.com", "organizer")


def _running(client, org, count=2, **extra):
    """Un torneo partito, col primo turno: (torneo, giocatori, iscrizioni, incontri)."""
    tid = _tournament(client, org, pairings_public=True, **extra)
    players = [_login(client, f"giocatore{i}@example.com") for i in range(count)]
    regs = [_enrol(client, tid, p).json()["id"] for p in players]
    assert client.post(f"/api/tournaments/{tid}/start", headers=org).status_code == 200
    rounds = client.get(f"/api/tournaments/{tid}/rounds", headers=org).json()
    return tid, players, regs, rounds[0]["pairings"]


def _bell(client, headers):
    return [n["kind"] for n in client.get("/api/notifications", headers=headers).json()["items"]]


# ── Pagamenti al banco ────────────────────────────────────────


@pytest.mark.parametrize("role", ["judge", "head_judge", "scorekeeper"])
def test_only_who_runs_the_event_marks_a_payment(client, org, role):
    tid = _tournament(client, org, entry_fee_cents=1000)
    player, staff = _login(client, "paga@example.com"), _login(client, "staff@example.com")
    reg = _enrol(client, tid, player).json()["id"]
    assert _staff(client, org, f"tournaments/{tid}", "staff@example.com", role).status_code in (200, 201)

    url = f"/api/tournaments/{tid}/registrations/{reg}/mark-paid"
    assert client.post(url, headers=staff).status_code in (403, 404)
    assert client.get(f"/api/tournaments/{tid}/my-registration", headers=player).json()["payment_status"] != "paid"
    assert client.post(url, headers=org).json()["payment_status"] == "paid"


def _refunded_online(client, org, db_session):
    tid = _tournament(client, org, entry_fee_cents=1000)
    player = _login(client, "torna@example.com")
    reg = _enrol(client, tid, player).json()["id"]
    client.post(f"/api/tournaments/{tid}/registrations/{reg}/mark-paid", headers=org)
    payment = db_session.get(Registration, reg).payment
    payment.provider, payment.provider_payment_id, payment.payee = "stripe", "pi_vecchio", "stripe:acct_1"
    payment.status = PaymentStatus.REFUNDED
    db_session.get(Registration, reg).dropped = True
    db_session.commit()
    return tid, player, reg


def test_who_comes_back_after_a_refund_pays_anew(client, org, db_session):
    tid, player, reg = _refunded_online(client, org, db_session)
    assert "chiedi all'organizzatore" in _enrol(client, tid, player).json()["detail"]
    desk = client.post(f"/api/tournaments/{tid}/walk-in", headers=org,
                       json={"display_name": "Torna", "email": "torna@example.com"})
    assert desk.status_code == 409 and "Reintegra" in desk.json()["detail"]

    client.patch(f"/api/tournaments/{tid}/registrations/{reg}/drop?dropped=false", headers=org)
    paid = client.post(f"/api/tournaments/{tid}/registrations/{reg}/mark-paid", headers=org)
    assert paid.json()["payment_status"] == "paid"
    payment = db_session.query(Payment).filter_by(registration_id=reg).one()
    # Il prossimo rimborso non deve ripartire verso l'incasso già restituito.
    assert (payment.provider, payment.provider_payment_id, payment.payee) == ("cash", "", "")
    assert "pi_vecchio" in db_session.query(AuditLog).filter_by(action="paid_after_refund").one().detail


def test_a_pending_refund_is_decided_before_collecting_again(client, org, db_session):
    tid, _, reg = _refunded_online(client, org, db_session)
    db_session.get(Registration, reg).payment.status = PaymentStatus.REFUND_REQUESTED
    db_session.commit()
    assert client.post(f"/api/tournaments/{tid}/registrations/{reg}/mark-paid", headers=org).status_code == 409


# ── Ritirato o tolto ──────────────────────────────────────────


def test_who_is_dropped_while_playing_is_told_so(client, org, monkeypatch):
    sent = []
    monkeypatch.setattr("backend.app.services.notifications.send_email",
                        lambda to, subject, body, *a, **k: sent.append((to, subject, body)))
    tid, players, regs, _ = _running(client, org, email_notifications_enabled=True)
    sent.clear()
    client.patch(f"/api/tournaments/{tid}/registrations/{regs[0]}/drop?dropped=true", headers=org)
    assert "withdrawn" in _bell(client, players[0]) and "removed" not in _bell(client, players[0])
    assert len(sent) == 1 and sent[0][1].startswith("Ritiro dal torneo")
    assert "restano in classifica" in sent[0][2] and "iscritto" not in sent[0][2]


def test_who_is_removed_before_the_start_is_no_longer_registered(client, org):
    tid = _tournament(client, org)
    player = _login(client, "prima@example.com")
    reg = _enrol(client, tid, player).json()["id"]
    client.patch(f"/api/tournaments/{tid}/registrations/{reg}/drop?dropped=true", headers=org)
    assert "removed" in _bell(client, player)


# ── Dati impossibili ──────────────────────────────────────────


@pytest.mark.parametrize(("field", "value"), [
    ("format", "   "), ("capacity", 1_000_000_000), ("starts_on", "1900-01-01"), ("starts_on", "9999-12-31"),
    ("entry_fee_cents", 10**12), ("swiss_rounds", 500),
])
def test_a_tournament_with_impossible_data_is_refused(client, org, field, value):
    tid = _tournament(client, org)
    body = {"name": "Modern", "format": "Modern", "starts_on": str(local_today()), "capacity": 8, "entry_fee_cents": 0}
    assert client.post("/api/tournaments", headers=org, json={**body, field: value}).status_code == 422
    assert client.patch(f"/api/tournaments/{tid}", headers=org, json={field: value}).status_code == 422


def test_an_old_event_can_still_be_recorded(client, org):
    _tournament(client, org, starts_on="2019-05-04")


def test_a_circuit_needs_a_name_and_a_sane_period(client, org):
    def create(**body):
        return client.post("/api/seasons", headers=org, json=body)

    assert create(name="     ").status_code == 422
    today = local_today()
    backwards = create(name="Lega", starts_on=str(today), ends_on=str(today - timedelta(days=1)))
    assert backwards.status_code == 422 and "prima" in backwards.json()["detail"]

    season = create(name="Lega", starts_on=str(today), ends_on=str(today + timedelta(days=30))).json()
    url = f"/api/seasons/{season['id']}"
    # Vale sul risultato: spostare solo l'inizio può scavalcare la fine salvata.
    assert client.patch(url, headers=org, json={"starts_on": str(today + timedelta(days=40))}).status_code == 422
    assert client.patch(url, headers=org, json={"ends_on": None}).status_code == 200
    assert client.patch(url, headers=org, json={"starts_on": str(today + timedelta(days=40))}).status_code == 200


def test_a_ticket_of_spaces_is_not_a_ticket(client, org):
    assert client.post("/api/tickets", headers=org, json={"subject": "     ", "body": "Aiuto"}).status_code == 422
    assert client.post("/api/tickets", headers=org, json={"subject": "Aiuto", "body": "     "}).status_code == 422


# ── Il sito del negozio ───────────────────────────────────────


@pytest.fixture
def store(client, org):
    _tournament(client, org)   # il primo torneo apre il negozio
    return client.get("/api/organizations/mine", headers=org).json()["slug"]


@pytest.mark.parametrize(("typed", "saved"), [
    ("www.esempio.it", "https://www.esempio.it"), ("esempio.it/negozio", "https://esempio.it/negozio"),
    (" http://esempio.it ", "http://esempio.it"), ("", ""),
])
def test_the_store_website_is_completed(client, org, store, typed, saved):
    answer = client.patch(f"/api/organizations/{store}", headers=org, json={"website": typed})
    assert answer.status_code == 200, answer.text
    assert answer.json()["website"] == saved


@pytest.mark.parametrize("typed", [
    "javascript:alert(1)", "javascript://esempio.it/%0aalert(1)", "ftp://esempio.it", "info@esempio.it", "un negozio",
    "http://[", "negozio",
])
def test_the_store_website_must_be_a_website(client, org, store, typed):
    assert client.patch(f"/api/organizations/{store}", headers=org, json={"website": typed}).status_code == 422


def test_a_logo_must_be_https_and_old_addresses_are_repaired(client, org, store, db_session):
    assert client.patch(f"/api/organizations/{store}", headers=org,
                        json={"logo_url": "http://esempio.it/logo.png"}).status_code == 422
    saved = db_session.query(Organization).filter_by(slug=store).one()
    saved.website, saved.logo_url = "www.esempio.it", "javascript:alert(1)"
    db_session.commit()
    shown = client.get(f"/api/organizations/{store}/profile").json()["organization"]
    assert (shown["website"], shown["logo_url"]) == ("https://www.esempio.it", "")


# ── Gli schermi in sala ───────────────────────────────────────


def test_the_hall_screen_is_computed_once_and_follows_the_results(client, org, monkeypatch):
    tid, _, _, pairings = _running(client, org)
    calls = []
    from backend.app.routers import tournament_rounds

    real = tournament_rounds.calculate_standings
    monkeypatch.setattr(tournament_rounds, "calculate_standings", lambda *a, **k: calls.append(1) or real(*a, **k))
    url = f"/api/tournaments/{tid}/public-display"
    first = client.get(url).json()
    assert first["matches_left"] == 1 and first["pairings"]
    assert client.get(url).json() == first and len(calls) == 1

    client.patch(f"/api/tournaments/{tid}/pairings/{pairings[0]['id']}/result", headers=org,
                 json={"match_wins_a": 2, "match_wins_b": 0})
    assert client.get(url).json()["matches_left"] == 0   # subito, non dopo dieci secondi
    assert client.patch(f"/api/tournaments/{tid}/controls", headers=org, json={"pairings_public": False}).status_code == 200
    assert client.get(url).json()["pairings"] == []      # e i nomi spariscono appena si tolgono
