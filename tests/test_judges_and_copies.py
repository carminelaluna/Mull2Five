"""
test_judges_and_copies.py — Chi arbitra non gioca, una copia porta le domande e
non i giocatori, e gli errori di un modulo si leggono in italiano e si traducono.
"""
import ast
import json
from datetime import timedelta
from pathlib import Path

import pytest

from backend.app.core.clock import local_today
from backend.app.core.validation import LABELS, _problem
from backend.app.services.slugs import slugify

ROOT = Path(__file__).resolve().parent.parent


def _login(client, email, role="player"):
    client.post("/api/auth/register", json={
        "email": email, "display_name": email.split("@")[0], "password": "supersecret123", "role": role,
    })
    token = client.post("/api/auth/login", json={"email": email, "password": "supersecret123"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _tournament(client, org, **extra):
    created = client.post("/api/tournaments", headers=org, json={
        "name": "Modern del giovedì", "format": "Modern", "starts_on": str(local_today() + timedelta(days=3)),
        "start_time": "20:00", "capacity": 16, "entry_fee_cents": 0, "currency": "EUR", "status": "published",
        "pay_at_event": True, "decklist_required": False, **extra,
    })
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _enrol(client, tid, headers):
    return client.post(f"/api/tournaments/{tid}/registrations", headers=headers, json={"wizards_account": ""})


def _staff(client, org, url, email, role="judge"):
    return client.post(f"/api/{url}/staff", headers=org, json={"email": email, "role": role})


# ── Arbitro o giocatore ───────────────────────────────────────


@pytest.mark.parametrize("role", ["judge", "head_judge"])
def test_a_judge_cannot_enter_by_any_door(client, role):
    org = _login(client, "nj-org@example.com", "organizer")
    judge = _login(client, "nj-judge@example.com")
    tid = _tournament(client, org)
    assert _staff(client, org, f"tournaments/{tid}", "nj-judge@example.com", role).status_code == 201

    refused = _enrol(client, tid, judge)
    assert refused.status_code == 409 and refused.json()["detail"] == "Chi arbitra questo torneo non può giocarci"
    desk = client.post(f"/api/tournaments/{tid}/walk-in", headers=org,
                       json={"email": "nj-judge@example.com", "display_name": "Judge"})
    assert desk.status_code == 409, desk.text
    rows = client.post(f"/api/tournaments/{tid}/import", headers=org,
                       json={"csv_text": "nj-judge@example.com\nnj-altro@example.com", "dry_run": False}).json()["rows"]
    assert [(r["outcome"], r["detail"]) for r in rows] == [("error", "Arbitra questo torneo"), ("added", "")]
    # In un altro torneo gioca come tutti.
    assert _enrol(client, _tournament(client, org), judge).status_code == 201


def test_a_player_cannot_be_appointed_until_they_drop(client):
    org = _login(client, "np-org@example.com", "organizer")
    player = _login(client, "np-p@example.com")
    tid = _tournament(client, org)
    reg = _enrol(client, tid, player).json()["id"]
    assert _staff(client, org, f"tournaments/{tid}", "np-p@example.com").status_code == 409
    # Lo scorekeeper conferma quello che un altro ha visto: può giocare, ma non passare a judge.
    keeper = _staff(client, org, f"tournaments/{tid}", "np-p@example.com", "scorekeeper")
    assert keeper.status_code == 201, keeper.text
    role = f"/api/tournaments/{tid}/staff/{keeper.json()['id']}"
    assert client.patch(role, headers=org, json={"role": "judge"}).status_code == 409

    drop = f"/api/tournaments/{tid}/registrations/{reg}/drop"
    assert client.patch(drop, headers=org, params={"dropped": True}).status_code == 200
    assert client.patch(role, headers=org, json={"role": "judge"}).status_code == 200
    assert client.patch(drop, headers=org, params={"dropped": False}).status_code == 409


def test_an_event_judge_plays_in_none_of_its_stages(client):
    org = _login(client, "ne-org@example.com", "organizer")
    judge, player = _login(client, "ne-judge@example.com"), _login(client, "ne-p@example.com")
    tid, later = _tournament(client, org), _tournament(client, org)
    day = local_today() + timedelta(days=3)
    event = client.post("/api/events", headers=org, json={
        "name": "Weekend", "venue": "Sala", "starts_on": str(day), "ends_on": str(day),
    }).json()["id"]
    assert client.post(f"/api/events/{event}/tournaments/{tid}", headers=org).status_code == 200
    assert _enrol(client, tid, player).status_code == 201

    assert _staff(client, org, f"events/{event}", "ne-p@example.com").status_code == 409
    assert _staff(client, org, f"events/{event}", "ne-judge@example.com").status_code == 201
    assert _enrol(client, tid, judge).status_code == 409
    # Già iscritto a un torneo che diventa una tappa: prima si sceglie.
    assert _enrol(client, later, judge).status_code == 201
    assert client.post(f"/api/events/{event}/tournaments/{later}", headers=org).status_code == 409
    mine = client.get("/api/events/mine", headers=org).json()
    assert [e["tournament_count"] for e in mine] == [1]


# ── Le copie ──────────────────────────────────────────────────


def test_copies_bring_the_questions_and_not_the_players(client):
    org = _login(client, "cp-org@example.com", "organizer")
    tid = _tournament(client, org)
    asked = client.put(f"/api/tournaments/{tid}/fields", headers=org, json=[
        {"label": "Taglia maglietta", "kind": "choice", "options": ["S", "M"], "required": True},
        {"label": "Con chi giochi?", "kind": "text"},
    ]).json()
    player = _login(client, "cp-p@example.com")
    entered = client.post(f"/api/tournaments/{tid}/registrations", headers=player,
                          json={"wizards_account": "", "answers": {asked[0]["id"]: "M"}})
    assert entered.status_code == 201, entered.text

    copies = [client.post(f"/api/tournaments/{tid}/duplicate", headers=org).json()["id"]]
    repeated = client.post(f"/api/tournaments/{tid}/repeat", headers=org, json={"frequency": "weekly", "count": 2})
    assert repeated.status_code == 201, repeated.text
    copies += [t["id"] for t in repeated.json()]
    assert len(copies) == 3

    def questions(of):
        return [(f["label"], f["kind"], f["options"], f["required"])
                for f in client.get(f"/api/tournaments/{of}/fields", headers=org).json()]

    for copy in copies:
        assert questions(copy) == questions(tid)
        assert client.get(f"/api/tournaments/{copy}/registrations", headers=org).json() == []


def test_a_copy_stays_out_of_a_closed_circuit(client):
    org = _login(client, "cc-org@example.com", "organizer")
    tid = _tournament(client, org)
    circuit = client.post("/api/seasons", headers=org, json={"name": "Lega chiusa"}).json()["id"]
    client.post(f"/api/seasons/{circuit}/tournaments", headers=org, json={"tournament_ids": [tid]})
    duplicate = f"/api/tournaments/{tid}/duplicate"
    assert client.post(duplicate, headers=org).json()["season_id"] == circuit
    closed = client.post(f"/api/seasons/{circuit}/close", headers=org)
    assert closed.status_code == 200, closed.text
    assert client.post(duplicate, headers=org).json()["season_id"] is None


# ── Indirizzi, ricerca, tag, codici ───────────────────────────


@pytest.mark.parametrize("name, slug", [
    ("Città di Forlì", "citta-di-forli"), ("Çà & Là — Été", "ca-la-ete"), ("Straße", "strasse"), ("日本", "evento"),
])
def test_accents_become_plain_letters(name, slug):
    assert slugify(name, "evento", 80) == slug


def test_a_percent_sign_in_the_search_is_just_a_percent_sign(client):
    org = _login(client, "lk-org@example.com", "organizer")
    sale = _tournament(client, org, name="Sconto 50% Modern")
    _tournament(client, org, name="Torneo qualunque")
    assert [t["id"] for t in client.get("/api/tournaments", params={"name": "%"}).json()] == [sale]
    assert client.get("/api/tournaments", params={"venue": "_"}).json() == []


def test_the_same_tag_in_capitals_is_the_same_tag(client):
    org = _login(client, "tg-org@example.com", "organizer")
    _tournament(client, org)   # il primo torneo apre il negozio, che tiene i tag
    body = {"color": "#d8b465", "description": ""}
    first = client.post("/api/tags", headers=org, json={"name": "Habitué", **body})
    assert first.status_code == 201, first.text
    assert client.post("/api/tags", headers=org, json={"name": "HABITUÉ", **body}).status_code == 409
    renamed = client.patch(f"/api/tags/{first.json()['id']}", headers=org, json={"name": "HABITUÉ", **body})
    assert renamed.status_code == 200, renamed.text


def test_a_code_cannot_be_born_expired(client):
    org = _login(client, "dc-org@example.com", "organizer")
    url = f"/api/tournaments/{_tournament(client, org, entry_fee_cents=2000)}/discount-codes"

    def create(code, day):
        return client.post(url, headers=org, json={"code": code, "percent_off": 20, "valid_until": str(day)})

    assert create("IERI", local_today() - timedelta(days=1)).status_code == 422
    assert create("OGGI", local_today()).status_code == 201


# ── Gli errori di un modulo ───────────────────────────────────


def test_form_errors_are_in_italian_with_the_name_on_the_page(client):
    org = _login(client, "va-org@example.com", "organizer")
    refused = client.post("/api/tournaments", headers=org, json={
        "name": "ab", "format": "Modern", "starts_on": "boh", "capacity": 1, "entry_fee_cents": 0,
    })
    assert refused.status_code == 422
    assert refused.json()["detail"] == (
        "Nome: almeno 3 caratteri; Data: data non valida; Capienza: dev'essere più di 1"
    )
    assert refused.json()["errors"][2] == {
        "field": "capacity", "label": "Capienza", "text": "dev'essere più di {n}", "params": {"n": "1"},
    }
    email = client.post("/api/auth/register", json={
        "email": "non-una-email", "display_name": "Prova", "password": "supersecret123",
    })
    assert email.json()["detail"] == "Email: indirizzo email non valido"


def _sentences(node):
    """Le frasi scritte in un'espressione, anche quando sono due rami di un if."""
    if isinstance(node, ast.IfExp):
        return _sentences(node.body) + _sentences(node.orelse)
    return [node.value] if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value else []


def test_warnings_and_form_errors_have_every_translation():
    """Il server manda la frase, il sito la traduce: senza la voce nei dizionari
    chi legge in inglese ritrova l'italiano."""
    phrases = set(LABELS.values())
    for node in ast.walk(ast.parse((ROOT / "backend/app/services/warnings.py").read_text("utf-8"))):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("add", "_warning"):
            phrases.update(_sentences(node.args[2]))
    for node in ast.walk(ast.parse((ROOT / "backend/app/schemas.py").read_text("utf-8"))):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "ValueError":
            phrases.update(_sentences(node.args[0]))
    for kind, ctx in [("missing", {}), ("string_too_short", {"min_length": 3}), ("string_too_long", {"max_length": 3}),
                      ("greater_than", {"gt": 1}), ("greater_than_equal", {"ge": 1}), ("less_than_equal", {"le": 1}),
                      ("int_parsing", {}), ("float_parsing", {}), ("date_parsing", {}), ("literal_error", {}),
                      ("value_error", {"reason": "x"})]:
        phrases.add(_problem({"type": kind, "ctx": ctx})[0])
    assert len(phrases) > 60
    for language in ("en", "es", "fr", "de"):
        known = json.loads((ROOT / f"frontend/locales/{language}.json").read_text("utf-8"))
        assert sorted(phrases - known.keys()) == [], language
