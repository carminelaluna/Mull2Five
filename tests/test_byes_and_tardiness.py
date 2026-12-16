"""
test_byes_and_tardiness.py — Bye assegnati, bye naturale, sconfitte ai ritardatari.
"""
from datetime import timedelta

from backend.app.core.clock import local_today


def _register_user(client, email, role="player"):
    client.post("/api/auth/register", json={
        "email": email, "display_name": email.split("@")[0],
        "password": "supersecret123", "role": role,
    })
    login = client.post("/api/auth/login", json={"email": email, "password": "supersecret123"})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _tournament(client, org, players, best_of=3, prefix="bye"):
    created = client.post("/api/tournaments", headers=org, json={
        "name": "Modern del giovedì", "format": "Modern", "best_of": best_of,
        "starts_on": str(local_today() + timedelta(days=2)), "start_time": "20:00",
        "capacity": 16, "entry_fee_cents": 0, "currency": "EUR", "status": "published",
        "pay_at_event": True, "decklist_required": False,
    })
    assert created.status_code == 201, created.text
    tid = created.json()["id"]
    regs = {}
    for i in range(players):
        email = f"{prefix}{tid}-p{i}@example.com"
        player = _register_user(client, email)
        reg = client.post(f"/api/tournaments/{tid}/registrations", headers=player, json={"wizards_account": ""}).json()
        assert client.post(f"/api/tournaments/{tid}/registrations/{reg['id']}/mark-paid",
                           headers=org).status_code == 200
        regs[i] = reg["id"]
    return tid, regs


def _byes_of(round_):
    return [p["player_a_registration_id"] for p in round_["pairings"] if not p.get("player_b_registration_id")]


def _finish(client, org, tid, round_):
    for p in round_["pairings"]:
        if p.get("player_b_registration_id"):
            r = client.patch(f"/api/tournaments/{tid}/pairings/{p['id']}/result", headers=org,
                             json={"match_wins_a": 2, "match_wins_b": 0})
            assert r.status_code == 200, r.text


def test_assigned_byes_skip_the_first_rounds(client):
    org = _register_user(client, "bye-org@example.com", role="organizer")
    tid, regs = _tournament(client, org, players=5)
    star = regs[0]
    assigned = client.put(f"/api/tournaments/{tid}/registrations/{star}/byes", headers=org, json={"byes": 2})
    assert assigned.status_code == 200 and assigned.json()["byes"] == 2

    round1 = client.post(f"/api/tournaments/{tid}/start", headers=org).json()
    assert _byes_of(round1) == [star]            # gli altri 4 giocano
    _finish(client, org, tid, round1)
    round2 = client.post(f"/api/tournaments/{tid}/rounds?force=true", headers=org).json()
    assert star in _byes_of(round2)
    _finish(client, org, tid, round2)
    round3 = client.post(f"/api/tournaments/{tid}/rounds?force=true", headers=org).json()
    playing = {p["player_a_registration_id"] for p in round3["pairings"] if p.get("player_b_registration_id")} | {
        p["player_b_registration_id"] for p in round3["pairings"] if p.get("player_b_registration_id")}
    assert star in playing                        # al terzo turno gioca

    # A torneo iniziato i bye non si cambiano più.
    assert client.put(f"/api/tournaments/{tid}/registrations/{regs[1]}/byes", headers=org,
                      json={"byes": 1}).status_code == 409
    audit = client.get(f"/api/tournaments/{tid}/audit", headers=org).json()
    assert any(a["action"] == "byes_assigned" for a in audit)


def test_the_natural_bye_never_goes_twice_to_the_same_player(client):
    org = _register_user(client, "bye-org2@example.com", role="organizer")
    tid, _ = _tournament(client, org, players=3, prefix="nat")
    round1 = client.post(f"/api/tournaments/{tid}/start", headers=org).json()
    first_bye = _byes_of(round1)
    _finish(client, org, tid, round1)
    round2 = client.post(f"/api/tournaments/{tid}/rounds?force=true", headers=org).json()
    second_bye = _byes_of(round2)
    assert len(first_bye) == len(second_bye) == 1
    assert first_bye != second_bye


def _first_table(round_):
    return next(p for p in round_["pairings"] if p.get("player_b_registration_id"))


def test_a_no_show_loses_the_match_and_can_be_dropped(client):
    org = _register_user(client, "late-org@example.com", role="organizer")
    tid, _ = _tournament(client, org, players=2, best_of=1, prefix="late")
    table = _first_table(client.post(f"/api/tournaments/{tid}/start", headers=org).json())
    late = table["player_a_registration_id"]

    after = client.post(f"/api/tournaments/{tid}/pairings/{table['id']}/tardiness", headers=org,
                        json={"registration_id": late, "penalty": "match_loss", "drop": True})
    assert after.status_code == 200, after.text
    row = next(p for p in after.json()["pairings"] if p["id"] == table["id"])
    assert (row["result"], row["match_wins_a"], row["match_wins_b"]) == ("B", 0, 1)   # al meglio di 1: 1-0

    penalty = client.get(f"/api/tournaments/{tid}/penalties", headers=org).json()[0]
    assert (penalty["registration_id"], penalty["kind"]) == (late, "match_loss")
    assert "Non presentato al turno 1" in penalty["note"]
    regs = {r["id"]: r for r in client.get(f"/api/tournaments/{tid}/registrations", headers=org).json()}
    assert regs[late]["dropped"] is True

    # Il tavolo ha già un risultato: una seconda sconfitta a tavolino non passa.
    again = client.post(f"/api/tournaments/{tid}/pairings/{table['id']}/tardiness", headers=org,
                        json={"registration_id": late, "penalty": "match_loss"})
    assert again.status_code == 409


def test_a_late_arrival_gets_a_game_loss_and_the_match_is_played(client):
    org = _register_user(client, "late-org2@example.com", role="organizer")
    tid, _ = _tournament(client, org, players=2, prefix="gl")
    table = _first_table(client.post(f"/api/tournaments/{tid}/start", headers=org).json())
    late = table["player_b_registration_id"]
    after = client.post(f"/api/tournaments/{tid}/pairings/{table['id']}/tardiness", headers=org,
                        json={"registration_id": late, "penalty": "game_loss"}).json()
    row = next(p for p in after["pairings"] if p["id"] == table["id"])
    assert row["result"] == ""                                   # si gioca
    kinds = [p["kind"] for p in client.get(f"/api/tournaments/{tid}/penalties", headers=org).json()]
    assert kinds == ["game_loss"]


def test_the_player_must_be_at_that_table(client):
    org = _register_user(client, "late-org3@example.com", role="organizer")
    tid, regs = _tournament(client, org, players=4, prefix="wt")
    round1 = client.post(f"/api/tournaments/{tid}/start", headers=org).json()
    table = _first_table(round1)
    other = next(r for r in regs.values() if r not in {table["player_a_registration_id"], table["player_b_registration_id"]})
    assert client.post(f"/api/tournaments/{tid}/pairings/{table['id']}/tardiness", headers=org,
                       json={"registration_id": other}).status_code == 422


def test_a_match_loss_closes_the_table_two_nil(client):
    """Match loss e squalifica chiudono il match per l'avversario; il game loss no."""
    org = _register_user(client, "ml-org@example.com", role="organizer")
    tid, _ = _tournament(client, org, 2, prefix="ml")
    started = client.post(f"/api/tournaments/{tid}/start", headers=org)
    assert started.status_code == 200, started.text
    turno = started.json()
    perde = turno["pairings"][0]["player_a_registration_id"]

    dato = client.post(f"/api/tournaments/{tid}/penalties", headers=org, json={
        "registration_id": perde, "round_id": turno["id"],
        "kind": "match_loss", "note": "Assente al tavolo"})
    assert dato.status_code == 201, dato.text

    riga = client.get(f"/api/tournaments/{tid}/rounds", headers=org).json()[-1]["pairings"][0]
    assert (riga["match_wins_a"], riga["match_wins_b"], riga["result"]) == (0, 2, "B")


def test_a_game_loss_leaves_the_match_to_be_played(client):
    org = _register_user(client, "gl-org@example.com", role="organizer")
    tid, _ = _tournament(client, org, 2, prefix="gl")
    turno = client.post(f"/api/tournaments/{tid}/start", headers=org).json()

    client.post(f"/api/tournaments/{tid}/penalties", headers=org, json={
        "registration_id": turno["pairings"][0]["player_a_registration_id"],
        "round_id": turno["id"], "kind": "game_loss", "note": "Mazzo non mescolato"})

    riga = client.get(f"/api/tournaments/{tid}/rounds", headers=org).json()[-1]["pairings"][0]
    assert riga["result"] in ("", None)


def test_whoever_drops_leaves_the_pairings_but_stays_in_the_standings(client):
    """Dal turno dopo non viene più abbinato, ma quello che ha fatto resta."""
    org = _register_user(client, "drop-org@example.com", role="organizer")
    tid, regs = _tournament(client, org, 4, prefix="drop")
    primo = client.post(f"/api/tournaments/{tid}/start", headers=org).json()
    for p in primo["pairings"]:
        if p["player_b_registration_id"]:
            client.patch(f"/api/tournaments/{tid}/pairings/{p['id']}/result", headers=org,
                         json={"match_wins_a": 2, "match_wins_b": 0})

    ritirato = regs[0]
    assert client.patch(f"/api/tournaments/{tid}/registrations/{ritirato}/drop",
                        headers=org, params={"dropped": True}).status_code == 200

    secondo = client.post(f"/api/tournaments/{tid}/rounds", headers=org).json()
    abbinati = {p["player_a_registration_id"] for p in secondo["pairings"]} \
        | {p["player_b_registration_id"] for p in secondo["pairings"]}
    assert ritirato not in abbinati

    classifica = client.get(f"/api/tournaments/{tid}/standings", headers=org).json()
    riga = next(s for s in classifica if s["registration_id"] == ritirato)
    assert riga["dropped"] is True
    assert riga["name"]              # il nome c'è: la classifica espone "name"
    assert all(s["name"] for s in classifica)


def _penalty(client, org, tid, reg_id, kind, **extra):
    return client.post(f"/api/tournaments/{tid}/penalties", headers=org,
                       json={"registration_id": reg_id, "kind": kind, **extra})


def test_a_disqualified_player_is_out_of_the_tournament(client):
    """Perde il match in corso, e al turno dopo non c'è più."""
    org = _register_user(client, "dq-org@example.com", role="organizer")
    tid, _ = _tournament(client, org, 4, prefix="dq")
    first = client.post(f"/api/tournaments/{tid}/start", headers=org).json()
    table = _first_table(first)
    out = table["player_a_registration_id"]

    assert _penalty(client, org, tid, out, "disqualification", round_id=first["id"]).status_code == 201

    after = client.get(f"/api/tournaments/{tid}/rounds", headers=org).json()[-1]
    assert next(p for p in after["pairings"] if p["id"] == table["id"])["result"] == "B"
    for p in after["pairings"]:
        if p.get("player_b_registration_id") and not p["result"]:
            client.patch(f"/api/tournaments/{tid}/pairings/{p['id']}/result", headers=org,
                         json={"match_wins_a": 2, "match_wins_b": 0})
    second = client.post(f"/api/tournaments/{tid}/rounds", headers=org).json()
    seated = {rid for p in second["pairings"]
              for rid in (p["player_a_registration_id"], p.get("player_b_registration_id")) if rid}
    assert out not in seated and len(seated) == 3


def test_a_lesser_penalty_leaves_the_player_in(client):
    org = _register_user(client, "dq-org2@example.com", role="organizer")
    tid, regs = _tournament(client, org, 4, prefix="dqw")
    client.post(f"/api/tournaments/{tid}/start", headers=org)
    for kind in ("warning", "game_loss", "match_loss", "note"):
        assert _penalty(client, org, tid, regs[0], kind).status_code == 201
    rows = client.get(f"/api/tournaments/{tid}/registrations", headers=org).json()
    assert not next(r for r in rows if r["id"] == regs[0])["dropped"]


def test_a_penalty_needs_a_round_of_its_own_tournament(client):
    """Il turno di un altro torneo veniva accettato, uno inesistente era un 500."""
    org = _register_user(client, "pr-org@example.com", role="organizer")
    tid, regs = _tournament(client, org, 2, prefix="pra")
    other, _ = _tournament(client, org, 2, prefix="prb")
    mine = client.post(f"/api/tournaments/{tid}/start", headers=org).json()
    foreign = client.post(f"/api/tournaments/{other}/start", headers=org).json()
    for round_id in (foreign["id"], 99_999_999, 0):
        assert _penalty(client, org, tid, regs[0], "warning", round_id=round_id).status_code == 404
    assert client.get(f"/api/tournaments/{tid}/penalties", headers=org).json() == []
    assert _penalty(client, org, tid, regs[0], "warning", round_id=mine["id"]).status_code == 201
    assert _penalty(client, org, tid, regs[0], "warning").status_code == 201
