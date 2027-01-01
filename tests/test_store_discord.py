"""
test_store_discord.py — Il canale Discord del negozio: tornei nuovi e turni.
Discord non si chiama mai davvero: risponde `channel`.
"""
import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from backend.app.models import Organization
from backend.app.services import discord
from tests.test_store_follows import _later
from tests.test_tournament_day import _join, _tournament, _user

ADDRESS = "https://discord.com/api/webhooks/123456789012345678/" + "aB3_-" * 13


class Channel:
    """Quello che risponde Discord, e quello che ha ricevuto."""
    def __init__(self):
        self.status, self.sent = 204, []

    def post(self, url, json=None, **_):
        self.sent.append((url, json))
        if self.status is None:
            raise httpx.ConnectError("spento")
        return httpx.Response(self.status, json={"retry_after": 0.01})

    @property
    def texts(self):
        return [body["content"] for _, body in self.sent]


class RightNow:
    def submit(self, job, *args):
        job(*args)


@pytest.fixture
def channel(monkeypatch, db_session):
    fake = Channel()
    monkeypatch.setattr("backend.app.db.SessionLocal", sessionmaker(bind=db_session.get_bind()))
    monkeypatch.setattr(httpx, "post", fake.post)
    monkeypatch.setattr(discord, "_executor", RightNow())
    return fake


@pytest.fixture
def org(client):
    headers = _user(client, "org", "organizer")
    client.post("/api/organizations/mine", json={"name": "Bottega Prova"}, headers=headers)
    return headers


@pytest.fixture
def shop(client, org):
    return client.get("/api/organizations/mine", headers=org).json()["slug"]


def _connect(client, shop, headers, address=ADDRESS):
    return client.put(f"/api/organizations/{shop}/discord", json={"webhook_url": address}, headers=headers)


def _state(client, headers):
    return client.get("/api/organizations/mine", headers=headers).json()["discord"]


@pytest.fixture
def connected(client, org, shop, channel):
    assert _connect(client, shop, org).status_code == 204
    channel.sent.clear()
    return channel


def test_connecting_sends_a_message_and_never_shows_the_address_again(client, org, shop, channel):
    assert _state(client, org) == "none"
    assert _connect(client, shop, org, f"  {ADDRESS.replace('/api/', '/api/v10/')}?wait=true ").status_code == 204
    assert channel.sent[0][0] == ADDRESS and "Bottega Prova" in channel.texts[0]
    mine = client.get("/api/organizations/mine", headers=org)
    assert mine.json()["discord"] == "on" and "aB3_-" not in mine.text
    assert client.get(f"/api/organizations/{shop}/profile").json()["organization"]["discord"] is None
    assert client.delete(f"/api/organizations/{shop}/discord", headers=org).status_code == 204
    assert _state(client, org) == "none"


@pytest.mark.parametrize("address", [
    "", "https://example.com/api/webhooks/1/abc", "http://discord.com/api/webhooks/1/abc",
    "https://discord.com.example.com/api/webhooks/1/abc", "https://discord.com@example.com/api/webhooks/1/abc",
    "https://discord.com/api/webhooks/1/../../users/@me", "https://discord.com/channels/1/2",
])
def test_only_a_discord_channel_address_is_accepted(client, org, shop, channel, address):
    assert _connect(client, shop, org, address).status_code == 422
    assert not channel.sent and _state(client, org) == "none"


@pytest.mark.parametrize(("status", "answer"), [(404, 422), (400, 422), (500, 502), (None, 502)])
def test_a_channel_that_does_not_answer_is_not_connected(client, org, shop, channel, status, answer):
    channel.status = status
    assert _connect(client, shop, org).status_code == answer
    assert _state(client, org) == "none"


def test_only_the_owner_connects_it(client, org, shop, channel):
    helper = _user(client, "aiuto", "organizer")
    client.post(f"/api/organizations/{shop}/members", json={"email": "aiuto@example.com", "role": "staff"}, headers=org)
    assert _connect(client, shop, helper).status_code == 403
    assert client.delete(f"/api/organizations/{shop}/discord", headers=helper).status_code == 403


def test_new_tournaments_go_out_together_and_once(client, org, connected, db_session):
    _tournament(client, org, name="Uno @everyone *grassetto*")
    _tournament(client, org, name="Due")
    assert _later(db_session, 5) == 0 and not connected.sent   # il negozio sta ancora pubblicando
    _later(db_session)
    _later(db_session)
    assert len(connected.texts) == 1
    assert "Due" in connected.texts[0] and r"Uno \@everyone \*grassetto\*" in connected.texts[0]
    assert connected.texts[0].count("/event.html?id=") == 2
    assert connected.sent[0][1]["allowed_mentions"] == {"parse": []}


def test_a_long_list_stays_within_the_limit_of_discord(client, org, connected, db_session):
    for n in range(14):
        _tournament(client, org, name=f"{n} " + "*" * 110)
    _later(db_session)
    assert len(connected.texts) == 1 and len(connected.texts[0]) <= 2000
    assert "/store.html?s=" in connected.texts[0]


def _round_one(client, org):
    tid = _tournament(client, org)
    for n in range(4):
        _join(client, tid, _user(client, f"giocatore-{n}"))
    return tid, client.post(f"/api/tournaments/{tid}/start", headers=org)


def test_a_round_is_announced_without_the_names_of_the_players(client, org, connected):
    tid, started = _round_one(client, org)
    assert started.status_code == 200, started.text
    assert len(connected.texts) == 1 and "turno 1" in connected.texts[0]
    assert "giocatore-" not in connected.texts[0]
    same = client.post(f"/api/tournaments/{tid}/rounds/regenerate", json={"drop_registration_ids": []}, headers=org)
    assert same.status_code == 200 and len(connected.texts) == 1   # rifatto uguale: niente da dire


def test_the_round_starts_even_if_discord_is_down(client, org, connected):
    connected.status = None
    assert _round_one(client, org)[1].status_code == 200
    assert _state(client, org) == "on"      # un guasto passa: il canale resta collegato


def test_a_deleted_channel_is_not_called_again(client, org, connected, db_session):
    connected.status = 404
    _tournament(client, org)
    _later(db_session)
    assert len(connected.sent) == 1
    db_session.expire_all()
    assert _state(client, org) == "gone"
    _tournament(client, org, name="Altro")
    _later(db_session)
    assert len(connected.sent) == 1


def test_too_many_messages_waits_and_tries_once_more(client, org, connected, db_session):
    connected.status = 429
    _tournament(client, org)
    _later(db_session)
    assert len(connected.sent) == 2 and _state(client, org) == "on"


def test_a_closed_store_forgets_the_channel(client, org, connected, db_session):
    from backend.app.services.stores import close_store
    store = db_session.scalar(select(Organization).where(Organization.name == "Bottega Prova"))
    close_store(store, db_session)
    assert store.discord_webhook == ""
