"""
test_top_cut.py — Tornei interi: Top cut, eliminazione diretta, ritirati.

Le regole pure stanno in test_bracket.py, test_swiss.py e test_standings.py: qui
si controlla che il torneo le usi davvero, dalle iscrizioni alla classifica finale.
"""
from datetime import timedelta

import pytest

from backend.app.core.clock import local_today


def _user(client, email, role="player"):
    client.post("/api/auth/register", json={
        "email": email, "display_name": email.split("@")[0],
        "password": "supersecret123", "role": role,
    })
    login = client.post("/api/auth/login", json={"email": email, "password": "supersecret123"})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _tournament(client, prefix, players, **extra):
    """Un torneo avviato. Ritorna id, organizzatore, iscrizioni e primo turno."""
    org = _user(client, f"{prefix}-org@example.com", role="organizer")
    created = client.post("/api/tournaments", headers=org, json={
        "name": "Sabato", "format": "Modern",
        "starts_on": str(local_today() + timedelta(days=2)), "start_time": "20:00",
        "capacity": 64, "entry_fee_cents": 0, "currency": "EUR", "status": "published",
        "pay_at_event": True, "decklist_required": False,
        "standings_public": True, "pairings_public": True, **extra,
    })
    assert created.status_code == 201, created.text
    tid = created.json()["id"]
    regs = []
    for i in range(players):
        walk_in = client.post(f"/api/tournaments/{tid}/walk-in", headers=org, json={
            "email": f"{prefix}-p{i}@example.com", "display_name": f"P{i}", "mark_paid": True})
        assert walk_in.status_code == 201, walk_in.text
        regs.append(walk_in.json()["id"])
    return tid, org, regs


def _start(client, tid, org):
    started = client.post(f"/api/tournaments/{tid}/start", headers=org)
    assert started.status_code == 200, started.text
    return started.json()


def _next(client, tid, org, **params):
    return client.post(f"/api/tournaments/{tid}/rounds", headers=org, params=params)


def _win(client, tid, org, pairing, winner_is_a=True):
    score = {"match_wins_a": 2, "match_wins_b": 0} if winner_is_a else {"match_wins_a": 0, "match_wins_b": 2}
    result = client.patch(f"/api/tournaments/{tid}/pairings/{pairing['id']}/result", headers=org,
                          json={**score, "draws": 0})
    assert result.status_code == 200, result.text


def _play(client, tid, org, round_, winner=lambda a, b: True):
    """Un turno: `winner(a, b)` dice se vince A."""
    for p in round_["pairings"]:
        if p["player_b"]:
            _win(client, tid, org, p, winner(p["player_a_registration_id"], p["player_b_registration_id"]))


def _standings(client, tid, org):
    return client.get(f"/api/tournaments/{tid}/standings", headers=org).json()


def _drop(client, tid, org, reg_id):
    dropped = client.patch(f"/api/tournaments/{tid}/registrations/{reg_id}/drop?dropped=true", headers=org)
    assert dropped.status_code == 200, dropped.text


def _matches(round_):
    return [{p["player_a_registration_id"], p["player_b_registration_id"]}
            for p in sorted(round_["pairings"], key=lambda p: p["table_number"])]


def _swiss(client, tid, org, rounds):
    """La svizzera: vince sempre l'iscrizione con il numero più basso."""
    round_ = _start(client, tid, org)
    for number in range(rounds):
        if number:
            created = _next(client, tid, org)
            assert created.status_code == 200, created.text
            round_ = created.json()
        _play(client, tid, org, round_, lambda a, b: a < b)
    return [row["registration_id"] for row in _standings(client, tid, org)]


# ── La classifica finale ──────────────────────────────────────


def test_the_winner_of_the_top_cut_is_first_in_the_final_standings(client):
    tid, org, regs = _tournament(client, "cut", 8, structure="swiss_topcut", top_cut_size=4, swiss_rounds=3, invites=1)
    order = _swiss(client, tid, org, 3)
    first, second, third, fourth = order[:4]
    swiss_points = {row["registration_id"]: row["points"] for row in _standings(client, tid, org)}

    semis = _next(client, tid, org).json()
    assert semis["phase"] == "topcut"
    assert _matches(semis) == [{first, fourth}, {second, third}]
    # Vincono il quarto e il secondo; poi il quarto vince la finale.
    _play(client, tid, org, semis, lambda a, b: {a: True, b: False}[a] if a in (fourth, second) else False)
    final = _next(client, tid, org).json()
    assert _matches(final) == [{fourth, second}]
    _play(client, tid, org, final, lambda a, b: a == fourth)
    over = client.post(f"/api/tournaments/{tid}/close", headers=org)
    assert over.status_code == 200, over.text

    rows = _standings(client, tid, org)
    assert [r["registration_id"] for r in rows[:2]] == [fourth, second]
    assert [r["registration_id"] for r in rows[2:4]] == [first, third]     # come in svizzera
    assert [r["registration_id"] for r in rows[4:]] == order[4:]
    assert [r["position"] for r in rows] == list(range(1, 9))
    # I punti restano quelli della svizzera; vittorie e sconfitte contano tutto.
    assert {r["registration_id"]: r["points"] for r in rows} == swiss_points
    assert sum(int(r["record"].split("/")[0]) for r in rows) == 12 + 3
    public = client.get(f"/api/tournaments/{tid}/public-results").json()["standings"]
    assert [r["registration_id"] for r in public] == [r["registration_id"] for r in rows]


def test_a_dropped_player_leaves_the_place_in_the_cut(client):
    tid, org, regs = _tournament(client, "cutdrop", 8, structure="swiss_topcut", top_cut_size=4, swiss_rounds=3)
    order = _swiss(client, tid, org, 3)
    _drop(client, tid, org, order[1])
    semis = _next(client, tid, org).json()
    assert _matches(semis) == [{order[0], order[4]}, {order[2], order[3]}]


def test_a_disqualified_player_leaves_the_place_in_the_cut(client):
    """Squalificato a svizzera finita: il primo in classifica giocava la Top 4."""
    tid, org, regs = _tournament(client, "cutdq", 8, structure="swiss_topcut", top_cut_size=4, swiss_rounds=3)
    order = _swiss(client, tid, org, 3)
    given = client.post(f"/api/tournaments/{tid}/penalties", headers=org,
                        json={"registration_id": order[0], "kind": "disqualification"})
    assert given.status_code == 201, given.text
    semis = _next(client, tid, org).json()
    assert _matches(semis) == [{order[1], order[4]}, {order[2], order[3]}]


def test_the_top_eight_bracket(client):
    tid, org, regs = _tournament(client, "cut8", 9, structure="swiss_topcut", top_cut_size=8, swiss_rounds=2)
    order = _swiss(client, tid, org, 2)
    quarters = _next(client, tid, org).json()
    seed = {rid: i for i, rid in enumerate(order, start=1)}
    assert _matches(quarters) == [{order[0], order[7]}, {order[3], order[4]}, {order[1], order[6]}, {order[2], order[5]}]
    _play(client, tid, org, quarters, lambda a, b: seed[a] < seed[b])
    semis = _next(client, tid, org).json()
    assert _matches(semis) == [{order[0], order[3]}, {order[1], order[2]}]
    _play(client, tid, org, semis, lambda a, b: seed[a] < seed[b])
    assert _matches(_next(client, tid, org).json()) == [{order[0], order[1]}]


def test_a_fixed_table_does_not_change_the_bracket(client):
    tid, org, regs = _tournament(client, "cutfix", 8, structure="swiss_topcut", top_cut_size=8, swiss_rounds=1)
    order = _swiss(client, tid, org, 1)
    fixed = client.put(f"/api/tournaments/{tid}/registrations/{order[0]}/fixed-table", headers=org, json={"table": 20})
    assert fixed.status_code == 200, fixed.text
    quarters = _next(client, tid, org).json()
    seed = {rid: i for i, rid in enumerate(order, start=1)}
    _play(client, tid, org, quarters, lambda a, b: seed[a] < seed[b])
    semis = _next(client, tid, org).json()
    assert {frozenset(m) for m in _matches(semis)} == {
        frozenset((order[0], order[3])), frozenset((order[1], order[2]))}
    bracket = client.get(f"/api/tournaments/{tid}/bracket", headers=org).json()
    assert [m["pairing_id"] for m in bracket[:1]] == [
        next(p["id"] for p in quarters["pairings"] if p["table_number"] == 20)]


# ── L'eliminazione diretta ────────────────────────────────────


@pytest.mark.parametrize("players", [3, 5, 6, 7, 8])
def test_single_elimination_has_byes_only_in_the_first_round(client, players):
    tid, org, regs = _tournament(client, f"elim{players}", players, structure="single_elimination")
    round_ = _start(client, tid, org)
    size = 4 if players <= 4 else 8
    assert sum(p["player_b"] is None for p in round_["pairings"]) == size - players
    while True:
        _play(client, tid, org, round_, lambda a, b: a < b)
        created = _next(client, tid, org)
        if created.status_code != 200:
            break
        round_ = created.json()
        assert all(p["player_b"] for p in round_["pairings"])
    assert "tabellone è completo" in created.json()["detail"]
    final = round_["pairings"][0]
    rows = _standings(client, tid, org)
    assert [r["registration_id"] for r in rows[:2]] == sorted(
        (final["player_a_registration_id"], final["player_b_registration_id"]))


def test_the_players_with_a_match_sit_at_the_first_tables(client):
    tid, org, regs = _tournament(client, "elimtab", 5, structure="single_elimination")
    round_ = _start(client, tid, org)
    tables = {p["table_number"]: p["player_b"] is None for p in round_["pairings"]}
    assert tables == {1: False, 2: True, 3: True, 4: True}


def test_the_winner_is_first_whatever_the_order_of_registration(client):
    tid, org, regs = _tournament(client, "elimlast", 4, structure="single_elimination")
    round_ = _start(client, tid, org)
    _play(client, tid, org, round_, lambda a, b: a > b)
    _play(client, tid, org, _next(client, tid, org).json(), lambda a, b: a > b)
    assert _standings(client, tid, org)[0]["registration_id"] == max(regs)


# ── I turni previsti ──────────────────────────────────────────


def test_a_drop_does_not_shorten_the_tournament(client):
    tid, org, regs = _tournament(client, "nine", 9)
    order = _swiss(client, tid, org, 3)
    _drop(client, tid, org, order[-1])
    fourth = _next(client, tid, org)
    assert fourth.status_code == 200, fourth.text
    _play(client, tid, org, fourth.json(), lambda a, b: a < b)
    extra = _next(client, tid, org)
    assert extra.status_code == 409
    assert "i 4 turni svizzeri previsti per 9 giocatori" in extra.json()["detail"]


def test_a_drop_does_not_bring_the_top_cut_forward(client):
    tid, org, regs = _tournament(client, "ninecut", 9, structure="swiss_topcut", top_cut_size=4)
    order = _swiss(client, tid, org, 3)
    _drop(client, tid, org, order[-1])
    assert _next(client, tid, org).json()["phase"] == "swiss"


# ── Gli abbinamenti ───────────────────────────────────────────


@pytest.mark.parametrize("players", [6, 7])
def test_no_rematch_that_could_be_avoided(client, players):
    tid, org, regs = _tournament(client, f"rematch{players}", players)
    seen, byes = set(), []
    round_ = _start(client, tid, org)
    for number in range(3):
        if number:
            round_ = _next(client, tid, org).json()
        for p in round_["pairings"]:
            if not p["player_b"]:
                byes.append(p["player_a_registration_id"])
                continue
            pair = frozenset((p["player_a_registration_id"], p["player_b_registration_id"]))
            assert pair not in seen
            seen.add(pair)
        _play(client, tid, org, round_, lambda a, b: a < b)
    assert len(set(byes)) == len(byes)


def test_the_preview_is_the_round_that_gets_created(client):
    tid, org, regs = _tournament(client, "preview", 8)
    _play(client, tid, org, _start(client, tid, org))
    preview = client.get(f"/api/tournaments/{tid}/rounds/board", headers=org).json()
    created = _next(client, tid, org).json()
    assert [(p["table_number"], p["player_a_registration_id"], p["player_b_registration_id"])
            for p in preview["pairings"]] == [
        (p["table_number"], p["player_a_registration_id"], p["player_b_registration_id"])
        for p in created["pairings"]]


# ── La Top cut automatica: 4 fino a 16 giocatori, 8 da 17 in su ───

def _cut_of(client, prefix, players, **extra):
    """Quanti entrano nella Top cut, dopo un turno di svizzera."""
    tid, org, regs = _tournament(client, prefix, players, structure="swiss_topcut", swiss_rounds=1, **extra)
    for pairing in _start(client, tid, org)["pairings"]:
        if pairing["player_b_registration_id"]:
            _win(client, tid, org, pairing)
    cut = _next(client, tid, org)
    assert cut.status_code == 200, cut.text
    seats = sum(1 + bool(p["player_b_registration_id"]) for p in cut.json()["pairings"])
    return seats, client.get(f"/api/tournaments/{tid}", headers=org).json()


@pytest.mark.parametrize("players, size", [(16, 4), (17, 8)])
def test_the_automatic_top_cut_follows_the_players(client, players, size):
    seats, tournament = _cut_of(client, f"auto{players}", players)
    assert seats == size
    # Chi legge, app compresa, trova sempre un numero vero.
    assert (tournament["top_cut_size"], tournament["top_cut_auto"]) == (size, True)


def test_a_chosen_top_cut_stays_as_chosen(client):
    seats, tournament = _cut_of(client, "chosen", 9, top_cut_size=8)
    assert seats == 8
    assert (tournament["top_cut_size"], tournament["top_cut_auto"]) == (8, False)


def test_who_drops_does_not_make_the_top_cut_smaller(client):
    tid, org, regs = _tournament(client, "autodrop", 17, structure="swiss_topcut", swiss_rounds=1)
    for pairing in _start(client, tid, org)["pairings"]:
        if pairing["player_b_registration_id"]:
            _win(client, tid, org, pairing)
    client.patch(f"/api/tournaments/{tid}/registrations/{regs[0]}/drop?dropped=true", headers=org)
    assert len(_next(client, tid, org).json()["pairings"]) == 4


def test_before_the_start_the_top_cut_is_the_one_of_a_full_event(client):
    org = _user(client, "autocap-org@example.com", role="organizer")
    body = {"name": "Sabato", "format": "Modern", "starts_on": str(local_today() + timedelta(days=2)),
            "entry_fee_cents": 0, "structure": "swiss_topcut"}
    for capacity, size in ((16, 4), (32, 8)):
        made = client.post("/api/tournaments", headers=org, json={**body, "capacity": capacity}).json()
        assert (made["top_cut_size"], made["top_cut_auto"]) == (size, True)
    url = f"/api/tournaments/{made['id']}"
    assert client.patch(url, headers=org, json={"top_cut_size": 16}).json()["top_cut_auto"] is False
    assert client.patch(url, headers=org, json={"top_cut_size": 0}).json()["top_cut_auto"] is True
    assert client.patch(url, headers=org, json={"top_cut_size": 1}).status_code == 422
    assert client.post("/api/tournaments", headers=org, json={**body, "capacity": 8, "top_cut_size": 1}).status_code == 422
