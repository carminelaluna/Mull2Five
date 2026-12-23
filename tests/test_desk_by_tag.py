"""
test_desk_by_tag.py — Al banco si iscrive un gruppo di clienti scegliendolo dai tag.
"""
import pytest

from backend.app.models import Payment, Registration, Tournament, TournamentStatus, User
from tests.test_announcement_targeting import (
    _enroll,
    _player_ids,
    _register_user,
    _store,
    _tag,
    _tournament,
)

NAMES = ["ada", "bruno", "carla", "dino"]


def _mail(name):
    return f"tag-{name}@example.com"


@pytest.fixture
def shop(client):
    """Quattro clienti di una serata passata: Ada e Bruno "Habitué", Bruno e Carla "Nuovi"."""
    org = _register_user(client, "tag-org@example.com", role="organizer")
    _store(client, org, "Negozio dei Tag")
    past = _tournament(client, org, "Serata di prima")
    players = {n: _enroll(client, past, _mail(n)) for n in NAMES}
    ids = dict(zip(NAMES, _player_ids(client, past, org, [_mail(n) for n in NAMES]), strict=True))
    tags = {}
    for tag, names in {"Habitué": ["ada", "bruno"], "Nuovi": ["bruno", "carla"]}.items():
        tags[tag] = _tag(client, org, tag)
        client.post(f"/api/tags/{tags[tag]}/players", headers=org, json={"user_ids": [ids[n] for n in names]})
    return org, players, ids, tags, _tournament(client, org, "Serata nuova")


def _list(client, org, tid, *tag_ids):
    answer = client.get(f"/api/tournaments/{tid}/desk-players", headers=org, params={"tag_ids": tag_ids})
    assert answer.status_code == 200, answer.text
    return {p["display_name"].removeprefix("tag-"): p for p in answer.json()}


def _add(client, org, tid, tag_ids, user_ids, **extra):
    return client.post(f"/api/tournaments/{tid}/desk-players", headers=org,
                       json={"tag_ids": tag_ids, "user_ids": user_ids, **extra})


def test_one_or_more_tags_make_a_union_and_nobody_twice(client, shop):
    org, _, _, tags, tid = shop
    assert list(_list(client, org, tid, tags["Habitué"])) == ["ada", "bruno"]
    both = _list(client, org, tid, *tags.values())
    assert list(both) == ["ada", "bruno", "carla"]
    assert {t["name"] for t in both["bruno"]["tags"]} == {"Habitué", "Nuovi"}
    assert "email" not in both["ada"]


def test_the_ticked_ones_enter_together_paid_and_told(client, shop, db_session):
    org, players, ids, tags, tid = shop
    client.patch(f"/api/tournaments/{tid}", headers=org, json={"entry_fee_cents": 700})
    done = _add(client, org, tid, list(tags.values()), [ids["ada"], ids["carla"]], mark_paid=True)
    assert done.json() == {"added": 2, "waitlisted": 0, "skipped": 0}
    paid = db_session.query(Payment).join(Registration).filter(Registration.tournament_id == tid).all()
    assert [p.amount_cents for p in paid] == [700, 700] and {p.provider for p in paid} == {"cash"}
    bell = client.get("/api/notifications", headers=players["ada"]).json()["items"]
    assert bell[0]["kind"] == "registered"


def test_who_cannot_enter_says_why_and_is_skipped(client, shop):
    org, players, ids, tags, tid = shop
    everyone = list(tags.values())
    client.post(f"/api/tournaments/{tid}/registrations", headers=players["ada"], json={"wizards_account": "1"})
    slug = client.get("/api/organizations/mine", headers=org).json()["slug"]
    banned = client.post(f"/api/organizations/{slug}/suspensions", headers=org,
                         json={"user_id": ids["bruno"], "reason": "prova"})
    assert banned.status_code == 201, banned.text
    judge = client.post(f"/api/tournaments/{tid}/staff", headers=org, json={"email": _mail("carla"), "role": "judge"})
    assert judge.status_code in (200, 201), judge.text

    why = {name: p["blocked"] for name, p in _list(client, org, tid, *everyone).items()}
    assert why == {"ada": "already", "bruno": "suspended", "carla": "judge"}
    done = _add(client, org, tid, everyone, list(ids.values()))
    assert done.json() == {"added": 0, "waitlisted": 0, "skipped": 4}


def test_over_capacity_goes_to_the_waitlist_unpaid(client, shop, db_session):
    org, _, ids, tags, tid = shop
    client.patch(f"/api/tournaments/{tid}", headers=org, json={"capacity": 2, "entry_fee_cents": 700})
    done = _add(client, org, tid, list(tags.values()), list(ids.values()), mark_paid=True)
    assert done.json() == {"added": 2, "waitlisted": 1, "skipped": 1}   # Dino non porta tag
    assert db_session.query(Payment).join(Registration).filter(Registration.tournament_id == tid).count() == 2


def test_tags_and_tournaments_of_others_stay_theirs(client, shop):
    org, players, ids, tags, tid = shop
    other = _register_user(client, "tag-altro@example.com", role="organizer")
    _store(client, other, "Un altro negozio")
    mine = _tournament(client, other, "Serata altrui")
    url = f"/api/tournaments/{mine}/desk-players"
    assert client.get(url, headers=other, params={"tag_ids": tags["Nuovi"]}).status_code == 404
    assert _add(client, other, mine, [tags["Nuovi"]], [ids["ada"]]).status_code == 404
    assert _add(client, other, tid, [tags["Nuovi"]], [ids["ada"]]).status_code in (403, 404)
    assert client.get(f"/api/tournaments/{tid}/desk-players", headers=players["ada"],
                      params={"tag_ids": tags["Nuovi"]}).status_code == 403


def test_a_deleted_account_and_a_closed_tournament(client, shop, db_session):
    org, _, ids, tags, tid = shop
    db_session.get(User, ids["ada"]).is_active = False
    db_session.commit()
    assert list(_list(client, org, tid, tags["Habitué"])) == ["bruno"]
    db_session.get(Tournament, tid).status = TournamentStatus.CANCELLED
    db_session.commit()
    assert _add(client, org, tid, [tags["Habitué"]], [ids["bruno"]]).status_code == 409
