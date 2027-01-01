"""
test_store_channels.py — I link del negozio con il canale (`&da=instagram`): quante visite e quante
iscrizioni arrivano da ognuno. Solo numeri, mai chi.
"""
import re
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import inspect, select

from backend.app.core.clock import local_today
from backend.app.models import Organization, StoreChannelDay, Tournament
from backend.app.services.registration_qr import registration_url
from backend.app.services.store_channels import CHANNELS
from tests.test_tournament_day import _join, _tournament, _user

PHONE = {"User-Agent": "Mozilla/5.0 (Linux; Android 15) Chrome/130"}


@pytest.fixture
def shop(client, db_session):
    """Il titolare, un suo torneo pubblicato e lo slug del negozio."""
    owner = _user(client, "channel-owner", role="organizer")
    row = db_session.get(Tournament, _tournament(client, owner))
    store = db_session.get(Organization, row.organization_id)
    tournament = {"id": row.id, "public_id": row.public_id, "organization_id": store.id}
    return owner, tournament, store.slug


def _visit(client, path, ref, channel, referrer="https://l.instagram.com/", headers=PHONE):
    return client.post("/api/analytics/hit", headers=headers, json={
        "path": path, "referrer": referrer, "width": 390, "ref": ref, "channel": channel})


def _numbers(client, owner, slug):
    answer = client.get(f"/api/organizations/{slug}/channels", headers=owner)
    assert answer.status_code == 200, answer.text
    return {row["channel"]: (row["visits"], row["signups"]) for row in answer.json()}


def test_visits_and_signups_are_counted_by_channel(client, shop):
    owner, tournament, slug = shop
    assert _visit(client, "/event.html", tournament["public_id"], "instagram").status_code == 204
    _visit(client, "/event.html", tournament["public_id"], "instagram")
    _visit(client, "/store.html", slug, "volantino", referrer="")
    player = _user(client, "channel-player")
    joined = client.post(f"/api/tournaments/{tournament['id']}/registrations", json={"channel": "instagram"},
                         headers={**player, **PHONE})
    assert joined.status_code == 201, joined.text
    assert _numbers(client, owner, slug) == {"instagram": (2, 1), "volantino": (1, 0)}


def test_what_is_not_an_arrival_is_not_counted(client, shop):
    owner, tournament, slug = shop
    ref = tournament["public_id"]
    _visit(client, "/event.html", ref, "instagram", referrer="http://testserver/store.html")   # da una pagina nostra
    _visit(client, "/event.html", ref, "instagram", headers={**PHONE, "DNT": "1"})              # Do Not Track
    _visit(client, "/event.html", ref, "instagram", headers={"User-Agent": "Googlebot/2.1"})
    _visit(client, "/event.html", ref, "")
    _visit(client, "/event.html", "zzzzzzzzzz", "instagram")                                    # non c'è
    _visit(client, "/store.html", "non-esiste", "instagram")
    _visit(client, "/index.html", ref, "instagram")                                             # non è del negozio
    assert _numbers(client, owner, slug) == {}


def test_an_invented_channel_is_never_written(client, shop, db_session):
    """Chiunque può scrivere l'indirizzo: nel back-office di un negozio non deve comparire una frase sua."""
    owner, tournament, slug = shop
    assert _visit(client, "/event.html", tournament["public_id"], "insulto").status_code == 204
    player = _user(client, "channel-invented")
    joined = client.post(f"/api/tournaments/{tournament['id']}/registrations", json={"channel": "insulto"},
                         headers={**player, **PHONE})
    assert joined.status_code == 201, joined.text
    assert _numbers(client, owner, slug) == {}
    assert db_session.scalars(select(StoreChannelDay)).all() == []


def test_a_draft_is_not_revealed_nor_counted(client, shop, db_session):
    owner, tournament, slug = shop
    db_session.get(Tournament, tournament["id"]).status = "draft"
    db_session.commit()
    assert _visit(client, "/event.html", tournament["public_id"], "instagram").status_code == 204
    assert _numbers(client, owner, slug) == {}


def test_who_asked_not_to_be_tracked_signs_up_without_being_counted(client, shop):
    owner, tournament, slug = shop
    player = _user(client, "channel-dnt")
    joined = client.post(f"/api/tournaments/{tournament['id']}/registrations", json={"channel": "instagram"},
                         headers={**player, **PHONE, "Sec-GPC": "1"})
    assert joined.status_code == 201, joined.text
    assert _numbers(client, owner, slug) == {}


def test_a_refused_signup_is_not_counted(client, shop):
    owner, tournament, slug = shop
    player = _user(client, "channel-twice")
    _join(client, tournament["id"], player)
    again = client.post(f"/api/tournaments/{tournament['id']}/registrations", json={"channel": "instagram"},
                        headers={**player, **PHONE})
    assert again.status_code == 409
    assert _numbers(client, owner, slug) == {}


def test_only_the_last_thirty_days(client, shop, db_session):
    owner, tournament, slug = shop
    store = tournament["organization_id"]
    for days, visits in ((45, 100), (29, 3), (0, 2)):
        db_session.add(StoreChannelDay(organization_id=store, day=local_today() - timedelta(days=days),
                                       channel="facebook", visits=visits))
    db_session.commit()
    assert _numbers(client, owner, slug) == {"facebook": (5, 0)}


def test_only_the_staff_of_the_store_reads_the_numbers(client, shop):
    _, _, slug = shop
    url = f"/api/organizations/{slug}/channels"
    assert client.get(url).status_code == 401
    assert client.get(url, headers=_user(client, "channel-reader")).status_code == 403
    other = _user(client, "channel-other", role="organizer")
    _tournament(client, other)
    assert client.get(url, headers=other).status_code in (403, 404)


def test_nothing_says_who_came(db_session):
    """Lo promette cookie.html: il conteggio non ha un posto dove scrivere una persona."""
    columns = {c["name"] for c in inspect(db_session.get_bind()).get_columns("store_channel_days")}
    assert columns == {"id", "organization_id", "day", "channel", "visits", "signups"}


def test_the_qr_of_a_flyer_carries_its_channel():
    assert registration_url("https://x.it/", "abc", "volantino") == "https://x.it/event.html?id=abc&iscriviti=1&da=volantino"
    assert registration_url("https://x.it", "abc", "insulto") == "https://x.it/event.html?id=abc&iscriviti=1"


def test_the_qr_sheet_asks_for_the_channel(client, shop):
    _, tournament, _ = shop
    url = f"/api/tournaments/{tournament['id']}/registration-qr.svg"
    plain, flyer = client.get(url), client.get(url, params={"da": "volantino"})
    assert flyer.status_code == 200
    assert flyer.content != plain.content
    assert client.get(url, params={"da": "insulto"}).content == plain.content


def test_the_site_knows_the_same_channels():
    source = (Path(__file__).parents[1] / "frontend/js/store-channels.js").read_text(encoding="utf-8")
    assert set(re.findall(r"'(\w+)'", re.search(r"CHANNELS = \[(.*?)\]", source)[1])) == CHANNELS
