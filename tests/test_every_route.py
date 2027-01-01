"""
test_every_route.py — Le regole che valgono per TUTTA l'API, rotta per rotta.

L'elenco viene dall'API stessa: una rotta nuova è provata dal giorno in cui nasce,
anche se nessuno le ha scritto un test. Se è pubblica o è per chi gioca va dichiarata
qui sotto; altrimenti deve rispondere no a chi non c'entra.
"""
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from tests.world import World, routes, valid_body

ROUTES = routes(app)
NAMES = [f"{method} {path}" for method, path, _ in ROUTES]
DETAILS = {f"{method} {path}": details for method, path, details in ROUTES}

# Si aprono senza essere entrati. Una rotta nuova che finisce qui è una scelta, non una svista.
PUBLIC = {
    "GET /", "GET /health",
    "POST /api/auth/register", "POST /api/auth/login", "POST /api/auth/forgot-password", "POST /api/auth/reset-password",
    "POST /api/auth/confirm-email", "GET /api/auth/rules", "POST /api/auth/google/start", "POST /api/auth/google/finish",
    "POST /api/auth/google/app/finish", "POST /api/auth/google/complete", "POST /api/auth/google/app/complete",
    "GET /api/tournaments", "GET /api/tournaments/by-ref/{ref}", "GET /api/tournaments/by-ref/{ref}/detail",
    "GET /api/tournaments/{tournament_id}", "GET /api/tournaments/{tournament_id}/public-meta",
    "GET /api/tournaments/{tournament_id}/public-bracket", "GET /api/tournaments/{tournament_id}/public-results",
    "GET /api/tournaments/{tournament_id}/public-display", "GET /api/tournaments/{tournament_id}/fields",
    "GET /api/tournaments/{tournament_id}/entry-options",
    "GET /api/tournaments/{tournament_id}/teams", "GET /api/tournaments/{tournament_id}/team-standings",
    "GET /api/tournaments/{tournament_id}/pods", "GET /api/tournaments/{tournament_id}/ical",
    "GET /api/tournaments/{tournament_id}/registration-qr.{kind}", "GET /api/tournaments/calendar/feed.ics",
    "GET /api/tournaments/players/{public_id}/public-history",
    "GET /api/payments/options", "POST /api/payments/sandbox/{payment_id}/complete",
    "POST /api/payments/stripe/webhook", "POST /api/payments/paypal/webhook",
    "GET /api/seasons", "GET /api/seasons/public", "GET /api/seasons/by-slug/{slug}", "GET /api/seasons/{season_id}/leaderboard",
    "GET /api/push/vapid-key", "GET /api/organizations", "GET /api/organizations/current",
    "GET /api/organizations/{slug}/profile", "GET /api/organizations/{slug}/locations",
    "GET /api/organizations/{slug}/calendar.ics", "GET /api/organizations/{slug}/widget.html",
    "GET /api/events/public", "GET /api/events/by-slug/{slug}", "GET /api/games", "GET /api/cities", "GET /api/site/legal",
    "GET /api/decks/names", "POST /api/cards/lookup", "POST /api/analytics/hit",
    "GET /api/decklists", "GET /api/decklists/meta", "GET /api/decklists/matchups", "GET /api/decklists/{decklist_id}",
}

# Basta un account, e ognuno vede solo le cose sue.
OWN_THINGS = {
    "GET /api/tournaments/me/registrations", "GET /api/tournaments/me/history", "GET /api/tournaments/me/elo",
    "GET /api/tournaments/mine",
    "GET /api/tournaments/{tournament_id}/standings", "GET /api/tournaments/{tournament_id}/rounds",
    "GET /api/tournaments/{tournament_id}/bracket", "GET /api/tournaments/{tournament_id}/my-role",
    "POST /api/tournaments/{tournament_id}/registrations", "POST /api/tournaments/{tournament_id}/my-registration/abandon-payment",
    "GET /api/seasons/me/standings", "GET /api/organizations/memberships", "GET /api/events/{event_id}/role",
    "GET /api/organizations/following", "PUT /api/organizations/{slug}/follow", "DELETE /api/organizations/{slug}/follow",
    "GET /api/tickets/mine", "GET /api/tickets/inbox", "POST /api/tickets", "POST /api/tickets/organizer-request",
    "GET /api/decks", "POST /api/decks", "POST /api/decks/validate", "GET /api/cards/search",
}
OWN_PREFIXES = (" /api/auth/", " /api/notifications", " /api/push/")

# In più, per chi è iscritto a quel torneo o ha scritto quella segnalazione.
PLAYERS_THINGS = {
    "GET /api/tournaments/{tournament_id}/my-pairings", "GET /api/tournaments/{tournament_id}/my-registration",
    "PATCH /api/tournaments/{tournament_id}/self-check-in", "POST /api/tournaments/{tournament_id}/my-registration/drop",
    "POST /api/tournaments/{tournament_id}/my-registration/cancel", "PUT /api/tournaments/{tournament_id}/my-publisher-id",
    "PUT /api/tournaments/{tournament_id}/my-handle", "GET /api/tournaments/{tournament_id}/decklist",
    "POST /api/tournaments/{tournament_id}/decklist", "GET /api/tournaments/{tournament_id}/announcements",
    "POST /api/tournaments/{tournament_id}/checkout", "POST /api/tournaments/{tournament_id}/refund-request",
    "PATCH /api/tournaments/{tournament_id}/pairings/{pairing_id}/player-result",
    "POST /api/tournaments/{tournament_id}/pairings/{pairing_id}/player-result/confirm",
    "POST /api/tournaments/{tournament_id}/pairings/{pairing_id}/player-result/reject",
    "POST /api/tournaments/{tournament_id}/pairings/{pairing_id}/judge-call",
    "DELETE /api/tournaments/{tournament_id}/pairings/{pairing_id}/judge-call",
    "GET /api/tickets/{ticket_id}", "POST /api/tickets/{ticket_id}/messages", "POST /api/tickets/{ticket_id}/close",
    "POST /api/tickets/{ticket_id}/reopen", "PUT /api/decks/{deck_id}", "DELETE /api/decks/{deck_id}",
}

# Le cose che ogni organizzatore ha per sé: il rivale apre le sue, non quelle degli altri.
ORGANIZERS_OWN = {
    "GET /api/tournaments/warnings/mine", "GET /api/tournaments/reports/mine", "GET /api/tournaments/templates",
    "POST /api/tournaments", "POST /api/seasons", "GET /api/seasons/mine", "GET /api/organizations/mine",
    "POST /api/organizations/mine", "GET /api/tags", "POST /api/tags", "POST /api/events", "GET /api/events/mine",
}

# Dove la forma da sola non basta a farsi accettare: quello che serve in più.
QUERY = {
    "PATCH /api/tournaments/{tournament_id}/registrations/{registration_id}/check-in": {"checked_in": "true"},
    "PATCH /api/tournaments/{tournament_id}/registrations/{registration_id}/drop": {"dropped": "true"},
    "GET /api/tournaments/{tournament_id}/desk-players": {"tag_ids": 1},
}


def body_for(name, world):
    ready = {
        "POST /api/tournaments/{tournament_id}/rounds/by-hand": {"number": 2, "pairings": [
            {"table_number": 1, "player_a_registration_id": world.regs[0], "player_b_registration_id": world.regs[1]}]},
        "POST /api/tournaments/{tournament_id}/registrations/bulk-check-in": {"registration_ids": world.regs},
        "POST /api/tournaments/{tournament_id}/registrations/bulk-drop": {"registration_ids": world.regs},
        "POST /api/tournaments/{tournament_id}/repeat": {"frequency": "weekly", "count": 2},
        "POST /api/tournaments/{tournament_id}/repeat/preview": {"frequency": "weekly", "count": 2},
        "POST /api/tournaments/{tournament_id}/discount-codes": {"code": "NUOVO", "percent_off": 10},
        "POST /api/tournaments/{tournament_id}/entry-options": {"name": "Con il tappetino", "price_cents": 3000},
        "POST /api/tournaments/{tournament_id}/desk-players": {"user_ids": [world.user_ids["player"]], "tag_ids": [world.tag]},
        "POST /api/tournaments/import-schedule": {"csv_text": "nome,data\nSerata,2030-01-01"},
        "POST /api/seasons/{season_id}/tournaments": {"tournament_ids": [world.open]},
        "POST /api/organizations/{slug}/suspensions": {"reason": "Una prova", "user_id": world.user_ids["player"]},
        "POST /api/tags/{tag_id}/players": {"user_ids": [world.user_ids["player"]]},
        "POST /api/tournaments/templates": {"name": "Copiato", "from_tournament_id": world.open},
    }
    ready["PUT /api/tournaments/{tournament_id}/rounds/{round_id}/pairings"] = ready[
        "POST /api/tournaments/{tournament_id}/rounds/by-hand"]
    # Punteggio o posto di chi ha vinto: nessuno dei due è obbligatorio da solo, ma uno serve.
    if name.startswith("PATCH ") and name.endswith(("/result", "/correct", "/player-result")):
        return {"match_wins_a": 2, "match_wins_b": 0}
    return ready.get(name) or valid_body(app, DETAILS[name])


@pytest.fixture
def world(client, db_session):
    return World(client, db_session)


@pytest.fixture
def server(world):
    """Come `client`, ma un guasto arriva come 500 invece di fermare il test."""
    return TestClient(app, raise_server_exceptions=False)


def ask(server, world, name, who):
    method, path = name.split(" ")
    return server.request(method, world.fill(path), headers=world.people.get(who, {}), json=body_for(name, world),
                          params=QUERY.get(name))


def owns(name):
    return name in OWN_THINGS or any(prefix in name for prefix in OWN_PREFIXES)


def test_the_lists_above_name_only_routes_that_exist():
    assert not (PUBLIC | OWN_THINGS | PLAYERS_THINGS | ORGANIZERS_OWN) - set(NAMES)


def test_without_an_account_only_the_public_routes_answer(server, world):
    wrong = []
    for name in NAMES:
        status = ask(server, world, name, None).status_code
        if (status == 401) == (name in PUBLIC):
            wrong.append(f"{name}: {status}, {'è dichiarata pubblica' if name in PUBLIC else 'doveva essere 401'}")
    assert not wrong, "\n".join(wrong)


def test_a_made_up_token_is_worth_nothing(server, world, db_session):
    # Mille richieste che non toccano il database: su un PC lento passano i 60 secondi dopo cui
    # PostgreSQL chiude una transazione ferma, e quella aperta da `world` lo resterebbe fino in fondo.
    db_session.close()
    # L'ultimo è un token vero nella forma, che dice di non aver bisogno di firma.
    for token in ("", "x", "a.b.c", "null", "eyJhbGciOiJub25lIn0.eyJzdWIiOiIxIn0."):
        for name in NAMES:
            if name in PUBLIC:
                continue
            method, path = name.split(" ")
            answer = server.request(method, world.fill(path), headers={"Authorization": f"Bearer {token}"})
            assert answer.status_code == 401, f"{name} con {token!r}: {answer.status_code}"


@pytest.mark.parametrize("who", ["stranger", "player"])
def test_a_player_cannot_do_the_work_of_the_organizer(server, world, who):
    """L'estraneo è judge in un altro torneo dello stesso negozio: qui non conta."""
    wrong = []
    for name in NAMES:
        if name in PUBLIC or owns(name) or (who == "player" and name in PLAYERS_THINGS):
            continue
        if "/v1/" in name:  # vogliono la chiave del negozio, non un account
            continue
        answer = ask(server, world, name, who)
        if answer.status_code not in (403, 404):
            wrong.append(f"{name}: {answer.status_code} {answer.text[:120]}")
    assert not wrong, "\n".join(wrong)


def test_another_store_cannot_touch_anything(server, world):
    wrong = []
    for name in NAMES:
        if name in PUBLIC or owns(name) or name in ORGANIZERS_OWN or "/v1/" in name:
            continue
        if name == "POST /api/tournaments/import-schedule":  # importa nel proprio negozio
            continue
        answer = ask(server, world, name, "rival")
        if answer.status_code not in (403, 404):
            wrong.append(f"{name}: {answer.status_code} {answer.text[:120]}")
    assert not wrong, "\n".join(wrong)


def test_a_judge_does_not_touch_money_settings_or_staff(server, world):
    """Il judge lavora ai tavoli: soldi, impostazioni, iscritti e staff restano a chi organizza."""
    world.call("POST", f"/tournaments/{world.running}/staff", "owner", {"email": world.email("stranger"), "role": "judge"})
    base = "/api/tournaments/{tournament_id}"
    reserved = [
        f"PATCH {base}", f"DELETE {base}", f"POST {base}/close", f"POST {base}/reopen", f"PATCH {base}/controls",
        f"POST {base}/payments/{{payment_id}}/refund", f"POST {base}/registrations/{{registration_id}}/mark-paid",
        f"POST {base}/drop-unpaid", f"POST {base}/discount-codes", f"DELETE {base}/discount-codes/{{code_id}}",
        f"POST {base}/entry-options", f"GET {base}/entry-options/sold", f"DELETE {base}/entry-options/{{option_id}}",
        f"PUT {base}/registrations/{{registration_id}}/entry-option",
        f"DELETE {base}/registrations/{{registration_id}}", f"POST {base}/staff", f"GET {base}/export.csv",
        f"PUT {base}/fields", f"POST {base}/announcements", f"POST {base}/duplicate", f"POST {base}/import",
    ]
    wrong = {name: status for name in reserved
             if (status := ask(server, world, name, "stranger").status_code) not in (403, 404)}
    assert not wrong


def test_a_draft_does_not_exist_for_the_others(server, world):
    """Una bozza è un 404 per chiunque non la gestisca, su ogni rotta che la nomina."""
    wrong = []
    for name in NAMES:
        method, path = name.split(" ")
        if method != "GET" or "{tournament_id}" not in path or "/v1/" in path or "/my-role" in path:
            continue
        if "/registration-qr" in path:  # apposta: si stampa prima di pubblicare, e contiene solo l'indirizzo
            continue
        for who in (None, "stranger", "rival"):
            answer = server.get(world.fill(path, tournament=world.draft), headers=world.people.get(who, {}),
                                params=QUERY.get(name))
            if answer.status_code not in (401, 403, 404):
                wrong.append(f"{name} come {who}: {answer.status_code}")
    assert not wrong, "\n".join(wrong)
