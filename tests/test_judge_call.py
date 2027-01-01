"""
test_judge_call.py — «Chiama il judge» dal telefono di chi gioca.

Il tavolo passa a «serve judge» e chi arbitra riceve l'avviso. La chiamata vale solo
per il proprio tavolo, e la annulla solo chi l'ha fatta: l'avversario non può zittirla.
"""
from datetime import date, timedelta

import pytest


def _user(client, email, role="player"):
    client.post("/api/auth/register", json={
        "email": email, "display_name": email.split("@")[0], "password": "supersecret123", "role": role})
    login = client.post("/api/auth/login", json={"email": email, "password": "supersecret123"})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


class Room:
    """Un torneo gratuito avviato: chi organizza, un judge e quattro giocatori su due tavoli."""

    def __init__(self, client, judge=True):
        self.client = client
        self.org = _user(client, "call-org@example.com", role="organizer")
        self.tid = client.post("/api/tournaments", headers=self.org, json={
            "name": "Serata dei judge", "format": "Modern", "starts_on": str(date.today() + timedelta(days=1)),
            "capacity": 8, "entry_fee_cents": 0, "currency": "EUR", "status": "published",
            "decklist_required": False}).json()["id"]
        self.judge = _user(client, "call-judge@example.com")
        if judge:
            staffed = client.post(f"/api/tournaments/{self.tid}/staff", headers=self.org,
                                  json={"email": "call-judge@example.com", "role": "judge"})
            assert staffed.status_code == 201, staffed.text
        self.players = {}
        for i in range(4):
            player = _user(client, f"call-p{i}@example.com")
            reg = client.post(f"/api/tournaments/{self.tid}/registrations", headers=player, json={}).json()
            client.post(f"/api/tournaments/{self.tid}/registrations/{reg['id']}/mark-paid", headers=self.org)
            self.players[reg["id"]] = player
        started = client.post(f"/api/tournaments/{self.tid}/start", headers=self.org)
        assert started.status_code == 200, started.text
        self.tables = started.json()["pairings"]
        self.table = self.tables[0]
        self.one = self.players[self.table["player_a_registration_id"]]
        self.two = self.players[self.table["player_b_registration_id"]]

    def call(self, who, table=None, method="POST"):
        return self.client.request(
            method, f"/api/tournaments/{self.tid}/pairings/{(table or self.table)['id']}/judge-call", headers=who)

    def seen_by(self, who):
        """Il proprio tavolo, come lo legge il telefono di chi gioca."""
        return self.client.get(f"/api/tournaments/{self.tid}/my-pairings", headers=who).json()[-1]["pairings"][0]

    def bell(self, who):
        items = self.client.get("/api/notifications", headers=who).json()["items"]
        return [n for n in items if n["kind"] == "judge_call"]

    def staff(self, action, body):
        done = self.client.patch(f"/api/tournaments/{self.tid}/pairings/{self.table['id']}/{action}",
                                 headers=self.org, json=body)
        assert done.status_code == 200, done.text


def test_a_player_calls_the_judge_and_the_judge_hears_it(client):
    room = Room(client)
    called = room.call(room.one)
    assert called.status_code == 204, called.text

    assert room.seen_by(room.one)["table_status"] == "attention"
    note = room.bell(room.judge)[0]
    assert (note["detail"], note["context"], note["url"]) == (
        str(room.table["table_number"]), "Serata dei judge", f"/control.html?t={room.tid}&tavolo={room.table['table_number']}")
    assert (note["headline"], note["headline_params"]) == (
        "Tavolo {tavolo}: serve un judge", {"tavolo": str(room.table["table_number"])})
    # Il judge c'è: chi organizza lo vede in Regia, senza un avviso in più. E i giocatori niente.
    assert room.bell(room.org) == room.bell(room.one) == room.bell(room.two) == []


def test_without_judges_the_call_reaches_whoever_runs_the_tournament(client):
    room = Room(client, judge=False)
    assert room.call(room.one).status_code == 204
    assert len(room.bell(room.org)) == 1
    assert room.bell(room.judge) == []


def test_calling_twice_rings_once(client):
    room = Room(client)
    for who in (room.one, room.one, room.two):
        assert room.call(who).status_code == 204
    assert len(room.bell(room.judge)) == 1
    # Finita quella chiamata, una nuova si sente di nuovo.
    room.staff("status", {"status": "playing"})
    assert room.call(room.two).status_code == 204
    assert len(room.bell(room.judge)) == 2


def test_only_the_caller_takes_the_call_back(client):
    room = Room(client)
    room.call(room.one)
    assert room.seen_by(room.one)["judge_called_by_me"] is True
    assert room.seen_by(room.two)["judge_called_by_me"] is False

    assert room.call(room.two, method="DELETE").status_code == 403
    assert room.seen_by(room.one)["table_status"] == "attention"
    assert room.call(room.one, method="DELETE").status_code == 204
    assert room.seen_by(room.one)["table_status"] == "playing"
    # Ripeterlo non è un errore: la chiamata non c'è già più.
    assert room.call(room.one, method="DELETE").status_code == 204


def test_a_state_set_by_the_staff_is_not_the_players_to_clear(client):
    room = Room(client)
    room.staff("status", {"status": "called"})
    assert room.call(room.one, method="DELETE").status_code == 204
    assert room.seen_by(room.one)["table_status"] == "called"


def test_nobody_calls_from_a_table_that_is_not_theirs(client):
    room = Room(client)
    outsider = _user(client, "call-outsider@example.com")
    for who in (outsider, room.players[room.tables[1]["player_a_registration_id"]]):
        for method in ("POST", "DELETE"):
            assert room.call(who, method=method).status_code == 403
    assert room.bell(room.judge) == []


@pytest.mark.parametrize("ending", ["result", "closed"])
def test_a_finished_table_calls_nobody(client, ending):
    room = Room(client)
    if ending == "result":
        room.staff("result", {"match_wins_a": 2, "match_wins_b": 0})
    else:
        closed = client.post(f"/api/tournaments/{room.tid}/close", headers=room.org)
        assert closed.status_code == 200, closed.text
    assert room.call(room.one).status_code == 409
    assert room.bell(room.judge) == []
