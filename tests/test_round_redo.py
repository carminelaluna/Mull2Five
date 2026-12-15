"""
test_round_redo.py — Un risultato corretto quando il turno dopo c'è già.

Il 14/12/2026 un risultato del terzo turno è stato corretto a semifinali già
generate: sono rimaste col giocatore sbagliato. Qui si controlla che il turno
abbinato sui risultati vecchi sia segnato (`outdated`, l'avviso in Regia) e che
rifarlo dia gli incontri giusti, in svizzera e nel tabellone. In fondo, la
migrazione 0019.
"""
from datetime import timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import StaticPool

from backend.app.core.clock import local_today
from backend.app.models import Notification


def _user(client, email, role="player"):
    client.post("/api/auth/register", json={
        "email": email, "display_name": email.split("@")[0],
        "password": "supersecret123", "role": role,
    })
    login = client.post("/api/auth/login", json={"email": email, "password": "supersecret123"})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


class Floor:
    """Un torneo avviato, e i gesti di chi sta in Regia."""

    def __init__(self, client, prefix, players, **extra):
        self.client = client
        self.org = _user(client, f"{prefix}-org@example.com", role="organizer")
        created = client.post("/api/tournaments", headers=self.org, json={
            "name": "Finals", "format": "Modern",
            "starts_on": str(local_today() + timedelta(days=2)), "start_time": "20:00",
            "capacity": 64, "entry_fee_cents": 0, "currency": "EUR", "status": "published",
            "pay_at_event": True, "decklist_required": False,
            "standings_public": True, "pairings_public": True, **extra,
        })
        assert created.status_code == 201, created.text
        self.url = f"/api/tournaments/{created.json()['id']}"
        self.regs = []
        self.players = []
        for i in range(players):
            self.players.append(_user(client, f"{prefix}-p{i}@example.com"))
            walk_in = client.post(f"{self.url}/walk-in", headers=self.org, json={
                "email": f"{prefix}-p{i}@example.com", "display_name": f"P{i}", "mark_paid": True})
            assert walk_in.status_code == 201, walk_in.text
            self.regs.append(walk_in.json()["id"])
        started = client.post(f"{self.url}/start", headers=self.org)
        assert started.status_code == 200, started.text

    def rounds(self):
        return self.client.get(f"{self.url}/rounds", headers=self.org).json()

    def play(self, *scores):
        """Tutti i tavoli dell'ultimo turno. Senza punteggi vince sempre il primo, 2-0."""
        pairings = [p for p in self.rounds()[-1]["pairings"] if p["player_b_registration_id"]]
        for pairing, (a, b) in zip(pairings, scores or [(2, 0)] * len(pairings), strict=True):
            response = self.client.patch(f"{self.url}/pairings/{pairing['id']}/result", headers=self.org,
                                         json={"match_wins_a": a, "match_wins_b": b, "draws": 0})
            assert response.status_code == 200, response.text
        return pairings

    def generate(self):
        created = self.client.post(f"{self.url}/rounds", headers=self.org)
        assert created.status_code == 200, created.text
        return created.json()

    def correct(self, pairing, a, b):
        response = self.client.patch(f"{self.url}/pairings/{pairing['id']}/correct", headers=self.org,
                                     json={"match_wins_a": a, "match_wins_b": b, "draws": 0})
        assert response.status_code == 200, response.text

    def redo(self, **body):
        return self.client.post(f"{self.url}/rounds/regenerate", headers=self.org, json=body)

    def outdated(self):
        return [r["number"] for r in self.rounds() if r["outdated"]]


def _matches(round_):
    return {frozenset((p["player_a_registration_id"], p["player_b_registration_id"])) for p in round_["pairings"]}


def _sides(pairing):
    return pairing["player_a_registration_id"], pairing["player_b_registration_id"]


# ── In svizzera ───────────────────────────────────────────────

def test_swiss_round_is_redone_with_the_corrected_result(client):
    floor = Floor(client, "redo-swiss", 4)
    first, second = floor.play()
    (a, b), (c, d) = _sides(first), _sides(second)
    old = floor.generate()
    assert _matches(old) == {frozenset((a, c)), frozenset((b, d))}
    assert floor.outdated() == []

    floor.correct(first, 0, 2)
    assert floor.outdated() == [2]

    redone = floor.redo(round_id=old["id"])
    assert redone.status_code == 200, redone.text
    assert redone.json()["number"] == 2
    assert _matches(redone.json()) == {frozenset((b, c)), frozenset((a, d))}
    assert floor.outdated() == []
    assert len(floor.rounds()) == 2


def test_the_same_winner_does_not_touch_a_swiss_round(client):
    """Da 2-0 a 2-1 i punti sono gli stessi: il turno dopo è ancora giusto."""
    floor = Floor(client, "redo-same", 4)
    first, _ = floor.play()
    floor.generate()
    floor.correct(first, 2, 1)
    assert floor.outdated() == []


def test_correcting_the_round_being_played_warns_of_nothing(client):
    floor = Floor(client, "redo-last", 4)
    floor.play()
    floor.generate()
    first, _ = floor.play()
    floor.correct(first, 0, 2)
    assert floor.outdated() == []


# ── Nel tabellone ─────────────────────────────────────────────

def test_the_semifinals_follow_the_corrected_standings(client):
    """Il 14/12/2026: corretto l'ultimo turno di svizzera a semifinali già fatte."""
    floor = Floor(client, "redo-cut", 8, structure="swiss_topcut", swiss_rounds=2, top_cut_size=4)
    floor.play()
    floor.generate()
    last_swiss = floor.play()
    semis = floor.generate()
    assert semis["phase"] == "topcut"
    in_top = {rid for match in _matches(semis) for rid in match}

    # Un tavolo fra uno dentro e uno fuori: con la correzione si scambiano di posto.
    wrong = next(p for p in last_swiss if len(set(_sides(p)) & in_top) == 1)
    floor.correct(wrong, 0, 2)
    assert floor.outdated() == [3]
    assert _matches(floor.rounds()[-1]) == _matches(semis)   # da sole non cambiano

    redone = floor.redo(round_id=semis["id"])
    assert redone.status_code == 200, redone.text
    top = [row["registration_id"] for row in
           client.get(f"{floor.url}/standings", headers=floor.org).json()][:4]
    seated = {rid for match in _matches(redone.json()) for rid in match}
    assert seated == set(top) and seated != in_top
    assert redone.json()["phase"] == "topcut" and floor.outdated() == []


def test_the_cut_also_depends_on_the_score(client):
    """Nella Top si entra per spareggi: tre vincitori 2-0 per due posti, e chi
    diventa 2-1 resta fuori. Se invece i due in finale restano quelli, niente avviso."""
    floor = Floor(client, "redo-tiebreak", 6, structure="swiss_topcut", swiss_rounds=1, top_cut_size=2)
    first_round = floor.play()
    final = floor.generate()
    finalists = {rid for match in _matches(final) for rid in match}
    inside = next(p for p in first_round if _sides(p)[0] in finalists)
    outside = next(p for p in first_round if _sides(p)[0] not in finalists)

    floor.correct(outside, 2, 1)
    assert floor.outdated() == []
    floor.correct(outside, 2, 0)
    floor.correct(inside, 2, 1)
    assert floor.outdated() == [2]
    redone = floor.redo(round_id=final["id"]).json()
    assert _matches(redone) == {frozenset((finalists - {_sides(inside)[0]}) | {_sides(outside)[0]})}


def test_putting_the_old_result_back_clears_the_bracket(client):
    floor = Floor(client, "redo-back", 4, structure="single_elimination")
    first, _ = floor.play()
    floor.generate()
    floor.play()            # la finale è già giocata: non si può più rifare
    floor.correct(first, 0, 2)
    assert floor.outdated() == [2]
    floor.correct(first, 2, 1)
    assert floor.outdated() == []


def test_the_final_gets_the_right_finalist(client):
    floor = Floor(client, "redo-final", 4, structure="single_elimination")
    first, second = floor.play()
    final = floor.generate()
    assert _matches(final) == {frozenset((_sides(first)[0], _sides(second)[0]))}

    floor.correct(first, 0, 2)
    assert floor.outdated() == [2]
    redone = floor.redo(round_id=final["id"])
    assert redone.status_code == 200, redone.text
    assert _matches(redone.json()) == {frozenset((_sides(first)[1], _sides(second)[0]))}


def test_a_quarterfinal_concerns_the_semifinals_not_the_final(client):
    """La finale viene dalle semifinali, già giocate: rifarla darebbe la stessa finale."""
    floor = Floor(client, "redo-quarter", 8, structure="single_elimination")
    quarter = floor.play()[0]
    floor.generate()
    floor.play()
    floor.generate()
    floor.correct(quarter, 0, 2)
    assert floor.outdated() == [2]


# ── Quando non si può, e cosa resta ───────────────────────────

def test_a_round_with_results_stays_and_says_it(client):
    floor = Floor(client, "redo-late", 4)
    first, _ = floor.play()
    played = floor.generate()
    floor.play()
    floor.correct(first, 0, 2)
    assert floor.outdated() == [2]
    assert floor.redo(round_id=played["id"]).status_code == 409
    assert _matches(floor.rounds()[-1]) == _matches(played)


def test_redo_stops_if_another_round_was_born_meanwhile(client):
    """La Regia mostra ancora il turno 1, ma da un altro dispositivo c'è già il 2."""
    floor = Floor(client, "redo-stale", 4)
    seen = floor.rounds()[-1]
    floor.play()
    newer = floor.generate()
    assert floor.redo(round_id=seen["id"]).status_code == 409
    assert floor.rounds()[-1]["id"] == newer["id"]


def test_a_redo_that_cannot_pair_leaves_the_round(client, db_session):
    """Senza due giocatori il turno vecchio spariva lo stesso, e non ne nasceva un altro."""
    floor = Floor(client, "redo-alone", 4)
    before = floor.rounds()
    refused = floor.redo(drop_registration_ids=floor.regs[1:])
    assert refused.status_code == 409, refused.text
    db_session.rollback()   # come fa la chiusura della sessione a fine richiesta
    assert floor.rounds() == before


def test_pairings_written_by_hand_clear_the_warning(client):
    floor = Floor(client, "redo-hand", 4)
    first, second = floor.play()
    (a, b), (c, d) = _sides(first), _sides(second)
    round_ = floor.generate()
    floor.correct(first, 0, 2)
    saved = client.put(f"{floor.url}/rounds/{round_['id']}/pairings", headers=floor.org, json={
        "number": 2, "pairings": [
            {"table_number": 1, "player_a_registration_id": b, "player_b_registration_id": c},
            {"table_number": 2, "player_a_registration_id": a, "player_b_registration_id": d}]})
    assert saved.status_code == 200, saved.text
    assert floor.outdated() == []


def test_the_draft_segment_survives_the_redo(client):
    floor = Floor(client, "redo-format", 4)
    round_ = floor.rounds()[-1]
    assert client.patch(f"{floor.url}/rounds/{round_['id']}/format", headers=floor.org,
                        json={"format": "Draft"}).status_code == 200
    assert floor.redo().json()["format"] == "Draft"
    assert floor.rounds()[-1]["format"] == "Draft"


@pytest.mark.parametrize("corrected", [True, False])
def test_only_who_moves_is_told(client, db_session, corrected):
    """Chi resta allo stesso tavolo con lo stesso avversario non riceve un altro avviso."""
    floor = Floor(client, f"redo-bell-{corrected}", 4)
    first, _ = floor.play()
    round_ = floor.generate()

    def told():
        return db_session.scalar(sa.select(sa.func.count(Notification.id)).where(
            Notification.kind == "pairings", Notification.detail == "2"))

    assert told() == 4
    if corrected:
        floor.correct(first, 0, 2)
    else:
        # Segnato da un giocatore e non ancora confermato: rifacendo il turno si perde.
        seat = round_["pairings"][0]
        player = floor.players[floor.regs.index(seat["player_a_registration_id"])]
        reported = client.patch(f"{floor.url}/pairings/{seat['id']}/player-result", headers=player,
                                json={"match_wins_a": 2, "match_wins_b": 0, "draws": 0})
        assert reported.status_code == 200, reported.text
    assert floor.redo(round_id=round_["id"]).status_code == 200
    assert told() == (8 if corrected else 4)
    assert all(not p["report_status"] for p in floor.rounds()[-1]["pairings"])


# ── La migrazione ─────────────────────────────────────────────

def test_the_migration_leaves_past_rounds_alone():
    import importlib.util
    from pathlib import Path

    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    path = Path(__file__).resolve().parent.parent / "migrations/versions/0019_round_outdated.py"
    spec = importlib.util.spec_from_file_location("revision_0019", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    engine = sa.create_engine("sqlite://", poolclass=StaticPool)
    with engine.begin() as connection:
        connection.execute(sa.text("CREATE TABLE rounds (id INTEGER PRIMARY KEY, number INTEGER)"))
        connection.execute(sa.text("INSERT INTO rounds (id, number) VALUES (:id, :id)"),
                           [{"id": n} for n in (1, 2, 3)])
        for _ in range(2):   # anche se riparte da capo
            with Operations.context(MigrationContext.configure(connection)):
                module.upgrade()
        # Un turno creato dal sito vecchio, che la colonna non la conosce.
        connection.execute(sa.text("INSERT INTO rounds (id, number) VALUES (4, 4)"))
        assert connection.execute(sa.text("SELECT outdated FROM rounds")).scalars().all() == [0, 0, 0, 0]
