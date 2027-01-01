"""
test_commander.py — Un torneo a tavoli da quattro, dalla creazione alla finale.

I conti stanno in services/multiplayer.py (tests/test_multiplayer.py); qui si passa
dalle stesse rotte di chi organizza, arbitra e gioca.
"""
import csv
import io

import pytest
import sqlalchemy as sa

from backend.app.core.config import get_settings
from backend.app.models import Pairing, Registration, Round, Season, Tournament
from tests.test_round_redo import Floor


@pytest.fixture(autouse=True)
def commander(monkeypatch):
    monkeypatch.setattr(get_settings(), "commander_tables_enabled", True)


class Pod(Floor):
    """Un torneo di Commander avviato."""

    def __init__(self, client, prefix, players, **extra):
        super().__init__(client, prefix, players, format="Commander", table_size=4, **extra)
        self.id = int(self.url.rsplit("/", 1)[1])

    def tables(self):
        """I tavoli dell'ultimo turno, senza il bye."""
        return [p for p in self.rounds()[-1]["pairings"] if p["player_b_registration_id"]]

    def seats(self, pairing):
        return [seat["registration_id"] for seat in pairing["seats"]]

    def who(self, registration_id):
        return self.players[self.regs.index(registration_id)]

    def wins(self, pairing, seat, who=None, path="result"):
        """`seat` da 1 a 4; 0 è la patta."""
        return self.client.patch(f"{self.url}/pairings/{pairing['id']}/{path}", headers=who or self.org,
                                 json={"winner_seat": seat})

    def all_win(self, seat=1):
        tables = self.tables()
        for pairing in tables:
            done = self.wins(pairing, seat)
            assert done.status_code == 200, done.text
        return tables

    def standings(self):
        return self.client.get(f"{self.url}/standings", headers=self.org).json()

    def points(self):
        return {row["registration_id"]: row["points"] for row in self.standings()}


def _payload(**extra):
    return {"name": "Commander", "format": "Commander", "starts_on": "2030-01-05", "capacity": 40,
            "entry_fee_cents": 0, "table_size": 4, **extra}


# ── Creazione ─────────────────────────────────────────────────

def test_switched_off_nobody_can_create_one(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "commander_tables_enabled", False)
    org = Floor(client, "cmd-off", 2).org
    assert client.post("/api/tournaments", headers=org, json=_payload()).status_code == 422
    two = client.post("/api/tournaments", headers=org, json=_payload(table_size=2)).json()
    assert client.patch(f"/api/tournaments/{two['id']}", headers=org, json={"table_size": 4}).status_code == 422


def test_an_automatic_top_cut_is_one_final_table(client):
    org = Floor(client, "cmd-auto", 2).org
    made = client.post("/api/tournaments", headers=org, json=_payload(structure="swiss_topcut"))
    assert made.status_code == 201, made.text
    assert (made.json()["top_cut_size"], made.json()["top_cut_auto"]) == (4, True)


def test_the_draft_pods_are_for_tables_of_two(client):
    org = Floor(client, "cmd-pods", 2).org
    made = client.post("/api/tournaments", headers=org, json=_payload()).json()
    refused = client.post(f"/api/tournaments/{made['id']}/pods", headers=org, json={"pod_size": 8})
    assert refused.status_code == 409 and "quattro" in refused.json()["detail"]


def test_the_settings_of_a_table_of_four(client):
    org = Floor(client, "cmd-new", 2).org

    def create(**extra):
        return client.post("/api/tournaments", headers=org, json=_payload(**extra))

    made = create().json()
    assert [made[k] for k in ("table_size", "points_win", "points_draw", "points_loss", "best_of")] == [4, 5, 1, 0, 1]
    own = create(points_win=7, points_draw=2, points_loss=1, structure="swiss_topcut", top_cut_size=16).json()
    assert [own[k] for k in ("points_win", "points_draw", "points_loss", "top_cut_size")] == [7, 2, 1, 16]
    # A due i punti sono quelli del regolamento, qualunque cosa arrivi.
    two = create(table_size=2, points_win=9).json()
    assert [two[k] for k in ("table_size", "points_win", "points_draw", "points_loss", "best_of")] == [2, 3, 1, 0, 3]
    for wrong in ({"structure": "single_elimination"}, {"team_size": 2}, {"table_size": 3}, {"points_win": 0},
                  {"structure": "swiss_topcut", "top_cut_size": 8}, {"points_win": 1, "points_draw": 1},
                  {"points_draw": 0, "points_loss": 1}):
        assert create(**wrong).status_code == 422, wrong


def test_changing_the_settings(client):
    org = Floor(client, "cmd-edit", 2).org
    made = client.post("/api/tournaments", headers=org, json=_payload(table_size=2)).json()
    url = f"/api/tournaments/{made['id']}"

    def change(**fields):
        return client.patch(url, headers=org, json=fields)

    four = change(table_size=4).json()
    assert [four[k] for k in ("table_size", "points_win", "points_draw", "points_loss", "best_of")] == [4, 5, 1, 0, 1]
    assert change(points_win=6).json()["points_win"] == 6
    assert change(points_draw=6).status_code == 422
    assert change(structure="single_elimination").status_code == 422
    assert change(team_size=2).status_code == 422
    two = change(table_size=2).json()
    assert [two[k] for k in ("table_size", "points_win", "best_of")] == [2, 3, 3]


def test_a_started_tournament_keeps_its_tables(client):
    floor = Pod(client, "cmd-lock", 4)
    for fields in ({"table_size": 2}, {"points_win": 7}):
        assert client.patch(floor.url, headers=floor.org, json=fields).status_code == 409


def test_copies_and_templates_keep_the_tables(client):
    floor = Pod(client, "cmd-copy", 4, points_win=6)
    copy = client.post(f"{floor.url}/duplicate", headers=floor.org).json()
    assert (copy["table_size"], copy["points_win"], copy["points_draw"]) == (4, 6, 1)
    saved = client.post("/api/tournaments/templates", headers=floor.org,
                        json={"name": "Giovedì", "from_tournament_id": floor.id}).json()
    assert (saved["payload"]["table_size"], saved["payload"]["points_win"]) == (4, 6)


# ── Turni ─────────────────────────────────────────────────────

def test_ten_players_all_sit(client):
    floor = Pod(client, "cmd-ten", 10)
    first = floor.tables()
    assert [len(p["seats"]) for p in first] == [4, 3, 3]
    assert sorted(rid for p in first for rid in floor.seats(p)) == sorted(floor.regs)
    assert [p["table_number"] for p in first] == [1, 2, 3]
    floor.all_win()
    floor.generate()
    second = floor.tables()
    assert sorted(rid for p in second for rid in floor.seats(p)) == sorted(floor.regs)


def test_nobody_meets_the_same_players_again(client):
    floor = Pod(client, "cmd-nine", 9)
    first = [set(floor.seats(p)) for p in floor.all_win()]
    floor.generate()
    second = [set(floor.seats(p)) for p in floor.tables()]
    assert [len(old & new) for old in first for new in second] == [1] * 9


def test_five_players_one_rests_and_wins(client):
    floor = Pod(client, "cmd-five", 5)
    pairings = floor.rounds()[-1]["pairings"]
    assert [len(p["seats"]) for p in pairings] == [4, 0], "il bye è quello di sempre"
    assert pairings[1]["player_b"] is None and pairings[1]["result"] == "A"
    alone = pairings[1]["player_a_registration_id"]
    assert floor.points()[alone] == 5
    floor.all_win()
    floor.generate()
    assert floor.rounds()[-1]["pairings"][1]["player_a_registration_id"] != alone


def test_two_players_are_not_enough(client):
    floor = Floor(client, "cmd-two", 2)
    made = client.post("/api/tournaments", headers=floor.org, json=_payload(decklist_required=False)).json()
    url = f"/api/tournaments/{made['id']}"
    for i in range(2):
        client.post(f"{url}/walk-in", headers=floor.org,
                    json={"email": f"cmd-two-p{i}@example.com", "display_name": f"P{i}", "mark_paid": True})
    refused = client.post(f"{url}/start", headers=floor.org)
    assert refused.status_code == 409 and "tre" in refused.json()["detail"]


def test_the_rounds_advised_are_those_of_tables_of_four(client):
    """Con nove giocatori a due sarebbero quattro turni, a quattro bastano tre."""
    floor = Pod(client, "cmd-extra", 9)
    for _ in range(2):
        floor.all_win()
        floor.generate()
    floor.all_win()
    extra = client.post(f"{floor.url}/rounds", headers=floor.org)
    assert extra.status_code == 409 and "EXTRA_SWISS_ROUND" in extra.text


def test_pairings_by_hand(client):
    floor = Pod(client, "cmd-hand", 8)
    round_ = floor.rounds()[-1]
    board = client.get(f"{floor.url}/rounds/board", headers=floor.org, params={"round_id": round_["id"]}).json()
    names = ("player_a", "player_b", "player_c", "player_d")
    keys = [f"{name}_registration_id" for name in names]
    assert sorted(p[k] for p in board["pairings"] for k in keys) == sorted(floor.regs)

    def write(*tables):
        return client.put(f"{floor.url}/rounds/{round_['id']}/pairings", headers=floor.org, json={
            "number": 1, "pairings": [{"table_number": n, **dict(zip(keys, t, strict=False))}
                                      for n, t in enumerate(tables, 1)]})

    r = floor.regs
    done = write(r[:4], r[4:])
    assert done.status_code == 200, done.text
    assert [floor.seats(p) for p in floor.tables()] == [r[:4], r[4:]]
    # Cambia solo il posto: è un altro tavolo, chi comincia conta.
    assert write(r[3::-1], r[4:]).status_code == 200
    assert floor.seats(floor.tables()[0]) == r[3::-1]
    assert write(r[:2], r[2:5], r[5:]).status_code == 422, "in due non si gioca"
    assert write(r[:4], r[3:7]).status_code == 422, "uno sta in due tavoli, uno in nessuno"


def test_the_next_round_by_hand(client):
    floor = Pod(client, "cmd-next", 8)
    floor.all_win()
    board = client.get(f"{floor.url}/rounds/board", headers=floor.org).json()
    assert all(p["player_d_registration_id"] for p in board["pairings"])
    made = client.post(f"{floor.url}/rounds/by-hand", headers=floor.org,
                       json={"number": 2, "pairings": board["pairings"]})
    assert made.status_code == 200, made.text
    assert [len(p["seats"]) for p in made.json()["pairings"]] == [4, 4]


def test_a_table_of_two_does_not_take_a_third(client):
    floor = Floor(client, "cmd-third", 4)
    a, b, c, d = floor.regs
    refused = client.put(f"{floor.url}/rounds/{floor.rounds()[-1]['id']}/pairings", headers=floor.org, json={
        "number": 1, "pairings": [{"table_number": 1, "player_a_registration_id": a, "player_b_registration_id": b,
                                   "player_c_registration_id": c, "player_d_registration_id": d}]})
    assert refused.status_code == 422


# ── Risultati e classifica ────────────────────────────────────

def test_a_win_and_a_draw_in_the_standings(client):
    floor = Pod(client, "cmd-score", 8)
    one, two = floor.tables()
    assert floor.wins(one, 3).status_code == 200
    assert floor.wins(two, 0).status_code == 200
    winner = floor.seats(one)[2]
    shown = floor.tables()
    assert (shown[0]["result"], shown[0]["winner_seat"]) == ("W", 3)
    assert (shown[1]["result"], shown[1]["winner_seat"]) == ("D", None)
    points = floor.points()
    assert points[winner] == 5
    assert [points[r] for r in floor.seats(two)] == [1, 1, 1, 1]
    assert [points[r] for r in floor.seats(one) if r != winner] == [0, 0, 0]
    top = floor.standings()[0]
    assert (top["registration_id"], top["record"], top["name"][:9]) == (winner, "1/0/0", "cmd-score")
    assert top["opponent_match_win_percentage"] == 20.0


def test_the_app_of_today_cannot_write_a_two_nil(client):
    """Manderebbe un 2-0 fra i primi due: si rifiuta, dicendo cosa fare."""
    floor = Pod(client, "cmd-old", 4)
    [table] = floor.tables()
    for path, who in (("result", floor.org), ("player-result", floor.who(floor.seats(table)[0]))):
        refused = client.patch(f"{floor.url}/pairings/{table['id']}/{path}", headers=who,
                               json={"match_wins_a": 2, "match_wins_b": 0, "draws": 0})
        assert refused.status_code == 409 and "aggiorna" in refused.json()["detail"].lower()
    assert floor.tables()[0]["result"] == ""


def test_a_seat_that_is_not_there(client):
    three = Pod(client, "cmd-seat", 3)
    assert three.wins(three.tables()[0], 4).status_code == 422
    assert three.wins(three.tables()[0], 5).status_code == 422
    two = Floor(client, "cmd-seat2", 2)
    [table] = two.rounds()[-1]["pairings"]
    url = f"{two.url}/pairings/{table['id']}/result"
    assert client.patch(url, headers=two.org, json={"winner_seat": 1}).status_code == 422
    assert client.patch(url, headers=two.org, json={}).status_code == 422
    assert client.patch(url, headers=two.org, json={"match_wins_a": 2}).status_code == 422


def test_one_player_reports_and_another_confirms(client):
    floor = Pod(client, "cmd-report", 4)
    [table] = floor.tables()
    a, b, c, d = (floor.who(r) for r in floor.seats(table))
    assert floor.wins(table, 2, a, "player-result").status_code == 200
    seen = client.get(f"{floor.url}/my-pairings", headers=d).json()[0]["pairings"][0]
    assert (seen["report_status"], seen["report_winner_seat"], seen["report_score"]) == ("pending", 2, "")
    base = f"{floor.url}/pairings/{table['id']}/player-result"
    assert client.post(f"{base}/confirm", headers=a).status_code == 409
    assert floor.wins(table, 1, c, "player-result").status_code == 409, "ce n'è già uno da confermare"
    assert client.post(f"{base}/reject", headers=c, json={"note": "no"}).status_code == 200
    assert floor.tables()[0]["result"] == ""
    assert floor.wins(table, 0, a, "player-result").status_code == 200
    assert client.post(f"{base}/confirm", headers=d).status_code == 200
    assert set(floor.points().values()) == {1}


# ── Sconfitta a tavolino ──────────────────────────────────────

def _penalty(floor, registration_id, kind="match_loss"):
    done = floor.client.post(f"{floor.url}/penalties", headers=floor.org,
                             json={"registration_id": registration_id, "kind": kind, "note": ""})
    assert done.status_code == 201, done.text


def test_a_match_loss_takes_out_one_player_only(client):
    floor = Pod(client, "cmd-loss", 4)
    [table] = floor.tables()
    a, b, c, d = floor.seats(table)
    assert floor.wins(table, 2, floor.who(a), "player-result").status_code == 200
    _penalty(floor, b)
    shown = floor.tables()[0]
    assert (shown["result"], shown["lost_seats"], shown["report_status"]) == ("", [2], "")
    assert floor.wins(table, 2, floor.who(a), "player-result").status_code == 422, "chi ha perso non può vincere"
    assert floor.wins(table, 0).status_code == 200
    assert floor.points() == {a: 1, b: 0, c: 1, d: 1}


def test_the_last_one_left_wins(client):
    floor = Pod(client, "cmd-last", 3)
    [table] = floor.tables()
    a, b, c = floor.seats(table)
    late = client.post(f"{floor.url}/pairings/{table['id']}/tardiness", headers=floor.org,
                       json={"registration_id": a, "drop": True})
    assert late.status_code == 200, late.text
    assert floor.tables()[0]["result"] == ""
    _penalty(floor, c, "disqualification")
    shown = floor.tables()[0]
    assert (shown["result"], shown["winner_seat"]) == ("W", 2)
    assert floor.points() == {a: 0, b: 5, c: 0}


def _restore(floor, pairing, registration_id, who=None):
    return floor.client.delete(f"{floor.url}/pairings/{pairing['id']}/lost-seats/{registration_id}",
                               headers=who or floor.org)


def test_a_match_loss_given_by_mistake_is_taken_back(client):
    floor = Pod(client, "cmd-undo", 3)
    [table] = floor.tables()
    a, b, c = floor.seats(table)
    _penalty(floor, a)
    assert _restore(floor, table, a, floor.who(b)).status_code == 404
    assert _restore(floor, table, b).status_code == 409, "non ha nessuna sconfitta"
    assert _restore(floor, table, a).status_code == 200
    assert floor.tables()[0]["lost_seats"] == []
    # Con due sconfitte il terzo ha già vinto: tolta una, si torna a giocare.
    _penalty(floor, a)
    _penalty(floor, b)
    assert floor.tables()[0]["winner_seat"] == 3
    assert _restore(floor, table, b).status_code == 200
    [again] = floor.tables()
    assert (again["result"], again["winner_seat"], again["lost_seats"]) == ("", None, [1])
    # Dopo una patta: la sua sconfitta diventa patta.
    floor.wins(table, 0)
    assert floor.points() == {a: 0, b: 1, c: 1}
    assert _restore(floor, table, a).status_code == 200
    assert floor.points() == {a: 1, b: 1, c: 1}
    audit = client.get(f"{floor.url}/audit", headers=floor.org).json()
    assert [row["action"] for row in audit].count("match_loss_withdrawn") == 3


def test_the_site_knows_whether_tables_of_four_are_on(client, monkeypatch):
    assert client.get("/api/games").json()[0]["tables_of_four"] is True
    monkeypatch.setattr(get_settings(), "commander_tables_enabled", False)
    assert client.get("/api/games").json()[0]["tables_of_four"] is False


def test_the_round_is_not_redone_after_a_match_loss(client):
    floor = Pod(client, "cmd-noredo", 8)
    _penalty(floor, floor.regs[0])
    assert client.post(f"{floor.url}/rounds/regenerate", headers=floor.org, json={}).status_code == 409


# ── Correzioni ────────────────────────────────────────────────

def test_a_corrected_table_marks_the_round_after(client):
    floor = Pod(client, "cmd-fix", 8)
    [table, _] = floor.all_win()
    floor.generate()
    assert floor.wins(table, 1, path="correct").status_code == 200
    assert floor.rounds()[-1]["outdated"] is False, "lo stesso vincitore non cambia niente"
    assert floor.wins(table, 4, path="correct").status_code == 200
    assert floor.rounds()[-1]["outdated"] is True, "è sempre una vittoria, ma di un altro"
    assert floor.points()[floor.seats(table)[3]] == 5
    log = client.get(f"{floor.url}/audit", headers=floor.org).json()
    assert any(row["action"] == "correct_result" and "vince cmd-fix" in row["detail"] for row in log)


# ── La finale ─────────────────────────────────────────────────

def _to_the_final(client, prefix, players, cut):
    floor = Pod(client, prefix, players, structure="swiss_topcut", swiss_rounds=1, top_cut_size=cut)
    floor.all_win()
    seeds = [row["registration_id"] for row in floor.standings()]
    floor.generate()
    return floor, seeds


def test_the_first_four_play_the_final(client):
    floor, seeds = _to_the_final(client, "cmd-final", 8, 4)
    [final] = floor.tables()
    assert floor.rounds()[-1]["phase"] == "topcut"
    assert floor.seats(final) == seeds[:4], "comincia chi è messo meglio"
    assert floor.wins(final, 3).status_code == 200
    order = [row["registration_id"] for row in floor.standings()]
    assert order == [seeds[2], seeds[0], seeds[1], seeds[3], *seeds[4:]]
    [match] = client.get(f"{floor.url}/public-bracket").json()
    assert len(match["players"]) == 4 and match["winner"] == match["players"][2]
    assert client.post(f"{floor.url}/rounds", headers=floor.org).status_code == 409, "il tabellone è completo"


def test_a_drawn_final_goes_to_the_best_seed(client):
    floor, seeds = _to_the_final(client, "cmd-drawn", 8, 4)
    [final] = floor.tables()
    _penalty(floor, seeds[0])
    assert floor.wins(final, 0).status_code == 200
    assert floor.standings()[0]["registration_id"] == seeds[1], "il primo ha perso a tavolino"
    assert (floor.tables()[0]["result"], floor.tables()[0]["winner_seat"]) == ("W", 2)


def test_the_top_sixteen_is_four_tables_and_a_final(client):
    floor, seeds = _to_the_final(client, "cmd-top", 13, 16)
    semis = floor.tables()
    assert [floor.seats(p) for p in semis] == [
        [seeds[i] for i in table if i < 13] for table in ((0, 7, 8, 15), (1, 6, 9, 14), (2, 5, 10, 13), (3, 4, 11, 12))]
    for pairing, seat in zip(semis, (2, 1, 1, 3), strict=True):
        assert floor.wins(pairing, seat).status_code == 200
    floor.generate()
    [final] = floor.tables()
    assert floor.seats(final) == sorted((seeds[7], seeds[1], seeds[2], seeds[11]), key=seeds.index)
    # Una semifinale corretta: la finale ha la persona sbagliata, e rifarla la mette a posto.
    assert floor.wins(semis[0], 1, path="correct").status_code == 200
    assert floor.rounds()[-1]["outdated"] is True
    redone = client.post(f"{floor.url}/rounds/regenerate", headers=floor.org, json={})
    assert redone.status_code == 200, redone.text
    assert floor.seats(floor.tables()[0])[0] == seeds[0]


# ── Chi legge i risultati da fuori ────────────────────────────

def test_the_screen_and_the_spreadsheet(client):
    floor = Pod(client, "cmd-out", 5)
    [table] = floor.all_win(2)
    names = [seat["name"] for seat in table["seats"]]
    shown = client.get(f"{floor.url}/public-display").json()["pairings"]
    assert shown[0]["players"] == names and shown[0]["winner_seat"] == 2
    text = client.get(f"{floor.url}/export.csv", headers=floor.org).text
    rows = list(csv.reader(io.StringIO(text.split("## Risultati")[1])))[1:]
    assert rows[0] == ["Round", "Tavolo", "Posto 1", "Posto 2", "Posto 3", "Posto 4", "Vincitore"]
    assert rows[1] == ["1", "1", *names, names[1]]
    assert rows[2][3:] == ["BYE", "", "", rows[2][2]]
    card = client.get(f"{floor.url}/player-card/{floor.seats(table)[3]}", headers=floor.org).json()
    assert [seat["name"] for seat in card["pairings"][0]["seats"]] == names


def test_the_handles_of_an_online_table(client, db_session):
    floor = Pod(client, "cmd-online", 4, is_online=True, online_platform="mtgo")
    for reg in db_session.scalars(sa.select(Registration).where(Registration.tournament_id == floor.id)):
        reg.game_handle = f"nick{reg.id}"
    db_session.commit()
    [mine] = client.get(f"{floor.url}/my-pairings", headers=floor.players[0]).json()[0]["pairings"]
    assert [s["handle"] for s in mine["seats"]] == [f"nick{r}" for r in floor.seats(mine)]
    assert {s["handle"] for s in floor.tables()[0]["seats"]} == {""}, "solo a chi ci gioca"


def test_a_circuit_counts_every_seat(client, db_session):
    floor = Pod(client, "cmd-circuit", 8)
    one, two = floor.tables()
    floor.wins(one, 4)
    floor.wins(two, 0)
    tournament = db_session.get(Tournament, floor.id)
    season = Season(name="Circuito", slug="cmd-circuit", organizer_id=tournament.organizer_id,
                    points_win=3, points_draw=1, points_champion_bonus=10)
    db_session.add(season)
    db_session.flush()
    tournament.season_id = season.id
    db_session.commit()
    assert client.post(f"{floor.url}/close", headers=floor.org).status_code == 200
    rows = client.get(f"/api/seasons/{season.id}/leaderboard").json()
    assert sorted((r["wins"], r["draws"], r["losses"]) for r in rows) == [(0, 0, 1)] * 3 + [(0, 1, 0)] * 4 + [(1, 0, 0)]
    assert [r["titles"] for r in rows] == [1] + [0] * 7


def test_a_table_of_two_is_written_as_before(client, db_session):
    floor = Floor(client, "cmd-same", 4)
    floor.play((2, 1), (1, 2))
    [first, second] = db_session.scalars(
        sa.select(Pairing).join(Round).where(Round.tournament_id == int(floor.url.rsplit("/", 1)[1]))
        .order_by(Pairing.table_number))
    assert [(p.result, p.winner_seat, p.lost_seats) for p in (first, second)] == [("A", None, ""), ("B", None, "")]
    assert floor.rounds()[-1]["pairings"][0]["seats"] == []
