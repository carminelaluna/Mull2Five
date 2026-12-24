"""
test_email_languages.py — Le email arrivano nella lingua di chi le legge.

Le frasi si raccolgono dal codice: una nuova senza traduzione rompe il test, non
arriva in italiano a chi legge in tedesco.
"""
import ast
import json
import re
from pathlib import Path

import pytest

from backend.app.models import User
from backend.app.services.email_texts import DICTIONARIES, speak
from backend.app.services.organizer_requests import WELCOME

APP = Path(__file__).resolve().parents[1] / "backend/app"
LANGUAGES = ("en", "es", "fr", "de")
SLOT = re.compile(r"\{(\w+)\}")


def calls() -> list[tuple[str, set[str], str]]:
    """Ogni say("…", nome=…): la frase, i valori che riceve e dov'è."""
    found = []
    for path in sorted(APP.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "say"):
                continue
            where = f"{path.name}:{node.lineno}"
            if not (isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                # Il benvenuto a chi organizza: la frase è una sola, WELCOME.
                assert isinstance(node.args[0], ast.Name) and node.args[0].id == "welcome", where
                continue
            values = None if any(k.arg is None for k in node.keywords) else {k.arg for k in node.keywords}
            found.append((node.args[0].value, values, where))
    return found


def phrases() -> set[str]:
    return {text for text, _, _ in calls()} | {WELCOME}


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_phrase_is_translated(language):
    known = json.loads((DICTIONARIES / f"{language}.json").read_text(encoding="utf-8"))
    assert phrases() - known.keys() == set()
    assert known.keys() - phrases() == set(), "frasi che nessuna email usa più"
    for text, said in known.items():
        assert said.strip(), text
        assert sorted(SLOT.findall(text)) == sorted(SLOT.findall(said)), text


def test_every_phrase_gets_its_values():
    assert len(phrases()) > 60
    for text, values, where in calls():
        if values is not None:
            assert set(SLOT.findall(text)) == values, where


def test_a_name_with_braces_stays_as_it_is():
    assert speak("en")("Turno {n} — {torneo}", n=3, torneo="Coppa {n}") == "Round 3 — Coppa {n}"


def _sign_up(client, **extra):
    return client.post("/api/auth/register", json={
        "display_name": "Ada Prova", "email": "ada@example.com", "password": "password123",
        "age_confirmed": True, "terms_accepted": True, **extra})


@pytest.fixture
def posta(monkeypatch):
    sent = []

    def send(to, subject, body, html_body=None, sender=None):
        sent.append((to, subject, body))
        return True
    for module in ("routers.auth", "services.email_confirmation", "services.notifications"):
        monkeypatch.setattr(f"backend.app.{module}.send_email", send)
    return sent


def test_the_confirmation_speaks_the_language_of_the_page(client, posta, email_da_confermare):
    assert _sign_up(client, language="de").status_code == 201
    assert posta[-1][1] == "Mull2Five — Bestätige deine E-Mail-Adresse"
    assert "Hallo,\n\n" in posta[-1][2]


def test_the_site_tells_the_language_and_emails_follow(client, db_session, posta):
    head = {"Authorization": f"Bearer {_sign_up(client).json()['access_token']}"}
    assert client.put("/api/auth/me/language", json={"language": "fr"}, headers=head).status_code == 204
    assert client.put("/api/auth/me/language", json={"language": "xx"}, headers=head).status_code == 422
    assert client.get("/api/auth/me/export", headers=head).json()["user"]["language"] == "fr"
    client.post("/api/auth/forgot-password", json={"email": "ada@example.com", "language": "de"})
    assert posta[-1][1] == "Mull2Five — Réinitialisez votre mot de passe"


def test_without_a_language_the_page_counts_and_then_italian(client, posta):
    _sign_up(client)
    client.post("/api/auth/forgot-password", json={"email": "ada@example.com", "language": "es"})
    assert posta[-1][1] == "Mull2Five — Restablece tu contraseña"
    client.post("/api/auth/forgot-password", json={"email": "ada@example.com"})
    assert posta[-1][1] == "Mull2Five — Reimposta la tua password"


def test_a_deleted_account_has_no_language(client, db_session):
    head = {"Authorization": f"Bearer {_sign_up(client, language='en').json()['access_token']}"}
    assert client.delete("/api/auth/me", headers=head).status_code == 200
    db_session.expire_all()
    assert db_session.query(User).filter(User.display_name == "Utente eliminato").one().language is None
