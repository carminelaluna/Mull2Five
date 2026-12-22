"""
test_same_rule_everywhere.py — Una regola vale in tutti i punti in cui serve.

Un torneo chiuso non cambia da nessuna strada, chi gioca non sparisce dai tavoli,
un nome resta un testo anche in un foglio di calcolo e se ne va dappertutto con
l'account. Le persone e i tornei sono inventati.
"""
import time
from types import SimpleNamespace

import pytest

from backend.app.core import monitoring
from backend.app.core.csv_text import plain_text
from backend.app.models import AuditLog, PairingResultReport, Payment, PaymentStatus, Tournament
from backend.app.services import email as email_service
from backend.app.services.pairings import draw
from tests.test_tournament_day import DECK, _join, _tournament, _user


@pytest.fixture
def org(client):
    return _user(client, "regola-org", role="organizer")


@pytest.fixture
def players(client):
    return [_user(client, f"regola-p{i}") for i in range(4)]


def _started(client, org, players, **fields):
    tid = _tournament(client, org, **fields)
    regs = [_join(client, tid, p)["id"] for p in players]
    if fields.get("entry_fee_cents"):
        for rid in regs:
            client.post(f"/api/tournaments/{tid}/registrations/{rid}/mark-paid", headers=org)
    started = client.post(f"/api/tournaments/{tid}/start", headers=org)
    assert started.status_code == 200, started.text
    return tid, regs, started.json()


def _seated(round_):
    return {p[side] for p in round_["pairings"]
            for side in ("player_a_registration_id", "player_b_registration_id") if p[side]}


# ── Chi ha un tavolo resta ai tavoli ──────────────────────────

@pytest.mark.parametrize("approve", [None, True])
def test_asking_for_a_refund_does_not_take_a_player_off_the_tables(client, org, players, db_session, approve):
    tid, regs, first = _started(client, org, players, entry_fee_cents=1000)
    assert client.post(f"/api/tournaments/{tid}/refund-request", headers=players[0],
                       json={"reason": "devo andare via"}).status_code == 200
    if approve:
        payment = db_session.query(Payment).filter_by(registration_id=regs[0]).one()
        assert client.post(f"/api/tournaments/{tid}/payments/{payment.id}/refund", headers=org,
                           json={"approve": True}).json()["status"] == PaymentStatus.REFUNDED
    # Rifare il primo turno cancella i tavoli di prima: anche lì ci deve essere.
    again = client.post(f"/api/tournaments/{tid}/rounds/regenerate", headers=org, json={})
    assert again.status_code == 200, again.text
    assert _seated(again.json()) == set(regs)
    for pairing in again.json()["pairings"]:
        client.patch(f"/api/tournaments/{tid}/pairings/{pairing['id']}/result", headers=org,
                     json={"match_wins_a": 2, "match_wins_b": 0})
    second = client.post(f"/api/tournaments/{tid}/rounds", headers=org)
    assert _seated(second.json()) == set(regs)
    # Si toglie chi si ritira.
    client.patch(f"/api/tournaments/{tid}/registrations/{regs[0]}/drop?dropped=true", headers=org)
    redone = client.post(f"/api/tournaments/{tid}/rounds/regenerate", headers=org, json={})
    assert _seated(redone.json()) == set(regs[1:])


# ── A torneo chiuso ───────────────────────────────────────────

def test_a_closed_tournament_does_not_change_from_any_side(client, org, players):
    tid, regs, _ = _started(client, org, players[:2])
    base = f"/api/tournaments/{tid}/registrations"
    deck = {"raw_text": DECK, "archetype": "Prova"}
    assert client.post(f"{base}/{regs[0]}/decklist", headers=org, json=deck).status_code == 200
    client.post(f"/api/tournaments/{tid}/close", headers=org)
    refused = [
        client.patch(f"{base}/{regs[0]}/check-in?checked_in=true", headers=org),
        client.patch(f"{base}/{regs[0]}/drop?dropped=true", headers=org),
        client.post(f"{base}/bulk-check-in", headers=org, json={"registration_ids": regs}),
        client.post(f"{base}/bulk-drop", headers=org, json={"registration_ids": regs}),
        client.put(f"{base}/{regs[0]}/fixed-table", headers=org, json={"table": 3}),
        client.post(f"{base}/{regs[0]}/decklist", headers=org, json=deck),
    ]
    assert [(r.status_code, r.json()["detail"]) for r in refused] == [(409, "Il torneo è chiuso")] * 6
    # Una lista che manca si aggiunge ancora: serve all'archivio.
    assert client.post(f"{base}/{regs[1]}/decklist", headers=org, json=deck).status_code == 200
    # E i premi si danno a torneo finito.
    assert client.put(f"{base}/{regs[0]}/prize", headers=org, json={"given": True, "note": "busta"}).status_code == 200


# ── Gli annunci ───────────────────────────────────────────────

def test_an_announcement_is_not_for_who_left(client, org, players):
    tid = _tournament(client, org)
    regs = [_join(client, tid, p)["id"] for p in players[:2]]
    client.patch(f"/api/tournaments/{tid}/registrations/{regs[0]}/drop?dropped=true", headers=org)
    audience = client.get(f"/api/tournaments/{tid}/announcements/audience", headers=org).json()
    assert (audience["recipients"], audience["total"]) == (1, 1)
    client.post(f"/api/tournaments/{tid}/announcements", headers=org, json={"title": "Sala", "body": "Si cambia sala"})
    heard = [any(n["kind"] == "announcement" for n in client.get("/api/notifications", headers=p).json()["items"])
             for p in players[:2]]
    assert heard == [False, True]


# ── I nomi ────────────────────────────────────────────────────

def test_a_name_stays_text_in_the_spreadsheets(client, org):
    tid = _tournament(client, org)
    client.post(f"/api/tournaments/{tid}/walk-in", headers=org, json={"display_name": "=1+1 Prova"})
    client.post(f"/api/tournaments/{tid}/walk-in", headers=org, json={"display_name": "Altra Prova"})
    client.post(f"/api/tournaments/{tid}/start", headers=org)
    for file in ("export.csv", "official-report.csv"):
        text = client.get(f"/api/tournaments/{tid}/{file}", headers=org).text
        assert "'=1+1 Prova" in text and "Altra Prova" in text
        assert ",=1+1" not in text and ";=1+1" not in text and "\n=1+1" not in text


@pytest.mark.parametrize("value, written", [
    ("@SUM(A1)", "'@SUM(A1)"), ("  +39", "'  +39"), ("\tx", "'\tx"), ("O'Neil-Rossi", "O'Neil-Rossi"), (-3, -3), ("", ""),
])
def test_only_what_looks_like_a_formula_gets_the_apostrophe(value, written):
    assert plain_text(value) == written


def test_deleting_the_account_takes_the_name_out_of_the_log(client, org, db_session):
    """Intero, e solo il suo: "Ada" non tocca "Adamo"."""
    ada, adamo = _user(client, "Ada"), _user(client, "Adamo")
    tid = _tournament(client, org)
    for person in (ada, adamo):
        rid = _join(client, tid, person)["id"]
        client.put(f"/api/tournaments/{tid}/registrations/{rid}/byes", headers=org, json={"byes": 1})
    client.delete("/api/auth/me", headers=ada)
    db_session.expire_all()
    details = [e.detail for e in db_session.query(AuditLog).filter_by(tournament_id=tid, action="byes_assigned")]
    assert sorted(details) == ["Adamo: 1 bye", "Utente eliminato: 1 bye"]


# ── I risultati proposti ──────────────────────────────────────

def test_only_the_last_proposal_of_a_result_stays_open(client, org, players, db_session):
    tid, _, first = _started(client, org, players[:2])
    judge, keeper = _user(client, "regola-judge"), _user(client, "regola-keeper")
    for name, role in (("regola-judge", "judge"), ("regola-keeper", "scorekeeper")):
        client.post(f"/api/tournaments/{tid}/staff", headers=org, json={"email": f"{name}@example.com", "role": role})
    pairing = first["pairings"][0]["id"]
    table = f"/api/tournaments/{tid}/pairings/{pairing}"
    for score in ((2, 0), (2, 1)):
        client.patch(f"{table}/result", headers=judge, json={"match_wins_a": score[0], "match_wins_b": score[1]})

    def states():
        db_session.expire_all()
        return [r.status for r in db_session.query(PairingResultReport).filter_by(pairing_id=pairing)
                .order_by(PairingResultReport.id)]

    assert states() == ["superseded", "pending"]
    # L'organizzatore scrive il risultato: la proposta vecchia non lo può più coprire.
    client.patch(f"{table}/result", headers=org, json={"match_wins_a": 0, "match_wins_b": 2})
    assert states() == ["superseded", "superseded"]
    assert client.post(f"{table}/confirm-report", headers=keeper).status_code == 404


def test_a_corrected_proposal_goes_back_to_be_confirmed(client, org, players):
    tid, _, first = _started(client, org, players[:2])
    table = f"/api/tournaments/{tid}/pairings/{first['pairings'][0]['id']}/player-result"
    client.patch(table, headers=players[0], json={"match_wins_a": 2, "match_wins_b": 0})
    refused = client.post(f"{table}/reject", headers=players[1], json={"note": "era 2-1"}).json()
    assert refused["pairings"][0]["report_status"] == "conflict"
    again = client.patch(table, headers=players[0], json={"match_wins_a": 2, "match_wins_b": 1}).json()
    assert again["pairings"][0]["report_status"] == "pending"
    done = client.post(f"{table}/confirm", headers=players[1]).json()["pairings"][0]
    assert (done["result"], done["report_status"]) == ("A", "confirmed")


# ── Il sorteggio ──────────────────────────────────────────────

def test_the_draw_starts_from_a_secret_that_never_leaves_the_server(client, org, db_session, sorteggio_vero):
    tid = _tournament(client, org)
    seed = db_session.get(Tournament, tid).draw_seed
    assert seed
    copy = client.post(f"/api/tournaments/{tid}/duplicate", headers=org)
    assert copy.status_code == 201, copy.text
    assert db_session.get(Tournament, copy.json()["id"]).draw_seed != seed
    for answer in (client.get(f"/api/tournaments/{tid}", headers=org), copy,
                   client.get("/api/tournaments/mine", headers=org)):
        assert "draw_seed" not in answer.text


def test_a_tournament_without_the_secret_keeps_its_old_draw():
    def order(seed, number):
        cards = list(range(16))
        draw(SimpleNamespace(id=number, draw_seed=seed), 16).shuffle(cards)
        return cards

    import random
    before = list(range(16))
    random.Random(7 * 1_000_003 + 16).shuffle(before)
    assert order(None, 7) == before
    assert order(123, 7) == order(123, 7) != before


# ── Il server ─────────────────────────────────────────────────

def test_made_up_addresses_do_not_fill_the_metrics(client):
    before = len(monitoring.REQUEST_LATENCY._metrics)
    for i in range(20):
        client.get(f"/indirizzo-inventato-{i}")
        client.get(f"/api/inventato/{i}/ancora")
        client.request(f"INVENTATO{i}", "/api/tournaments")
    assert len(monitoring.REQUEST_LATENCY._metrics) <= before + 4


def test_the_site_sends_the_queued_emails_before_stopping(monkeypatch):
    sent = []
    settings = email_service.get_settings()
    monkeypatch.setattr(settings, "smtp_host", "posta.example.com")
    monkeypatch.setattr(settings, "email_async", True)
    monkeypatch.setattr(email_service, "_deliver", lambda message, _: (time.sleep(0.05), sent.append(message["To"])))
    for i in range(6):
        email_service.send_email(f"p{i}@example.com", "Prova", "Testo")
    assert email_service.finish_sending(timeout=0) > 0     # non aspetta per sempre
    assert email_service.finish_sending(timeout=5) == 0
    assert len(sent) == 6
