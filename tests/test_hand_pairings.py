"""
test_hand_pairings.py — Gli abbinamenti scritti a mano, per copiare un turno
fatto altrove (EventLink).
"""
from datetime import timedelta

from backend.app.core.clock import local_today


def _user(client, email, role="player"):
    client.post("/api/auth/register", json={
        "email": email, "display_name": email.split("@")[0],
        "password": "supersecret123", "role": role,
    })
    login = client.post("/api/auth/login", json={"email": email, "password": "supersecret123"})
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _tournament(client, prefix, players=4, by_hand=True, **extra):
    org = _user(client, f"{prefix}-org@example.com", role="organizer")
    created = client.post("/api/tournaments", headers=org, json={
        "name": "Copia di EventLink", "format": "Modern",
        "starts_on": str(local_today() + timedelta(days=2)), "start_time": "20:00",
        "capacity": 16, "entry_fee_cents": 0, "currency": "EUR", "status": "published",
        "pay_at_event": True, "decklist_required": False, **extra,
    })
    assert created.status_code == 201, created.text
    tid = created.json()["id"]
    regs, headers = [], []
    for i in range(players):
        player = _user(client, f"{prefix}-p{i}@example.com")
        reg = client.post(f"/api/tournaments/{tid}/registrations", headers=player,
                          json={"wizards_account": ""}).json()
        client.post(f"/api/tournaments/{tid}/registrations/{reg['id']}/mark-paid", headers=org)
        regs.append(reg["id"])
        headers.append(player)
    started = client.post(f"/api/tournaments/{tid}/start{'?by_hand=true' if by_hand else ''}", headers=org)
    assert started.status_code == 200, started.text
    return tid, org, regs, headers, started.json()


def _table(number, a, b=None):
    return {"table_number": number, "player_a_registration_id": a, "player_b_registration_id": b}


def _create(client, tid, org, number, *tables, force=False):
    return client.post(f"/api/tournaments/{tid}/rounds/by-hand{'?force=true' if force else ''}", headers=org,
                       json={"number": number, "pairings": list(tables)})


def _replace(client, tid, org, round_, *tables):
    return client.put(f"/api/tournaments/{tid}/rounds/{round_['id']}/pairings", headers=org,
                      json={"number": round_["number"], "pairings": list(tables)})


def _pairs(round_):
    return {(p["table_number"], p["player_a_registration_id"], p["player_b_registration_id"])
            for p in round_["pairings"]}


def _result(client, tid, org, pairing):
    saved = client.patch(f"/api/tournaments/{tid}/pairings/{pairing['id']}/result", headers=org,
                         json={"match_wins_a": 2, "match_wins_b": 0})
    assert saved.status_code == 200, saved.text


def _bells(client, headers):
    """Gli avvisi "abbinamenti pronti" nella campanella."""
    inbox = client.get("/api/notifications", headers=headers).json()
    items = inbox["items"] if isinstance(inbox, dict) else inbox
    return [n for n in items if n["kind"] == "pairings"]


def test_a_tournament_started_by_hand_has_no_round_until_it_is_written(client):
    tid, org, regs, players, started = _tournament(client, "hp-start")
    assert started is None
    assert client.get(f"/api/tournaments/{tid}", headers=org).json()["status"] == "running"
    assert client.get(f"/api/tournaments/{tid}/rounds", headers=org).json() == []

    board = client.get(f"/api/tournaments/{tid}/rounds/board", headers=org).json()
    assert board["number"] == 1 and board["round_id"] is None
    assert {p["registration_id"] for p in board["players"]} == set(regs)
    assert len(board["pairings"]) == 2
    # Guardare la proposta non salva niente e non avvisa nessuno.
    assert client.get(f"/api/tournaments/{tid}/rounds", headers=org).json() == []
    assert _bells(client, players[0]) == []

    a, b, c, d = regs
    saved = _create(client, tid, org, 1, _table(7, a, c), _table(3, b, d))
    assert saved.status_code == 200, saved.text
    assert _pairs(saved.json()) == {(7, a, c), (3, b, d)}
    assert len(_bells(client, players[0])) == 1
    audit = client.get(f"/api/tournaments/{tid}/audit", headers=org).json()
    assert any(x["action"] == "manual_pairings" for x in audit)


def test_without_by_hand_the_start_still_pairs_the_first_round(client):
    _, _, _, _, started = _tournament(client, "hp-auto", by_hand=False)
    assert started["number"] == 1 and len(started["pairings"]) == 2


def test_a_bye_by_hand_is_already_won(client):
    tid, org, (a, b, c), _, _ = _tournament(client, "hp-bye", players=3)
    round_ = _create(client, tid, org, 1, _table(1, a, b), _table(2, c)).json()
    bye = next(p for p in round_["pairings"] if p["player_b_registration_id"] is None)
    assert bye["player_a_registration_id"] == c and bye["result"] == "A" and bye["match_wins_a"] == 2


def test_everyone_plays_once(client):
    tid, org, (a, b, c, d), _, _ = _tournament(client, "hp-rules")
    missing = _create(client, tid, org, 1, _table(1, a, b), _table(2, c))
    assert missing.status_code == 422 and "hp-rules-p3" in missing.json()["detail"]
    assert _create(client, tid, org, 1, _table(1, a, b), _table(2, a, c), _table(3, d)).status_code == 422
    assert _create(client, tid, org, 1, _table(1, a, a), _table(2, b, c), _table(3, d)).status_code == 422
    assert _create(client, tid, org, 1, _table(1, a, b), _table(1, c, d)).status_code == 422
    assert _create(client, tid, org, 1, _table(1, a, b), _table(2, c, 999999), _table(3, d)).status_code == 422
    assert client.get(f"/api/tournaments/{tid}/rounds", headers=org).json() == []


def test_the_next_round_waits_for_the_results_and_is_created_once(client):
    tid, org, (a, b, c, d), _, _ = _tournament(client, "hp-next")
    first = _create(client, tid, org, 1, _table(1, a, b), _table(2, c, d)).json()
    again = _create(client, tid, org, 1, _table(1, a, b), _table(2, c, d))
    assert again.status_code == 409 and "già stato creato" in again.json()["detail"]
    assert _create(client, tid, org, 2, _table(1, a, c), _table(2, b, d)).status_code == 409
    assert client.get(f"/api/tournaments/{tid}/rounds/board", headers=org).status_code == 409
    for p in first["pairings"]:
        _result(client, tid, org, p)
    # Una rivincita si può: decide chi scrive il turno.
    second = _create(client, tid, org, 2, _table(1, a, b), _table(2, c, d))
    assert second.status_code == 200 and second.json()["number"] == 2
    standings = client.get(f"/api/tournaments/{tid}/standings", headers=org).json()
    assert {s["registration_id"] for s in standings[:2]} == {a, c}

    for p in second.json()["pairings"]:
        _result(client, tid, org, p)
    extra = _create(client, tid, org, 3, _table(1, a, d), _table(2, b, c))
    assert extra.status_code == 409 and "EXTRA_SWISS_ROUND" in extra.json()["detail"]
    assert _create(client, tid, org, 3, _table(1, a, d), _table(2, b, c), force=True).status_code == 200


def test_two_players_swap_tables_in_the_current_round(client):
    tid, org, regs, players, round_ = _tournament(client, "hp-swap", players=6, by_hand=False)
    by_table = sorted(round_["pairings"], key=lambda p: p["table_number"])
    (a, b), (c, d), (e, f) = [(p["player_a_registration_id"], p["player_b_registration_id"]) for p in by_table]
    # Il terzo tavolo resta com'è, col judge che lo segue.
    judge = client.get("/api/auth/me", headers=org).json()["id"]
    assert client.patch(f"/api/tournaments/{tid}/pairings/{by_table[2]['id']}/assign", headers=org,
                        json={"user_id": judge}).status_code == 200
    before = {r: len(_bells(client, players[i])) for i, r in enumerate(regs)}

    saved = _replace(client, tid, org, round_, _table(1, a, d), _table(2, c, b), _table(3, f, e))
    assert saved.status_code == 200, saved.text
    tables = {p["table_number"]: p for p in saved.json()["pairings"]}
    assert len(tables) == 3
    assert {tables[1]["player_a_registration_id"], tables[1]["player_b_registration_id"]} == {a, d}
    assert {tables[2]["player_a_registration_id"], tables[2]["player_b_registration_id"]} == {b, c}
    assert tables[3]["id"] == by_table[2]["id"] and tables[3]["assigned_judge_id"] == judge

    # L'avviso va solo a chi ha cambiato tavolo o avversario.
    got = {r: len(_bells(client, players[i])) - before[r] for i, r in enumerate(regs)}
    assert got == {a: 1, b: 1, c: 1, d: 1, e: 0, f: 0}


def test_table_numbers_can_be_swapped(client):
    tid, org, _, _, round_ = _tournament(client, "hp-tables", by_hand=False)
    first, second = sorted(round_["pairings"], key=lambda p: p["table_number"])
    saved = _replace(client, tid, org, round_,
                     _table(2, first["player_a_registration_id"], first["player_b_registration_id"]),
                     _table(1, second["player_a_registration_id"], second["player_b_registration_id"]))
    assert saved.status_code == 200
    assert {p["id"]: p["table_number"] for p in saved.json()["pairings"]} == {first["id"]: 2, second["id"]: 1}


def test_a_bye_can_be_undone(client):
    tid, org, (a, b, c), _, _ = _tournament(client, "hp-unbye", players=3)
    round_ = _create(client, tid, org, 1, _table(1, a, b), _table(2, c)).json()
    saved = _replace(client, tid, org, round_, _table(1, a, c), _table(2, b))
    assert saved.status_code == 200, saved.text
    assert _pairs(saved.json()) == {(1, a, c), (2, b, None)}
    played = next(p for p in saved.json()["pairings"] if p["player_b_registration_id"])
    assert played["result"] == "" and played["match_wins_a"] == 0


def test_who_dropped_leaves_the_board(client):
    tid, org, (a, b, c, d), players, _ = _tournament(client, "hp-drop")
    round_ = _create(client, tid, org, 1, _table(1, a, b), _table(2, c, d)).json()
    dropped = client.patch(f"/api/tournaments/{tid}/registrations/{d}/drop?dropped=true", headers=org)
    assert dropped.status_code == 200, dropped.text
    board = client.get(f"/api/tournaments/{tid}/rounds/board?round_id={round_['id']}", headers=org).json()
    assert {p["registration_id"] for p in board["players"]} == {a, b, c}
    empty = {"player_c_registration_id": None, "player_d_registration_id": None}
    assert board["pairings"] == [_table(1, a, b) | empty, _table(2, c) | empty]
    saved = _replace(client, tid, org, round_, _table(1, a, b), _table(2, c))
    assert saved.status_code == 200 and _pairs(saved.json()) == {(1, a, b), (2, c, None)}


def test_a_round_with_a_result_is_locked(client):
    tid, org, (a, b, c, d), players, _ = _tournament(client, "hp-locked")
    round_ = _create(client, tid, org, 1, _table(1, a, b), _table(2, c, d)).json()
    first = next(p for p in round_["pairings"] if p["table_number"] == 1)
    reported = client.patch(f"/api/tournaments/{tid}/pairings/{first['id']}/player-result", headers=players[0],
                            json={"match_wins_a": 2, "match_wins_b": 1})
    assert reported.status_code == 200, reported.text
    waiting = _replace(client, tid, org, round_, _table(1, a, c), _table(2, b, d))
    assert waiting.status_code == 409 and "da confermare" in waiting.json()["detail"]
    client.post(f"/api/tournaments/{tid}/pairings/{first['id']}/player-result/reject", headers=players[1],
                json={"note": "no"})
    # Rifiutato il risultato, il turno si può riscrivere.
    round_ = _replace(client, tid, org, round_, _table(1, a, c), _table(2, b, d)).json()
    _result(client, tid, org, round_["pairings"][0])
    assert _replace(client, tid, org, round_, _table(1, a, b), _table(2, c, d)).status_code == 409


def test_the_bracket_keeps_its_players(client):
    tid, org, (a, b, c, d), _, _ = _tournament(client, "hp-bracket", structure="single_elimination")
    semis = _create(client, tid, org, 1, _table(1, a, b), _table(2, c, d))
    assert semis.status_code == 200, semis.text
    for p in semis.json()["pairings"]:
        _result(client, tid, org, p)
    assert _create(client, tid, org, 2, _table(1, a, c), _table(2, b, d)).status_code == 422
    final = _create(client, tid, org, 2, _table(1, c, a))
    assert final.status_code == 200 and final.json()["phase"] == "elimination"
    _result(client, tid, org, final.json()["pairings"][0])
    over = client.get(f"/api/tournaments/{tid}/rounds/board", headers=org)
    assert over.status_code == 409
    # Guardare non chiude il torneo.
    assert client.get(f"/api/tournaments/{tid}", headers=org).json()["status"] == "running"


def test_only_who_runs_the_rounds_writes_them(client):
    tid, org, (a, b, c, d), players, _ = _tournament(client, "hp-perm")
    tables = (_table(1, a, b), _table(2, c, d))
    for headers in (players[0], _user(client, "hp-perm-other@example.com", role="organizer")):
        assert _create(client, tid, headers, 1, *tables).status_code == 404
        assert client.get(f"/api/tournaments/{tid}/rounds/board", headers=headers).status_code == 404
    head = _user(client, "hp-perm-head@example.com")
    client.post(f"/api/tournaments/{tid}/staff", headers=org,
                json={"email": "hp-perm-head@example.com", "role": "head_judge"})
    saved = _create(client, tid, head, 1, *tables)
    assert saved.status_code == 200, saved.text
    assert _replace(client, tid, players[0], saved.json(), *tables).status_code == 404


def test_not_before_the_start_and_not_after_the_end(client):
    org = _user(client, "hp-early-org@example.com", role="organizer")
    tid = client.post("/api/tournaments", headers=org, json={
        "name": "Non ancora", "format": "Modern", "starts_on": str(local_today() + timedelta(days=2)),
        "capacity": 8, "entry_fee_cents": 0, "currency": "EUR", "status": "published",
        "pay_at_event": True, "decklist_required": False,
    }).json()["id"]
    assert client.get(f"/api/tournaments/{tid}/rounds/board", headers=org).status_code == 409
    closed, org, (a, b, c, d), _, _ = _tournament(client, "hp-late")
    client.post(f"/api/tournaments/{closed}/close", headers=org)
    assert _create(client, closed, org, 1, _table(1, a, b), _table(2, c, d)).status_code == 409
