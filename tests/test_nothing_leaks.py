"""
test_nothing_leaks.py — Quello che è privato non esce da nessuna rotta.

In ogni email, bozza, nota, tag e motivo del negozio di prova c'è una parola che non
può stare per caso in una pagina (world.CANARY). Si leggono tutte le rotte con gli occhi
di chi visita, di un estraneo, di un avversario e di un altro negozio, e la si cerca.
"""
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from tests.test_every_route import QUERY
from tests.world import CANARY, World, routes

READ = [(method, path) for method, path, _ in routes(app) if method == "GET"]


@pytest.fixture
def world(client, db_session):
    return World(client, db_session)


def read_everything(world, who):
    """(rotta, torneo, testo) di ogni risposta buona."""
    server = TestClient(app, raise_server_exceptions=False)
    for _, path in READ:
        tournaments = [world.draft, world.open, world.running, world.closed] if "{tournament_id}" in path else [None]
        for tournament in tournaments:
            answer = server.get(world.fill(path, tournament), headers=world.people.get(who, {}), params=QUERY.get(f"GET {path}"))
            if answer.status_code == 200:
                yield path, tournament, answer.text


# Cosa vede ognuno di diritto: le cose scritte da lui o mandate a lui.
ALLOWED = {
    None: set(),
    "rival": {"/api/auth/me", "/api/auth/me/export"},
    "stranger": {"/api/auth/me", "/api/auth/me/export", "/api/auth/me/profiles", "/api/notifications"},
    "opponent": {"/api/auth/me", "/api/auth/me/export", "/api/notifications",
                 "/api/tournaments/{tournament_id}/announcements", "/api/tournaments/{tournament_id}/decklist",
                 "/api/tournaments/{tournament_id}/my-registration", "/api/tournaments/me/registrations"},
}


@pytest.mark.parametrize("who", list(ALLOWED))
def test_private_words_do_not_come_out(world, who):
    out = []
    for path, tournament, text in read_everything(world, who):
        if CANARY in text and path not in ALLOWED[who]:
            at = text.index(CANARY)
            out.append(f"{path} (torneo {tournament}): …{text[max(0, at - 60):at + 40]}…")
    # L'estraneo è judge del torneo aperto: di quello vede lo staff.
    if who == "stranger":
        out = [line for line in out if f"/staff (torneo {world.open})" not in line]
    assert not out, "\n".join(out)


@pytest.mark.parametrize("who", [None, "opponent"])
def test_a_deck_is_secret_until_the_tournament_is_over(world, who):
    """La lista dell'avversario, a torneo in corso, è un vantaggio vero al tavolo."""
    mine = {"/api/tournaments/{tournament_id}/decklist", "/api/tournaments/{tournament_id}/my-registration",
            "/api/tournaments/me/registrations", "/api/auth/me/export"}
    out = [path for path, tournament, text in read_everything(world, who)
           if tournament == world.running and "Lightning Bolt" in text and path not in mine]
    assert not out


@pytest.mark.parametrize("public", [True, False])
def test_the_profile_names_the_decks_only_where_the_lists_are_public(world, public):
    world.call("PATCH", f"/tournaments/{world.closed}/controls", "owner", {"decklists_public": public})
    shown = world.call("GET", world.fill("/api/tournaments/players/{public_id}/public-history").removeprefix("/api"))
    assert bool(shown["by_archetype"]) is public
    assert shown["by_format"]      # il resto del profilo non cambia


def test_secrets_never_leave_the_server_for_anybody(world):
    """Password, seme del sorteggio e chiavi non servono a nessuna pagina, neanche a chi gestisce."""
    from backend.app.models import Tournament, User

    secrets = {user.password_hash for user in world.db.query(User) if user.password_hash}
    # Nei test il seme è zero: qui gliene si dà uno che si riconosce.
    for tournament in world.db.query(Tournament):
        tournament.draw_seed = 918273645546372819
    world.db.commit()
    for who in (None, "player", "owner", "admin"):
        for path, _, text in read_everything(world, who):
            for word in ("password_hash", "draw_seed", "918273645546372819", "$pbkdf2", world.api_key["key"], *secrets):
                assert word not in text, f"{path} mostra {word[:20]} a {who}"


def test_the_discount_code_is_not_written_for_players(world):
    out = [path for who in (None, "player", "rival") for path, _, text in read_everything(world, who) if "SEGRETISSIMO" in text]
    assert not out


def test_an_error_does_not_tell_how_the_server_is_made(client, world):
    """Un indirizzo sbagliato e un corpo rotto non mostrano percorsi, SQL o righe di codice."""
    for method, path in (("GET", "/api/nonesiste"), ("GET", "/api/tournaments/abc"), ("POST", "/api/tournaments"),
                         ("PUT", "/api/games"), ("GET", "/api/tournaments/by-ref/%00"), ("POST", "/api/auth/login")):
        text = client.request(method, path, headers=world.owner, content="{rotto").text.lower()
        for word in ("traceback", "sqlalchemy", "select ", ".py", "site-packages"):
            assert word not in text, f"{method} {path}: {text[:200]}"
