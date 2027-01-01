"""
test_store_follows.py — Chi segue un negozio, e l'avviso quando esce un torneo nuovo.
"""
from datetime import UTC, datetime, timedelta

import pytest

from backend.app.core.clock import local_today
from backend.app.models import Organization, StoreFollow, Suspension, Tournament, User
from backend.app.services.store_follows import QUIET, tell_followers
from tests.test_tournament_day import _tournament, _user


@pytest.fixture
def org(client):
    headers = _user(client, "org", "organizer")
    client.post("/api/organizations/mine", json={"name": "Bottega Prova"}, headers=headers)
    return headers


@pytest.fixture
def shop(client, org):
    return client.get("/api/organizations/mine", headers=org).json()["slug"]


@pytest.fixture
def anna(client, shop):
    headers = _user(client, "anna")
    assert client.put(f"/api/organizations/{shop}/follow", headers=headers).status_code == 204
    return headers


def _later(db, minutes=None):
    """Il giro dei dieci minuti, a cose fatte da un pezzo."""
    return tell_followers(db, datetime.now(UTC) + (timedelta(minutes=minutes) if minutes else QUIET + timedelta(minutes=1)))


def _news(client, headers):
    items = client.get("/api/notifications", headers=headers).json()["items"]
    return [n for n in items if n["kind"] == "store_tournament"]


def _followed(client, headers):
    return [store["slug"] for store in client.get("/api/organizations/following", headers=headers).json()]


def test_following_is_a_switch_and_the_store_sees_only_how_many(client, org, shop, anna):
    client.put(f"/api/organizations/{shop}/follow", headers=anna)   # due tocchi: lo segue una volta
    bruno = _user(client, "bruno")
    assert _followed(client, anna) == [shop]
    assert _followed(client, bruno) == []
    assert client.get("/api/organizations/mine", headers=org).json()["followers_count"] == 1
    # Agli altri il numero non si dice.
    assert client.get(f"/api/organizations/{shop}/profile").json()["organization"]["followers_count"] is None

    for _ in range(2):
        assert client.delete(f"/api/organizations/{shop}/follow", headers=anna).status_code == 204
    assert _followed(client, anna) == []


def test_a_new_tournament_rings_once_and_not_right_away(client, org, shop, anna, db_session):
    stranger = _user(client, "bruno")
    t = _tournament(client, org, name="Modern del venerdì", start_time="20:30")
    assert _later(db_session, minutes=5) == 0
    assert _later(db_session) == 1
    assert _later(db_session) == 0
    [note] = _news(client, anna)
    assert (note["context"], note["title"], note["url"]) == ("Bottega Prova", "Modern del venerdì", f"/event.html?id={t}")
    assert "20:30" in note["body"]
    assert note["detail"] == ""
    assert _news(client, stranger) == []


def test_many_together_are_one_notice(client, org, shop, anna, db_session):
    """Una serie, o un calendario incollato: un avviso solo, che porta al negozio."""
    for week in range(1, 5):
        _tournament(client, org, starts_on=(local_today() + timedelta(weeks=week)).isoformat())
    _later(db_session)
    [note] = _news(client, anna)
    assert (note["detail"], note["url"], note["title"]) == ("4", f"/store.html?s={shop}", "")


def test_the_store_has_to_be_done_before_it_speaks(client, org, anna, db_session):
    first = _tournament(client, org)
    _tournament(client, org)
    db_session.get(Tournament, first).created_at = datetime.now(UTC) - 2 * QUIET
    db_session.commit()
    assert tell_followers(db_session) == 0   # il secondo è appena uscito: ne arrivano altri
    _later(db_session)
    assert [n["detail"] for n in _news(client, anna)] == ["2"]


def test_what_nobody_can_join_is_not_news(client, org, anna, db_session):
    _tournament(client, org, status="draft")
    client.delete(f"/api/tournaments/{_tournament(client, org)}", headers=org)
    past = _tournament(client, org)
    imported = _tournament(client, org)
    db_session.get(Tournament, past).starts_on = local_today() - timedelta(days=1)
    db_session.get(Tournament, imported).source = "wizards"
    db_session.commit()
    assert _later(db_session) == 0


def test_who_is_out_hears_nothing(client, org, shop, anna, db_session):
    gone = _user(client, "bruno")
    client.put(f"/api/organizations/{shop}/follow", headers=gone)
    store = db_session.query(Organization).filter_by(slug=shop).one()
    bruno = db_session.query(User).filter_by(display_name="bruno").one()
    db_session.add(Suspension(organization_id=store.id, user_id=bruno.id, reason="Prova"))
    db_session.commit()
    _tournament(client, org)
    _later(db_session)
    assert len(_news(client, anna)) == 1
    assert _news(client, gone) == []


def test_the_export_and_the_deleted_account(client, shop, anna, db_session):
    [row] = client.get("/api/auth/me/export", headers=anna).json()["followed_stores"]
    assert row["store"] == "Bottega Prova"
    assert client.delete("/api/auth/me", headers=anna).status_code == 200
    assert db_session.query(StoreFollow).count() == 0


def test_a_closed_store_has_no_followers(client, org, shop, anna, db_session):
    assert client.delete("/api/auth/me", headers=org).status_code == 200   # lo gestiva solo lui
    assert db_session.query(StoreFollow).count() == 0
    assert client.put(f"/api/organizations/{shop}/follow", headers=anna).status_code == 404
    default = db_session.query(Organization).filter_by(is_default=True).one().slug
    assert client.put(f"/api/organizations/{default}/follow", headers=anna).status_code == 404
