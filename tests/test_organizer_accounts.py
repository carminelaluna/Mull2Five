"""
test_organizer_accounts.py — Chi si registra sceglie se gioca o organizza; un admin abilita o toglie dopo.
"""
from datetime import timedelta

import pytest

from backend.app.core.clock import local_today
from backend.app.core.config import get_settings
from backend.app.models import User, UserRole
from backend.app.security import signup_role


def _login(client, email, role="player"):
    client.post("/api/auth/register", json={
        "email": email, "display_name": email.split("@")[0], "password": "supersecret123", "role": role,
    })
    token = client.post("/api/auth/login", json={"email": email, "password": "supersecret123"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _admin(client, db_session):
    headers = _login(client, "org-admin@example.com")
    db_session.query(User).filter_by(email="org-admin@example.com").one().role = UserRole.ADMIN
    db_session.commit()
    return headers


@pytest.mark.parametrize("env", ["production", "staging", "development"])
def test_whoever_signs_up_chooses_player_or_organizer(monkeypatch, env):
    monkeypatch.setattr(get_settings(), "app_env", env)
    assert signup_role("organizer") == UserRole.ORGANIZER
    assert signup_role("player") == UserRole.PLAYER
    # Admin non si diventa dalla registrazione, qualunque cosa mandi chi la chiama.
    assert signup_role("admin") == UserRole.PLAYER
    assert signup_role("") == UserRole.PLAYER


def test_an_organizer_names_the_store_after_signing_up(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "app_env", "production")
    headers = _login(client, "nuovo-org@example.com", role="organizer")
    assert client.get("/api/auth/me", headers=headers).json()["role"] == "organizer"
    assert client.get("/api/organizations/mine", headers=headers).status_code == 404

    store = client.post("/api/organizations/mine", headers=headers, json={"name": "La Tana", "city": "Roma"})
    assert store.status_code == 201, store.text
    assert store.json()["name"] == "La Tana" and store.json()["my_role"] == "owner"
    assert _tournament(client, headers).json()["organization_name"] == "La Tana"


def test_an_organizer_can_skip_the_name_and_change_it_later(client):
    headers = _login(client, "mario-nome@example.com", role="organizer")
    assert _tournament(client, headers).json()["organization_name"] == "mario-nome"

    slug = client.get("/api/organizations/mine", headers=headers).json()["slug"]
    renamed = client.patch(f"/api/organizations/{slug}", headers=headers, json={"name": "La Tana"})
    assert renamed.status_code == 200 and renamed.json()["name"] == "La Tana"
    mine = client.get("/api/tournaments/mine?working=true", headers=headers).json()
    assert [t["organization_name"] for t in mine] == ["La Tana"]


def test_an_admin_enables_an_organizer(client, db_session):
    admin = _admin(client, db_session)
    player = _login(client, "negozio@example.com")
    assert client.get("/api/organizations/mine", headers=player).status_code == 403

    enabled = client.post("/api/admin/organizers", headers=admin, json={"email": "Negozio@Example.com"})
    assert enabled.status_code == 200, enabled.text
    assert enabled.json()["role"] == "organizer"
    assert client.get("/api/organizations/mine", headers=player).status_code != 403

    again = client.post("/api/admin/organizers", headers=admin, json={"email": "negozio@example.com"})
    assert again.status_code == 409
    # Un admin resta admin.
    assert client.post("/api/admin/organizers", headers=admin,
                       json={"email": "org-admin@example.com"}).status_code == 409
    assert client.post("/api/admin/organizers", headers=admin,
                       json={"email": "nessuno@example.com"}).status_code == 404


def test_only_an_admin_can(client):
    organizer = _login(client, "altro-org@example.com", role="organizer")
    _login(client, "amico@example.com")
    assert client.post("/api/admin/organizers", headers=organizer,
                       json={"email": "amico@example.com"}).status_code == 403


def _tournament(client, headers, name="Serata"):
    res = client.post("/api/tournaments", headers=headers, json={
        "name": name, "format": "Modern", "starts_on": str(local_today() + timedelta(days=3)), "capacity": 8,
        "entry_fee_cents": 0, "currency": "EUR", "status": "published", "pay_at_event": True,
    })
    return res


def _user_id(db_session, email):
    return db_session.query(User).filter_by(email=email).one().id


def test_the_admin_sees_who_can_organize(client, db_session):
    admin = _admin(client, db_session)
    organizer = _login(client, "elenco-org@example.com", role="organizer")
    _login(client, "elenco-giocatore@example.com")
    assert _tournament(client, organizer).status_code == 201

    rows = client.get("/api/admin/organizers", headers=admin).json()
    assert [(r["email"], r["tournaments"], r["open_tournaments"]) for r in rows] == [("elenco-org@example.com", 1, 1)]
    assert client.get("/api/admin/organizers", headers=organizer).status_code == 403


def test_back_to_player_stops_everything(client, db_session):
    admin = _admin(client, db_session)
    organizer = _login(client, "ex-org@example.com", role="organizer")
    tid = _tournament(client, organizer).json()["id"]
    uid = _user_id(db_session, "ex-org@example.com")

    # Con un torneo aperto che non gestisce nessun altro no: gli iscritti resterebbero soli.
    blocked = client.delete(f"/api/admin/organizers/{uid}", headers=admin)
    assert blocked.status_code == 409 and "tornei aperti" in blocked.json()["detail"]
    assert client.delete(f"/api/admin/organizers/{uid}", headers=organizer).status_code == 403

    slug = client.get("/api/organizations/mine", headers=organizer).json()["slug"]
    _login(client, "socio@example.com", role="organizer")
    assert client.post(f"/api/organizations/{slug}/members", headers=organizer,
                       json={"email": "socio@example.com", "role": "organizer"}).status_code == 201
    # Nemmeno l'unico titolare: chi resta nello staff non potrebbe creare tornei.
    alone = client.delete(f"/api/admin/organizers/{uid}", headers=admin)
    assert alone.status_code == 409 and "unico titolare" in alone.json()["detail"]
    partner_id = _user_id(db_session, "socio@example.com")
    assert client.patch(f"/api/organizations/{slug}/members/{partner_id}", headers=admin,
                        json={"role": "owner"}).status_code == 200
    removed = client.delete(f"/api/admin/organizers/{uid}", headers=admin)
    assert removed.status_code == 200 and removed.json()["role"] == "player"

    # La sessione di prima non vale più, e quella nuova è da giocatore.
    assert client.get("/api/auth/me", headers=organizer).status_code == 401
    player = _login(client, "ex-org@example.com")
    assert _tournament(client, player).status_code == 403
    assert client.get(f"/api/tournaments/{tid}/my-role", headers=player).json()["role"] == "none"
    assert client.get("/api/tournaments/mine?working=true", headers=player).json() == []
    assert client.post(f"/api/tournaments/{tid}/staff", headers=player,
                       json={"email": "socio@example.com", "role": "judge"}).status_code == 404
    # Il socio continua a gestirlo.
    partner = _login(client, "socio@example.com")
    assert client.get(f"/api/tournaments/{tid}/my-role", headers=partner).json()["role"] == "organizer"

    # Se torna organizzatore ritrova tutto.
    assert client.post("/api/admin/organizers", headers=admin, json={"email": "ex-org@example.com"}).status_code == 200
    assert client.get(f"/api/tournaments/{tid}/my-role", headers=player).json()["role"] == "organizer"


def test_a_player_who_owned_an_event_does_not_manage_it(client, db_session):
    admin = _admin(client, db_session)
    organizer = _login(client, "weekend-org@example.com", role="organizer")
    event = client.post("/api/events", headers=organizer, json={
        "name": "Weekend", "starts_on": str(local_today() + timedelta(days=9))}).json()
    uid = _user_id(db_session, "weekend-org@example.com")
    assert client.delete(f"/api/admin/organizers/{uid}", headers=admin).status_code == 200

    player = _login(client, "weekend-org@example.com")
    assert client.get(f"/api/events/{event['id']}/role", headers=player).json()["role"] != "organizer"
    assert client.post("/api/events", headers=player, json={
        "name": "Altro", "starts_on": str(local_today() + timedelta(days=9))}).status_code == 403
    assert client.post("/api/seasons", headers=player, json={"name": "Lega"}).status_code == 403


def test_only_organizers_go_back_to_player(client, db_session):
    admin = _admin(client, db_session)
    _login(client, "gia-giocatore@example.com")
    for email in ("gia-giocatore@example.com", "org-admin@example.com"):
        assert client.delete(f"/api/admin/organizers/{_user_id(db_session, email)}", headers=admin).status_code == 409
    assert client.delete("/api/admin/organizers/999999", headers=admin).status_code == 404


def test_answers_to_a_logged_in_account_are_never_cached(client):
    """Sullo stesso computer può entrare un altro account: niente deve restargli."""
    headers = _login(client, "cache@example.com")
    assert client.get("/api/tournaments/mine", headers=headers).headers["cache-control"] == "no-store"
    assert "cache-control" not in client.get("/api/tournaments").headers


# ── Il modulo "Chiedi di organizzare" ─────────────────────────

REQUEST = {"store_name": "La Tana", "city": "Roma", "message": "Modern il venerdì"}


def _ask(client, headers, **changes):
    return client.post("/api/tickets/organizer-request", headers=headers, json={**REQUEST, **changes})


def test_a_player_asks_and_an_admin_accepts(client, db_session, monkeypatch):
    mails = []
    monkeypatch.setattr("backend.app.services.notifications.send_email",
                        lambda to, subject, *rest, **kw: mails.append((to, subject)))
    admin = _admin(client, db_session)
    player = _login(client, "chiede@example.com")

    asked = _ask(client, player)
    assert asked.status_code == 201, asked.text
    ticket = asked.json()
    assert ticket["kind"] == "organizer" and ticket["scope"] == "admin"
    assert ticket["subject"] == "Account organizzatore: La Tana"
    assert ticket["messages"][0]["body"] == "Negozio o gruppo: La Tana\nCittà: Roma\n\nModern il venerdì"
    assert mails == [("org-admin@example.com", "Nuova segnalazione: Account organizzatore: La Tana")]
    assert [t["id"] for t in client.get("/api/tickets/inbox", headers=admin).json()] == [ticket["id"]]
    # Chiedere non basta, e una seconda richiesta aspetta la prima.
    assert client.get("/api/auth/me", headers=player).json()["role"] == "player"
    assert _ask(client, player).status_code == 409

    done = client.post(f"/api/tickets/{ticket['id']}/approve", headers=admin)
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "closed" and "Ora puoi organizzare" in done.json()["messages"][-1]["body"]
    assert mails[1:] == [("chiede@example.com", "Ora puoi organizzare tornei")]
    bell = client.get("/api/notifications", headers=player).json()["items"]
    assert [n["kind"] for n in bell] == ["ticket_reply"]
    # La sessione aperta resta buona, e il token rinnovato ha il ruolo nuovo.
    renewed = client.post("/api/auth/refresh", headers=player).json()["access_token"]
    assert _tournament(client, {"Authorization": f"Bearer {renewed}"}).status_code == 201
    assert client.post(f"/api/tickets/{ticket['id']}/approve", headers=admin).status_code == 409


def test_only_an_admin_accepts_and_only_a_request(client, db_session):
    admin = _admin(client, db_session)
    organizer = _login(client, "curioso@example.com", role="organizer")
    player = _login(client, "furbo@example.com")
    ticket = _ask(client, player).json()
    for headers in (player, organizer):
        assert client.post(f"/api/tickets/{ticket['id']}/approve", headers=headers).status_code == 403

    plain = client.post("/api/tickets", headers=player, json={
        "scope": "admin", "kind": "organizer", "subject": "Ciao", "body": "Una domanda"}).json()
    assert plain["kind"] == "general"
    assert client.post(f"/api/tickets/{plain['id']}/approve", headers=admin).status_code == 409
    assert client.get("/api/auth/me", headers=player).json()["role"] == "player"


def test_who_cannot_ask(client, db_session):
    admin = _admin(client, db_session)
    organizer = _login(client, "gia-org@example.com", role="organizer")
    assert _ask(client, organizer).status_code == 409
    assert _ask(client, admin).status_code == 409
    parent = _login(client, "genitore-org@example.com")
    child = client.post("/api/admin/profiles", headers=admin, json={
        "guardian_email": "genitore-org@example.com", "display_name": "Sara"}).json()
    assert _ask(client, {**parent, "X-Act-As": str(child["id"])}).status_code == 409
    assert _ask(client, parent, store_name=" ").status_code == 422
    assert client.post("/api/tickets/organizer-request", json=REQUEST).status_code == 401


def test_a_refused_request_can_be_sent_again(client, db_session):
    admin = _admin(client, db_session)
    player = _login(client, "riprova@example.com")
    first = _ask(client, player).json()
    client.post(f"/api/tickets/{first['id']}/messages", headers=admin, json={"body": "Dicci di più"})
    client.post(f"/api/tickets/{first['id']}/close", headers=admin)
    assert client.post(f"/api/tickets/{first['id']}/approve", headers=admin).status_code == 409
    second = _ask(client, player, message="")
    assert second.status_code == 201 and second.json()["messages"][0]["body"].endswith("Città: Roma")

    # Abilitato dal back-office con l'email: la richiesta in sospeso si chiude lo stesso.
    assert client.post("/api/admin/organizers", headers=admin,
                       json={"email": "riprova@example.com"}).status_code == 200
    mine = {t["id"]: t["status"] for t in client.get("/api/tickets/mine", headers=player).json()}
    assert mine == {first["id"]: "closed", second.json()["id"]: "closed"}


def test_a_deleted_account_is_not_enabled(client, db_session):
    admin = _admin(client, db_session)
    player = _login(client, "sparito@example.com")
    ticket = _ask(client, player).json()
    assert client.delete("/api/auth/me", headers=player).status_code == 200
    assert client.post(f"/api/tickets/{ticket['id']}/approve", headers=admin).status_code == 409


def _delete(client, headers, email):
    return client.post("/api/admin/accounts/delete", headers=headers, json={"email": email})


def test_an_admin_deletes_an_account_on_request(client, db_session):
    """Chi non riesce più ad accedere scrive, e l'admin elimina: come se lo facesse da sé."""
    admin = _admin(client, db_session)
    person = _login(client, "chiede@example.com")
    user_id = _user_id(db_session, "chiede@example.com")
    child = client.post("/api/admin/profiles", headers=admin, json={
        "guardian_email": "chiede@example.com", "display_name": "Luca Rossi"}).json()["id"]

    assert _delete(client, admin, "Chiede@Example.com").status_code == 204
    db_session.expire_all()
    for gone in (user_id, child):
        user = db_session.get(User, gone)
        assert (user.display_name, user.is_active) == ("Utente eliminato", False)
        assert user.email == f"deleted-{gone}@anon.invalid"
    assert client.get("/api/auth/me", headers=person).status_code == 401
    assert _delete(client, admin, "chiede@example.com").status_code == 404


def test_only_an_admin_deletes_and_never_an_admin(client, db_session):
    admin = _admin(client, db_session)
    player = _login(client, "resta@example.com")
    organizer = _login(client, "resta-org@example.com", role="organizer")
    for who in (player, organizer):
        assert _delete(client, who, "resta@example.com").status_code == 403
    assert _delete(client, {}, "resta@example.com").status_code == 401
    assert _delete(client, admin, "org-admin@example.com").status_code == 409
    assert client.get("/api/auth/me", headers=player).status_code == 200
