"""
test_privacy.py — Chi può vedere cosa, e cosa sparisce con l'account.

Le liste si leggono a torneo concluso; l'email di una persona la vede solo chi
organizza un torneo a cui si è iscritta; eliminando l'account si lasciano i
tornei in calendario e spariscono anche le risposte ai moduli e gli ID.
"""
import json
from datetime import timedelta

from sqlalchemy import select

from backend.app.core.clock import local_today
from backend.app.models import (
    Payment,
    PaymentStatus,
    PlayerTagAssignment,
    Registration,
    RegistrationAnswer,
    Suspension,
    Tournament,
    User,
    UserRole,
)


def _user(client, email, role="player"):
    client.post("/api/auth/register", json={
        "email": email, "display_name": email.split("@")[0],
        "password": "supersecret123", "role": role,
    })
    login = client.post("/api/auth/login", json={"email": email, "password": "supersecret123"})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _id(db, email):
    return db.scalar(select(User.id).where(User.email == email))


def _owner(client, email, store):
    headers = _user(client, email, role="organizer")
    slug = client.post("/api/organizations/mine", headers=headers, json={"name": store}).json()["slug"]
    return headers, slug


def _tournament(client, headers, **extra):
    created = client.post("/api/tournaments", headers=headers, json={
        "name": "Serata", "format": "Modern",
        "starts_on": str(local_today() + timedelta(days=5)), "start_time": "20:00",
        "capacity": 16, "entry_fee_cents": 0, "currency": "EUR", "status": "published",
        "pay_at_event": True, "decklist_required": False, **extra,
    })
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _enroll(client, headers, tid, **extra):
    reg = client.post(f"/api/tournaments/{tid}/registrations", headers=headers, json=extra)
    assert reg.status_code == 201, reg.text
    return reg.json()


def _ask_allergies(client, headers, tid):
    fields = client.put(f"/api/tournaments/{tid}/fields", headers=headers,
                        json=[{"label": "Allergie", "kind": "text", "required": False}])
    assert fields.status_code == 200, fields.text
    return fields.json()[0]["id"]


def _registrations(client, headers, tid):
    return client.get(f"/api/tournaments/{tid}/registrations", headers=headers).json()


# ── Le liste ──────────────────────────────────────────────────


def test_decklists_stay_secret_until_the_tournament_is_over(client):
    org = _user(client, "secret-org@example.com", role="organizer")
    tid = _tournament(client, org, standings_public=True, decklists_public=True)
    for i in range(2):
        walk_in = client.post(f"/api/tournaments/{tid}/walk-in", headers=org, json={
            "email": f"secret-p{i}@example.com", "display_name": f"Secret {i}", "mark_paid": True})
        assert walk_in.status_code == 201, walk_in.text
    reg_id = walk_in.json()["id"]
    assert client.post(f"/api/tournaments/{tid}/registrations/{reg_id}/decklist", headers=org, json={
        "raw_text": "4 Lightning Bolt\n56 Mountain", "archetype": "Burn"}).status_code in (200, 201)

    def spied():
        body = client.get(f"/api/tournaments/{tid}/public-results").text
        return "Lightning Bolt" in body or "Burn" in body

    assert not spied(), "lista leggibile prima dell'inizio"
    started = client.post(f"/api/tournaments/{tid}/start", headers=org)
    assert started.status_code == 200, started.text
    assert not spied(), "lista leggibile durante il torneo"

    pairing = started.json()["pairings"][0]
    client.patch(f"/api/tournaments/{tid}/pairings/{pairing['id']}/result", headers=org,
                 json={"match_wins_a": 2, "match_wins_b": 0, "draws": 0})
    assert client.post(f"/api/tournaments/{tid}/close", headers=org).status_code == 200
    assert spied(), "a torneo concluso la lista è pubblica"


# ── L'email degli altri ───────────────────────────────────────


def test_a_tag_takes_only_the_stores_own_players(client, db_session):
    org, _ = _owner(client, "tag-own@example.com", "Negozio Tag")
    tid = _tournament(client, org)
    customer = _user(client, "tag-customer@example.com")
    _enroll(client, customer, tid)
    _user(client, "tag-stranger@example.com")
    customer_id, stranger_id = _id(db_session, "tag-customer@example.com"), _id(db_session, "tag-stranger@example.com")
    tag = client.post("/api/tags", headers=org, json={"name": "Nuovi", "color": "#3ba55d"}).json()

    assigned = client.post(f"/api/tags/{tag['id']}/players", headers=org,
                           json={"user_ids": [customer_id, stranger_id]})
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["player_count"] == 1
    players = client.get(f"/api/tags/{tag['id']}/players", headers=org)
    assert [p["id"] for p in players.json()] == [customer_id]
    assert "@example.com" not in players.text


def test_a_tag_takes_the_players_of_the_whole_store(client, db_session):
    """Anche quelli iscritti al torneo di un collega dello stesso negozio."""
    org, slug = _owner(client, "tag-boss@example.com", "Negozio Grande")
    tid = _tournament(client, org)
    _enroll(client, _user(client, "tag-regular@example.com"), tid)
    staff = _user(client, "tag-staff@example.com")
    assert client.post(f"/api/organizations/{slug}/members", headers=org, json={
        "email": "tag-staff@example.com", "role": "organizer"}).status_code == 201
    tag = client.post("/api/tags", headers=staff, json={"name": "Habitue", "color": "#3ba55d"})
    assert tag.status_code == 201, tag.text

    assigned = client.post(f"/api/tags/{tag.json()['id']}/players", headers=staff,
                           json={"user_ids": [_id(db_session, "tag-regular@example.com")]})
    assert assigned.json()["player_count"] == 1


def test_a_suspension_by_id_is_only_for_the_stores_own_players(client, db_session):
    org, slug = _owner(client, "susp-own@example.com", "Negozio Sospensioni")
    tid = _tournament(client, org)
    _enroll(client, _user(client, "susp-customer@example.com"), tid)
    _user(client, "susp-stranger@example.com")

    def suspend(email):
        return client.post(f"/api/organizations/{slug}/suspensions", headers=org, json={
            "user_id": _id(db_session, email), "reason": "Comportamento scorretto"})

    refused = suspend("susp-stranger@example.com")
    assert refused.status_code == 404
    assert "susp-stranger" not in refused.text
    assert suspend("susp-customer@example.com").status_code == 201


# ── L'account eliminato ───────────────────────────────────────


def _delete_account(client, headers):
    deleted = client.delete("/api/auth/me", headers=headers)
    assert deleted.status_code == 200, deleted.text


def test_a_deleted_account_gives_its_seat_back(client, db_session):
    org = _user(client, "seat-org@example.com", role="organizer")
    tid = _tournament(client, org, capacity=2)
    leaving = _user(client, "seat-leaving@example.com")
    _enroll(client, leaving, tid)
    _enroll(client, _user(client, "seat-staying@example.com"), tid)
    waiting = _enroll(client, _user(client, "seat-waiting@example.com"), tid)
    assert waiting["waitlisted"] is True

    _delete_account(client, leaving)

    db_session.expire_all()
    names = {r["player"]["display_name"]: r["waitlisted"] for r in _registrations(client, org, tid)}
    assert names == {"seat-staying": False, "seat-waiting": False}


def test_a_deleted_account_that_paid_asks_its_money_back(client, db_session):
    org = _user(client, "paid-org@example.com", role="organizer")
    tid = _tournament(client, org, entry_fee_cents=1500)
    leaving = _user(client, "paid-leaving@example.com")
    reg = _enroll(client, leaving, tid, payment_method="at_event")
    client.post(f"/api/tournaments/{tid}/registrations/{reg['id']}/mark-paid", headers=org)

    _delete_account(client, leaving)

    db_session.expire_all()
    registration = db_session.get(Registration, reg["id"])
    assert registration.dropped is True
    payment = db_session.scalar(select(Payment).where(Payment.registration_id == reg["id"]))
    assert payment.status == PaymentStatus.REFUND_REQUESTED


def test_who_had_already_dropped_out_does_not_ask_again(client, db_session):
    """Ritirato dall'organizzatore, che la quota l'ha tenuta: resta come ha deciso lui."""
    org = _user(client, "kept-org@example.com", role="organizer")
    tid = _tournament(client, org, entry_fee_cents=1500)
    leaving = _user(client, "kept-leaving@example.com")
    reg = _enroll(client, leaving, tid, payment_method="at_event")
    client.post(f"/api/tournaments/{tid}/registrations/{reg['id']}/mark-paid", headers=org)
    client.patch(f"/api/tournaments/{tid}/registrations/{reg['id']}/drop?dropped=true", headers=org)

    _delete_account(client, leaving)

    db_session.expire_all()
    payment = db_session.scalar(select(Payment).where(Payment.registration_id == reg["id"]))
    assert payment.status == PaymentStatus.PAID


def test_a_deleted_account_leaves_the_tournament_being_played(client, db_session):
    org = _user(client, "live-org@example.com", role="organizer")
    tid = _tournament(client, org)
    players = [_user(client, f"live-p{i}@example.com") for i in range(4)]
    regs = [_enroll(client, p, tid) for p in players]
    for reg in regs:
        client.post(f"/api/tournaments/{tid}/registrations/{reg['id']}/mark-paid", headers=org)
    assert client.post(f"/api/tournaments/{tid}/start", headers=org).status_code == 200

    _delete_account(client, players[0])

    db_session.expire_all()
    assert db_session.get(Registration, regs[0]["id"]).dropped is True


def test_a_deleted_account_leaves_no_answers_and_no_ids(client, db_session):
    org = _user(client, "gone-org@example.com", role="organizer")
    admin = _user(client, "gone-admin@example.com", role="organizer")
    db_session.scalar(select(User).where(User.email == "gone-admin@example.com")).role = UserRole.ADMIN
    db_session.commit()
    tid = _tournament(client, org)
    field_id = _ask_allergies(client, org, tid)
    parent = _user(client, "gone-parent@example.com")
    child = client.post("/api/admin/profiles", headers=admin, json={
        "guardian_email": "gone-parent@example.com", "display_name": "Sara"}).json()
    as_child = {**parent, "X-Act-As": str(child["id"])}
    regs = [
        _enroll(client, headers, tid, wizards_account="W-SEGRETO", answers={str(field_id): "Arachidi"})
        for headers in (parent, as_child)
    ]
    # Già giocato: la riga resta, per la classifica, ma senza dati personali.
    db_session.get(Tournament, tid).status = "completed"
    db_session.commit()

    _delete_account(client, parent)

    db_session.expire_all()
    for reg in regs:
        row = db_session.get(Registration, reg["id"])
        assert (row.wizards_account, row.game_handle, row.dropped) == ("", "", False)
    assert db_session.scalars(select(RegistrationAnswer)).all() == []


def test_a_deleted_account_loses_its_tags(client, db_session):
    org, _ = _owner(client, "untag-org@example.com", "Negozio Etichette")
    tid = _tournament(client, org)
    player = _user(client, "untag-player@example.com")
    _enroll(client, player, tid)
    tag = client.post("/api/tags", headers=org, json={"name": "Nuovi", "color": "#3ba55d"}).json()
    client.post(f"/api/tags/{tag['id']}/players", headers=org,
                json={"user_ids": [_id(db_session, "untag-player@example.com")]})

    _delete_account(client, player)
    assert db_session.scalars(select(PlayerTagAssignment)).all() == []


def test_a_past_tournament_is_left_alone(client, db_session):
    """Pubblicato e mai avviato, già passato: nessuno viene promosso dalla coda."""
    org = _user(client, "past-org@example.com", role="organizer")
    tid = _tournament(client, org, capacity=2)
    leaving = _user(client, "past-leaving@example.com")
    _enroll(client, leaving, tid)
    _enroll(client, _user(client, "past-staying@example.com"), tid)
    waiting = _enroll(client, _user(client, "past-waiting@example.com"), tid)
    db_session.get(Tournament, tid).starts_on = local_today() - timedelta(days=3)
    db_session.commit()

    _delete_account(client, leaving)

    db_session.expire_all()
    assert db_session.get(Registration, waiting["id"]).waitlisted is True


def test_the_export_has_everything_of_the_parent_and_of_the_child(client, db_session):
    org = _user(client, "exp-org@example.com", role="organizer")
    admin = _user(client, "exp-admin@example.com", role="organizer")
    db_session.scalar(select(User).where(User.email == "exp-admin@example.com")).role = UserRole.ADMIN
    db_session.commit()
    tid = _tournament(client, org, entry_fee_cents=1500)
    field_id = _ask_allergies(client, org, tid)
    parent = _user(client, "exp-parent@example.com")
    child = client.post("/api/admin/profiles", headers=admin, json={
        "guardian_email": "exp-parent@example.com", "display_name": "Sara"}).json()
    as_child = {**parent, "X-Act-As": str(child["id"])}
    for headers, answer in ((parent, "Arachidi"), (as_child, "Lattosio")):
        reg = _enroll(client, headers, tid, payment_method="at_event", wizards_account="W-1",
                      answers={str(field_id): answer})
        client.post(f"/api/tournaments/{tid}/registrations/{reg['id']}/mark-paid", headers=org)
    ticket = client.post("/api/tickets", headers=parent, json={
        "scope": "admin", "subject": "Non vedo il torneo", "body": "Aiuto, per favore"})
    assert ticket.status_code == 201, ticket.text

    export = client.get("/api/auth/me/export", headers=parent).json()
    mine, = export["registrations"]
    assert mine["tournament"] == "Serata"
    assert mine["answers"] == [{"question": "Allergie", "answer": "Arachidi"}]
    assert mine["payment"]["amount_cents"] == 1500
    childs, = export["managed_profiles"][0]["registrations"]
    assert childs["answers"] == [{"question": "Allergie", "answer": "Lattosio"}]
    assert export["managed_profiles"][0]["tournaments"] == [tid]
    sent, = export["tickets"]
    assert sent["subject"] == "Non vedo il torneo"
    assert [(m["from_me"], m["body"]) for m in sent["messages"]] == [(True, "Aiuto, per favore")]
    assert "exp-org" not in json.dumps(export)


def test_the_export_has_tags_and_suspensions_and_deleting_forgets_why(client, db_session):
    org, slug = _owner(client, "said-org@example.com", "Negozio Severo")
    tid = _tournament(client, org)
    player = _user(client, "said-player@example.com")
    _enroll(client, player, tid)
    person = _id(db_session, "said-player@example.com")
    tag = client.post("/api/tags", headers=org, json={"name": "Nuovi", "color": "#3ba55d"}).json()
    client.post(f"/api/tags/{tag['id']}/players", headers=org, json={"user_ids": [person]})
    made = client.post(f"/api/organizations/{slug}/suspensions", headers=org,
                       json={"user_id": person, "reason": "Lite con Mario"})
    assert made.status_code == 201, made.text

    export = client.get("/api/auth/me/export", headers=player).json()
    assert [(t["store"], t["tag"]) for t in export["store_tags"]] == [("Negozio Severo", "Nuovi")]
    assert [(s["store"], s["until"], s["lifted_at"]) for s in export["suspensions"]] == [("Negozio Severo", None, None)]
    # Il motivo lo dice il negozio, come nell'avviso di chi prova a iscriversi.
    assert "Mario" not in json.dumps(export)

    _delete_account(client, player)
    assert [s.reason for s in db_session.scalars(select(Suspension))] == [""]
