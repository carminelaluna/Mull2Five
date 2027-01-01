"""
test_round_robin.py — Il girone: tutti contro tutti, da 3 a 8 giocatori, con gli incontri decisi all'inizio.
"""
from itertools import combinations

import pytest

from backend.app.models import Registration
from backend.app.services.round_robin import pairs_of_round, rounds_needed
from tests.test_round_redo import Floor, _user


class Girone(Floor):
    def __init__(self, client, prefix, players, **extra):
        super().__init__(client, prefix, players, **{"structure": "round_robin", "capacity": 8, **extra})

    def last(self):
        return self.rounds()[-1]["pairings"]

    def met(self):
        """Ogni incontro giocato finora, come coppia."""
        return [frozenset((p["player_a_registration_id"], p["player_b_registration_id"]))
                for r in self.rounds() for p in r["pairings"] if p["player_b_registration_id"]]

    def byes(self, pairings=None):
        return [p["player_a_registration_id"] for p in pairings or self.last() if not p["player_b_registration_id"]]

    def finish(self):
        for p in self.last():
            if p["player_b_registration_id"] and not p["result"]:
                done = self.client.patch(f"{self.url}/pairings/{p['id']}/result", headers=self.org,
                                         json={"match_wins_a": 2, "match_wins_b": 0})
                assert done.status_code == 200, done.text

    def next(self, **params):
        return self.client.post(f"{self.url}/rounds", headers=self.org, params=params)

    def standings(self):
        return self.client.get(f"{self.url}/standings", headers=self.org).json()

    def drop(self, registration_id):
        gone = self.client.patch(f"{self.url}/registrations/{registration_id}/drop?dropped=true", headers=self.org)
        assert gone.status_code < 300, gone.text


@pytest.mark.parametrize("players", range(3, 9))
def test_everybody_meets_everybody_once(players):
    ids = list(range(1, players + 1))
    rounds = [pairs_of_round(ids, number) for number in range(1, rounds_needed(players) + 1)]
    met = [frozenset(pair) for pairs in rounds for pair in pairs if len(pair) == 2]
    assert sorted(map(sorted, met)) == sorted(map(sorted, combinations(ids, 2)))
    for pairs in rounds:   # nessuno gioca due volte nello stesso turno, e nessuno manca
        assert sorted(rid for pair in pairs for rid in pair) == ids
    resting = [pair[0] for pairs in rounds for pair in pairs if len(pair) == 1]
    assert sorted(resting) == (ids if players % 2 else [])   # in dispari un riposo a testa


def test_a_whole_round_robin_and_then_it_is_over(client):
    event = Girone(client, "rr-whole", 5)
    for number in range(1, 6):
        assert len(event.byes()) == 1
        event.finish()
        if number < 5:
            assert event.next().status_code == 200
    assert len(event.met()) == len(set(event.met())) == 10
    # Nemmeno chi insiste crea un turno in più: gli incontri sono finiti.
    over = event.next(force=True)
    assert over.status_code == 409
    assert "tutti hanno incontrato tutti" in over.json()["detail"]
    assert len(event.standings()) == 5


def test_who_still_had_to_meet_a_dropped_player_wins_that_round(client):
    event = Girone(client, "rr-drop", 4)
    event.finish()
    gone = event.last()[0]["player_a_registration_id"]
    played = {rid for pair in event.met() if gone in pair for rid in pair} - {gone}
    event.drop(gone)
    for _ in range(2):
        assert event.next().status_code == 200
        event.finish()
    resting = [rid for r in event.rounds() for rid in event.byes(r["pairings"])] if event.byes() else []
    assert sorted(resting) == sorted(set(event.regs) - {gone} - played)
    assert len(event.met()) == len(set(event.met())) == 4   # quello giocato col ritirato resta
    assert next(row for row in event.standings() if row["registration_id"] == gone)["points"] == 3


def test_redoing_the_first_round_without_an_absent_player(client):
    event = Girone(client, "rr-redo", 6)
    absent = event.regs[0]
    redone = event.client.post(f"{event.url}/rounds/regenerate", headers=event.org,
                               json={"drop_registration_ids": [absent]})
    assert redone.status_code == 200, redone.text
    for number in range(1, 6):   # in cinque: cinque turni, e l'assente non c'è mai stato
        event.finish()
        if number < 5:
            assert event.next().status_code == 200
    assert len(event.met()) == 10
    assert all(absent not in pair for pair in event.met())
    assert event.next().status_code == 409


def test_a_corrected_result_does_not_question_the_next_round(client):
    event = Girone(client, "rr-fix", 4)
    first = event.last()[0]
    event.finish()
    event.next()
    fixed = event.client.patch(f"{event.url}/pairings/{first['id']}/correct", headers=event.org,
                               json={"match_wins_a": 0, "match_wins_b": 2, "reason": "scambiati"})
    assert fixed.status_code == 200, fixed.text
    assert not event.rounds()[-1]["outdated"]


def test_the_pairings_are_not_written_by_hand(client):
    event = Girone(client, "rr-hand", 4)
    board = event.client.get(f"{event.url}/rounds/board", headers=event.org)
    assert board.status_code == 409
    assert "girone" in board.json()["detail"].lower()


def test_nobody_enters_a_round_robin_already_started(client):
    event = Girone(client, "rr-late", 4, late_registration_enabled=True)
    late = _user(client, "rr-late-comer@example.com")
    assert client.post(f"{event.url}/registrations", headers=late, json={}).status_code == 409
    desk = client.post(f"{event.url}/walk-in", headers=event.org,
                       json={"email": "rr-late-comer@example.com", "display_name": "Tardi", "mark_paid": True})
    assert desk.status_code == 409


@pytest.mark.parametrize("wrong", [{"capacity": 9}, {"capacity": 2}, {"team_size": 3}])
def test_what_a_round_robin_cannot_be(client, wrong):
    org = Floor(client, f"rr-no-{next(iter(wrong))}{next(iter(wrong.values()))}", 2).org
    body = {"name": "Girone", "format": "Modern", "starts_on": "2030-01-05", "capacity": 8, "entry_fee_cents": 0,
            "structure": "round_robin", **wrong}
    assert client.post("/api/tournaments", headers=org, json=body).status_code == 422
    made = client.post("/api/tournaments", headers=org, json={**body, **wrong, "structure": "swiss", "team_size": 1,
                                                              "capacity": 32}).json()
    url = f"/api/tournaments/{made['id']}"
    assert client.patch(url, headers=org, json={"structure": "round_robin"}).status_code == 422   # 32 posti
    assert client.patch(url, headers=org, json={"structure": "round_robin", "capacity": 8}).status_code == 200
    assert client.patch(url, headers=org, json={"capacity": 9}).status_code == 422


def test_two_players_are_not_a_round_robin(client):
    with pytest.raises(AssertionError, match="Servono almeno tre giocatori idonei"):
        Girone(client, "rr-two", 2)


def test_it_goes_on_with_two_players_left(client):
    event = Girone(client, "rr-left", 4)
    event.finish()
    for registration_id in event.regs[:2]:
        event.drop(registration_id)
    for _ in range(2):
        assert event.next().status_code == 200
        event.finish()
    assert event.next().status_code == 409


def test_nobody_skips_a_round_by_an_assigned_bye(client, db_session):
    event = Girone(client, "rr-byes", 4)
    db_session.get(Registration, event.regs[0]).byes = 2   # assegnati quando era ancora una svizzera
    db_session.commit()
    event.finish()
    assert event.next().status_code == 200
    assert event.byes() == []
