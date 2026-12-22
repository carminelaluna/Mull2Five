"""
test_draft_privacy.py — Una bozza non esiste per chi non ci lavora.

Le rotte si leggono dallo schema: una nuova che risponde su una bozza fallisce qui.
"""
import pytest

from backend.app.main import app
from backend.app.models import Tournament, TournamentStatus
from tests.test_tournament_day import _join, _tournament, _user

BASE = "/api/tournaments/{tournament_id}"
# Il QR lo chiede un <img>, senza dire chi è entrato, e porta solo all'indirizzo della
# pagina: chi organizza lo stampa anche prima di pubblicare.
OPEN_ON_PURPOSE = {BASE + "/registration-qr.{kind}"}


@pytest.fixture
def draft(client, db_session):
    org = _user(client, "bozza-org", role="organizer")
    tid = _tournament(client, org, name="Torneo Segreto")
    _join(client, tid, _user(client, "bozza-p0"))
    db_session.get(Tournament, tid).status = TournamentStatus.DRAFT
    db_session.commit()
    return tid, org


def _routes():
    paths = [path for path, methods in app.openapi()["paths"].items()
             if path.startswith(BASE) and "get" in methods and path not in OPEN_ON_PURPOSE
             and "{" not in path[len(BASE):]]
    assert len(paths) > 15
    return paths


def test_a_draft_answers_nobody_from_outside(client, draft):
    tid, _ = draft
    stranger = _user(client, "bozza-curioso")
    for headers in ({}, stranger):
        found = [path for path in _routes()
                 if client.get(path.replace("{tournament_id}", str(tid)), headers=headers).status_code == 200]
        assert found == []
        assert client.get(f"/api/tournaments/by-ref/{tid}/detail", headers=headers).status_code == 404


def test_who_works_on_it_still_sees_everything(client, draft):
    tid, org = draft
    assert client.get(f"/api/tournaments/by-ref/{tid}/detail", headers=org).status_code == 200
    # La prima richiesta è di chi ci lavora: la risposta non deve restare in cache per gli altri.
    for path in ("public-display", "public-results", "fields", "teams", "pods", "standings", "rounds"):
        assert client.get(f"/api/tournaments/{tid}/{path}", headers=org).status_code == 200, path
        assert client.get(f"/api/tournaments/{tid}/{path}").status_code in (401, 404), path


def test_hidden_standings_hide_the_team_standings_too(client):
    org = _user(client, "squadre-org", role="organizer")
    tid = _tournament(client, org, team_size=2)
    assert client.post(f"/api/tournaments/{tid}/teams", headers=org, json={"name": "I Primi"}).status_code == 201
    url = f"/api/tournaments/{tid}/team-standings"
    assert [t["name"] for t in client.get(url).json()] == ["I Primi"]
    hidden = client.patch(f"/api/tournaments/{tid}/controls", headers=org, json={"standings_public": False})
    assert hidden.status_code == 200, hidden.text
    assert client.get(url).json() == []
    assert len(client.get(url, headers=org).json()) == 1
