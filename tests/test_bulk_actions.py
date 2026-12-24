"""
test_bulk_actions.py — Check-in e rimozione in blocco dalla scheda Giocatori.

Al banco la fila non aspetta un clic per volta. Ma chi ha pagato non si toglie
dal torneo con una spunta: prima lo si rimborsa.
"""
from datetime import timedelta

import pytest

from backend.app.core.clock import local_today


def _user(client, email, role="player"):
    client.post("/api/auth/register", json={
        "email": email, "display_name": email.split("@")[0],
        "password": "supersecret123", "role": role})
    login = client.post("/api/auth/login", json={"email": email, "password": "supersecret123"})
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest.fixture
def torneo(client):
    org = _user(client, "bulk-org@example.com", role="organizer")
    tid = client.post("/api/tournaments", headers=org, json={
        "name": "Serata", "format": "Modern", "event_type": "locals",
        "starts_on": str(local_today() + timedelta(days=2)), "start_time": "20:30",
        "capacity": 16, "entry_fee_cents": 1000, "currency": "EUR", "status": "published",
        "pay_at_event": True, "decklist_required": False, "check_in_required": True}).json()["id"]
    iscritti = []
    for i in range(3):
        reg = client.post(f"/api/tournaments/{tid}/walk-in", headers=org,
                          json={"display_name": f"Giocatore {i}", "mark_paid": i == 0}).json()
        iscritti.append(reg["id"])
    return {"org": org, "tid": tid, "iscritti": iscritti}


def test_check_in_of_everyone_selected(client, torneo):
    esito = client.post(f"/api/tournaments/{torneo['tid']}/registrations/bulk-check-in",
                        headers=torneo["org"], json={"registration_ids": torneo["iscritti"]})
    assert esito.status_code == 200, esito.text
    assert esito.json() == {"done": 3, "skipped": []}

    lista = client.get(f"/api/tournaments/{torneo['tid']}/registrations", headers=torneo["org"]).json()
    assert all(r["checked_in"] for r in lista)

    # Ripeterlo non è un errore: chi c'è già non viene ricontato.
    di_nuovo = client.post(f"/api/tournaments/{torneo['tid']}/registrations/bulk-check-in",
                           headers=torneo["org"], json={"registration_ids": torneo["iscritti"]})
    assert di_nuovo.json()["done"] == 0


def test_whoever_paid_is_not_dropped_by_a_tick(client, torneo):
    esito = client.post(f"/api/tournaments/{torneo['tid']}/registrations/bulk-drop",
                        headers=torneo["org"], json={"registration_ids": torneo["iscritti"]})
    assert esito.status_code == 200, esito.text
    corpo = esito.json()
    assert corpo["done"] == 2                       # i due che non avevano pagato
    assert [s for s in corpo["skipped"] if "ha pagato" in s]

    lista = client.get(f"/api/tournaments/{torneo['tid']}/registrations", headers=torneo["org"]).json()
    ritirati = {r["id"] for r in lista if r["dropped"]}
    assert ritirati == set(torneo["iscritti"][1:])


def test_a_judge_checks_in_but_does_not_drop(client, torneo):
    judge = _user(client, "bulk-judge@example.com")
    client.post(f"/api/tournaments/{torneo['tid']}/staff", headers=torneo["org"],
                json={"email": "bulk-judge@example.com", "role": "judge"})

    assert client.post(f"/api/tournaments/{torneo['tid']}/registrations/bulk-check-in",
                       headers=judge, json={"registration_ids": torneo["iscritti"]}).status_code == 200
    assert client.post(f"/api/tournaments/{torneo['tid']}/registrations/bulk-drop",
                       headers=judge, json={"registration_ids": torneo["iscritti"]}).status_code in (403, 404)


# ── Rimuovere del tutto ──────────────────────────────────

def _remove(client, torneo, registration_id, headers=None):
    return client.delete(f"/api/tournaments/{torneo['tid']}/registrations/{registration_id}",
                         headers=headers or torneo["org"])


def _ids(client, torneo):
    rows = client.get(f"/api/tournaments/{torneo['tid']}/registrations", headers=torneo["org"]).json()
    return {row["id"] for row in rows}


def test_a_removed_player_is_gone_and_can_register_again(client, torneo):
    player = _user(client, "bulk-player@example.com")
    register = lambda: client.post(f"/api/tournaments/{torneo['tid']}/registrations", headers=player, json={})  # noqa: E731
    first = register()
    assert first.status_code == 201, first.text
    assert _remove(client, torneo, first.json()["id"]).status_code == 204
    assert first.json()["id"] not in _ids(client, torneo)

    kinds = [n["kind"] for n in client.get("/api/notifications", headers=player).json()["items"]]
    assert "removed" in kinds
    assert register().status_code == 201


def test_whoever_paid_or_played_cannot_be_removed(client, torneo):
    paid, played, late = torneo["iscritti"]
    refused = _remove(client, torneo, paid)
    assert refused.status_code == 409 and "Ha pagato" in refused.json()["detail"]

    penalty = client.post(f"/api/tournaments/{torneo['tid']}/penalties", headers=torneo["org"],
                          json={"registration_id": played, "kind": "warning"})
    assert penalty.status_code in (200, 201), penalty.text
    refused = _remove(client, torneo, played)
    assert refused.status_code == 409 and "penalità" in refused.json()["detail"]
    assert _remove(client, torneo, late).status_code == 204
    assert _ids(client, torneo) == {paid, played}


def test_only_who_runs_the_tournament_removes(client, torneo):
    target = torneo["iscritti"][1]
    judge = _user(client, "bulk-judge2@example.com")
    client.post(f"/api/tournaments/{torneo['tid']}/staff", headers=torneo["org"],
                json={"email": "bulk-judge2@example.com", "role": "judge"})
    other = _user(client, "bulk-other@example.com", role="organizer")
    assert _remove(client, torneo, target, judge).status_code in (403, 404)
    assert _remove(client, torneo, target, other).status_code in (403, 404)
    assert target in _ids(client, torneo)


def test_the_freed_seat_goes_to_the_waitlist(client, torneo):
    client.patch(f"/api/tournaments/{torneo['tid']}", headers=torneo["org"], json={"capacity": 3})
    waiting = _user(client, "bulk-waiting@example.com")
    queued = client.post(f"/api/tournaments/{torneo['tid']}/registrations", headers=waiting, json={}).json()
    assert queued["waitlisted"] is True
    assert _remove(client, torneo, torneo["iscritti"][1]).status_code == 204
    rows = client.get(f"/api/tournaments/{torneo['tid']}/registrations", headers=torneo["org"]).json()
    assert next(row for row in rows if row["id"] == queued["id"])["waitlisted"] is False


def test_a_paired_player_cannot_be_removed(client, torneo):
    """A torneo iniziato: chi ha un tavolo resta, chi è entrato tardi no."""
    free = client.post("/api/tournaments", headers=torneo["org"], json={
        "name": "Gratis", "format": "Modern", "event_type": "locals", "starts_on": str(local_today()),
        "capacity": 16, "entry_fee_cents": 0, "status": "published", "decklist_required": False,
        "check_in_required": False}).json()["id"]
    torneo, base = {**torneo, "tid": free}, f"/api/tournaments/{free}"
    paired = [client.post(f"{base}/walk-in", headers=torneo["org"], json={"display_name": f"In gioco {i}"}).json()["id"]
              for i in range(2)]
    started = client.post(f"{base}/start", headers=torneo["org"])
    assert started.status_code in (200, 201), started.text
    for registration_id in paired:
        refused = _remove(client, torneo, registration_id)
        assert refused.status_code == 409 and "abbinamento" in refused.json()["detail"]
    late = client.post(f"{base}/walk-in", headers=torneo["org"], json={"display_name": "Tardi"})
    assert late.status_code == 201, late.text
    assert _remove(client, torneo, late.json()["id"]).status_code == 204
    assert _remove(client, torneo, late.json()["id"]).status_code == 404
