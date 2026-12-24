"""
test_forgotten_routes.py — Le rotte che nessun altro test chiama con successo.

Misurato il 24/12/2026: su 265 rotte, dieci non le provava nessuno e altre erano
provate solo quando rispondono di no. Qui si guarda che facciano il loro lavoro.
"""
import pytest

from tests.world import World


@pytest.fixture
def world(client, db_session):
    return World(client, db_session)


def test_my_history_has_the_place_and_the_points(world):
    rows = {row["tournament_id"]: row for row in world.call("GET", "/tournaments/me/history", "player")}
    assert rows[world.closed]["placement"] == 1 and rows[world.closed]["points"] == 3
    assert rows[world.closed]["record"] == "1/0/0"
    assert rows[world.open]["placement"] is None      # non è ancora cominciato
    assert world.draft not in rows


def test_the_player_card_has_everything_about_one_player(world):
    card = world.call("GET", f"/tournaments/{world.running}/player-card/{world.regs[0]}", "owner")
    assert card["registration"]["id"] == world.regs[0]
    assert card["payment"]["status"] == "paid" and card["decklist"]["raw_text"].startswith("4 Lightning Bolt")
    assert len(card["pairings"]) == 1 and len(card["penalties"]) == 1
    # Un iscritto di un altro torneo non si apre da qui.
    assert world.call("GET", f"/tournaments/{world.running}/player-card/{world.waiting}", "owner", ok=False).status_code == 404


def test_an_empty_setting_leaves_things_as_they_are(world):
    path = f"/tournaments/{world.open}/controls"
    before = world.call("PATCH", path, "owner", {"round_timer_minutes": 42, "refund_policy": "Fino al giorno prima"})
    after = world.call("PATCH", path, "owner", {"round_timer_minutes": None, "refund_policy": None, "pairings_public": None})
    assert after == before


def test_half_an_emoji_is_a_wrong_text_and_not_a_breakdown(world):
    answer = world.client.patch(f"/api/tournaments/{world.open}/controls", content='{"refund_policy": "\\ud83c"}',
                                headers={**world.owner, "Content-Type": "application/json"})
    assert answer.status_code == 422 and "simbolo" in answer.json()["detail"]


def test_deleting_a_team_frees_its_players(world):
    base = f"/tournaments/{world.teams}"
    reg = world.call("POST", f"{base}/walk-in", "owner", {"display_name": "Uno della squadra", "mark_paid": True})
    reg_id = reg.get("id") or reg["registration"]["id"]
    world.call("PUT", f"{base}/teams/{world.team}/seats/1", "owner", {"registration_id": reg_id})
    assert world.call("DELETE", f"{base}/teams/{world.team}", "owner") == []
    team = world.call("POST", f"{base}/teams", "owner", {"name": "Nuova"})[-1]
    world.call("PUT", f"{base}/teams/{team['id']}/seats/1", "owner", {"registration_id": reg_id})


def test_the_admin_reads_users_and_payments(world):
    users = world.call("GET", "/admin/users", "admin")
    assert {world.email("owner"), world.email("player")} <= {user["email"] for user in users}
    assert len(world.call("GET", "/admin/users?limit=2", "admin")) == 2
    assert world.payment in {payment["id"] for payment in world.call("GET", "/admin/payments", "admin")}
    assert "hash" not in str(users)


def test_the_test_alert_says_when_there_is_no_channel(world):
    answer = world.call("POST", "/admin/alerting/test", "admin", ok=False)
    assert answer.status_code == 400


def test_the_admin_opens_a_store(world):
    store = world.call("POST", "/organizations", "admin", {"name": "Negozio dell'admin"})
    assert store["slug"] == "negozio-dell-admin"
    assert world.call("GET", f"/organizations/{store['slug']}/profile")["organization"]["name"] == "Negozio dell'admin"
    again = world.client.post("/api/organizations", headers=world.admin, json={"name": "Negozio dell'admin"})
    assert again.status_code == 409


@pytest.mark.parametrize("name", [None, "", " ", "x", 5, ["a", "b"], {"a": 1}])
def test_a_store_with_a_strange_name_is_refused(world, name):
    from fastapi.testclient import TestClient

    from backend.app.main import app
    answer = TestClient(app, raise_server_exceptions=False).post("/api/organizations", headers=world.admin, json={"name": name})
    assert answer.status_code == 422


def test_disconnecting_stripe_sends_the_money_back_to_the_platform(world):
    from backend.app.models import Organization

    store = world.db.query(Organization).filter(Organization.slug == world.slug).one()
    store.stripe_account_id, store.stripe_charges_enabled = "acct_prova", True
    world.db.commit()
    world.call("DELETE", f"/organizations/{world.slug}/stripe", "owner")
    world.db.refresh(store)
    assert store.stripe_account_id == "" and store.stripe_charges_enabled is False


def test_a_ticket_is_closed_and_opened_again(world):
    base = f"/tickets/{world.ticket}"
    assert world.call("GET", base, "player")["status"] == "open"
    assert world.call("POST", f"{base}/close", "owner")["status"] == "closed"
    assert world.call("POST", f"{base}/messages", "player", {"body": "Ancora io"}, ok=False).status_code == 409
    assert world.call("POST", f"{base}/reopen", "player")["status"] == "open"
    assert world.call("POST", f"{base}/messages", "player", {"body": "Ancora io"})["messages"][-1]["body"] == "Ancora io"


def test_the_staff_of_an_event_is_listed_and_removed(world):
    base = f"/events/{world.event['id']}/staff"
    assert [row["id"] for row in world.call("GET", base, "owner")] == [world.event_staff]
    world.call("DELETE", f"{base}/{world.event_staff}", "owner")
    assert world.call("GET", base, "owner") == []


def test_day_two_says_who_went_through(world):
    world.call("POST", f"/tournaments/{world.running}/day2", "owner", {"registration_ids": [world.regs[0]]})
    rows = world.call("GET", f"/tournaments/{world.running}/day2/conversion", "owner")
    assert [(row["players"], row["day2"], row["conversion"]) for row in rows] == [(2, 1, 50.0)]


def test_the_check_in_of_one_player_goes_and_comes_back(world):
    reg = world.call("POST", f"/tournaments/{world.open}/walk-in", "owner", {"display_name": "Presente", "mark_paid": True})
    reg_id = reg.get("id") or reg["registration"]["id"]
    for value in ("true", "false"):
        world.call("PATCH", f"/tournaments/{world.open}/registrations/{reg_id}/check-in?checked_in={value}", "owner")
        rows = world.call("GET", f"/tournaments/{world.open}/registrations", "owner")
        rows = rows["items"] if isinstance(rows, dict) else rows
        assert next(row for row in rows if row["id"] == reg_id)["checked_in"] is (value == "true")


def test_the_locations_of_a_store_change_and_go(world):
    base = f"/organizations/{world.slug}/locations"
    changed = world.call("PUT", f"{base}/{world.location}", "owner", {"name": "Sede nuova", "city": "Bari"})
    assert (changed["name"], changed["city"]) == ("Sede nuova", "Bari")
    world.call("DELETE", f"{base}/{world.location}", "owner")
    assert world.location not in [row["id"] for row in world.call("GET", base)]


def test_the_public_api_opens_one_tournament_with_the_store_key(world):
    head = {"X-API-Key": world.api_key["key"]}
    for path in ("", "/players", "/pairings", "/standings"):
        answer = world.client.get(f"/api/v1/tournaments/{world.closed}{path}", headers=head)
        assert answer.status_code == 200, f"{path}: {answer.status_code} {answer.text[:200]}"
        assert "@example.com" not in answer.text
