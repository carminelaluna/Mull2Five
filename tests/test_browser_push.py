"""
test_browser_push.py — Le notifiche del browser, anche dell'iPhone col sito in Home.

Quello che conta: arriva tutto ciò che finisce nella campanella, nella lingua di
chi legge; chi è uscito non riceve più niente; chi consegna il messaggio non lo può
leggere; il server chiama solo i servizi di notifica veri. Apple e Google qui sono
finti: si guarda la richiesta che parte.
"""
import base64
import importlib.util
import json
import re
from pathlib import Path

import http_ece
import jwt
import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from backend.app.core import webpush
from backend.app.core.config import get_settings
from backend.app.models import PushSubscription, User, UserRole
from backend.app.services import browser_push
from backend.app.services.browser_push import Note, headline, message
from backend.app.services.inbox import KINDS, notify

ROOT = Path(__file__).resolve().parents[1]
APPLE = "https://web.push.apple.com/"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class Browser:
    """Un browser iscritto: le sue chiavi, e come decifra quello che riceve."""

    def __init__(self, name: str):
        self.endpoint = APPLE + name
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.auth = b"sedici-byte-qui!"
        self.keys = {"auth": _b64(self.auth), "p256dh": _b64(
            self.key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint))}

    def read(self, body: bytes) -> dict:
        return json.loads(http_ece.decrypt(body, private_key=self.key, auth_secret=self.auth, version="aes128gcm"))


class Answer:
    def __init__(self, status_code):
        self.status_code, self.reason, self.text, self.headers = status_code, "", "", {}


@pytest.fixture
def service(monkeypatch):
    """Le chiavi del sito e un servizio di notifiche finto: cosa gli arriva, cosa risponde."""
    keys = webpush.generate_vapid_keys()
    settings = get_settings()
    monkeypatch.setattr(settings, "vapid_public_key", keys["public_key"])
    monkeypatch.setattr(settings, "vapid_private_key", keys["private_key"])
    calls, answers = [], {}

    def post(url, data=None, headers=None, **_):
        calls.append({"url": url, "body": data, "headers": {k.lower(): v for k, v in headers.items()}})
        return Answer(answers.get(url, 201))

    monkeypatch.setattr("pywebpush.requests.post", post)
    return type("Service", (), {"calls": calls, "answers": answers, "keys": keys})


def _user(client, email, role="player"):
    client.post("/api/auth/register", json={
        "email": email, "display_name": email.split("@")[0], "password": "supersecret123", "role": role})
    login = client.post("/api/auth/login", json={"email": email, "password": "supersecret123"})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _id(db, email) -> int:
    return db.query(User).filter_by(email=email).one().id


def _subscribe(client, headers, browser, lang="it"):
    response = client.post("/api/push/subscribe", headers=headers, json={
        "endpoint": browser.endpoint, "keys": browser.keys, "lang": lang})
    assert response.status_code == 201, response.text


def _endpoints(db) -> set[str]:
    db.expire_all()
    return set(db.scalars(sa.select(PushSubscription.endpoint)))


def test_the_message_is_encrypted_signed_and_waits_for_the_phone(client, db_session, service):
    player, browser = _user(client, "push-one@example.com"), Browser("uno")
    _subscribe(client, player, browser, "en")
    note = Note("pairings", context="Serata Modern", detail="3", url="/my-registrations.html?t=7")
    assert browser_push.deliver(db_session, [_id(db_session, "push-one@example.com")], note) == 1

    [call] = service.calls
    assert call["url"] == browser.endpoint
    assert b"Serata" not in call["body"]
    assert browser.read(call["body"]) == {
        "title": "Round 3: pairings are up", "body": "Serata Modern", "url": "/my-registrations.html?t=7"}
    assert int(call["headers"]["ttl"]) == 24 * 3600      # un telefono spento la riceve dopo
    assert call["headers"]["urgency"] == "high"

    # Apple rifiuta una firma senza un contatto vero o per un altro indirizzo.
    token = re.search(r"t=([^,]+)", call["headers"]["authorization"])[1]
    public = ec.EllipticCurvePublicKey.from_encoded_point(
        ec.SECP256R1(), base64.urlsafe_b64decode(service.keys["public_key"] + "="))
    claims = jwt.decode(token, public, algorithms=["ES256"], audience=APPLE.rstrip("/"))
    assert re.match(r"(https://|mailto:)\S+$", claims["sub"]) and not claims["sub"].endswith(".local")


def test_everything_in_the_bell_reaches_the_browsers(client, db_session, service, monkeypatch):
    sent = []
    monkeypatch.setattr(browser_push._executor, "submit", lambda _, ids, note: sent.append((ids, note)))
    _user(client, "push-bell@example.com")
    player = _id(db_session, "push-bell@example.com")
    notify(db_session, [player], "reminder", context="RCQ", detail="10:00", url="/event.html?id=4")
    assert sent == [([player], Note("reminder", context="RCQ", detail="10:00", url="/event.html?id=4"))]

    # Senza chiavi non parte niente.
    monkeypatch.setattr(get_settings(), "vapid_private_key", None)
    notify(db_session, [player], "started", context="RCQ")
    assert len(sent) == 1


def test_the_parent_gets_the_childs_with_the_name(client, db_session, service):
    parent = _user(client, "push-parent@example.com")
    admin = _user(client, "push-admin@example.com", role="organizer")
    db_session.query(User).filter_by(email="push-admin@example.com").one().role = UserRole.ADMIN
    db_session.commit()
    child = client.post("/api/admin/profiles", headers=admin, json={
        "guardian_email": "push-parent@example.com", "display_name": "Sara"}).json()
    browser = Browser("genitore")
    _subscribe(client, parent | {"X-Act-As": str(child["id"])}, browser)
    assert browser_push.deliver(db_session, [child["id"]], Note("started", context="Serata")) == 1
    assert browser.read(service.calls[0]["body"])["body"] == "Serata\nPer Sara"


def test_logging_out_stops_them(client, db_session, service):
    player, browser = _user(client, "push-out@example.com"), Browser("uscita")
    _subscribe(client, player, browser)
    assert client.post("/api/push/unsubscribe", headers=player, json={"endpoint": browser.endpoint}).status_code == 200
    assert browser.endpoint not in _endpoints(db_session)

    # "Esci da tutti i dispositivi": quel browser non riceve più niente, e si dimentica.
    _subscribe(client, player, browser)
    db_session.query(User).filter_by(email="push-out@example.com").one().token_version = 5
    db_session.commit()
    assert browser_push.deliver(db_session, [_id(db_session, "push-out@example.com")], Note("started")) == 0
    assert service.calls == [] and browser.endpoint not in _endpoints(db_session)


def test_a_browser_belongs_to_whoever_is_logged_in(client, db_session, service):
    first, second, browser = _user(client, "push-a@example.com"), _user(client, "push-b@example.com"), Browser("uno-solo")
    _subscribe(client, first, browser)
    _subscribe(client, second, browser, "de")
    # Il primo non può spegnerla: adesso è del secondo.
    client.post("/api/push/unsubscribe", headers=first, json={"endpoint": browser.endpoint})
    assert browser_push.deliver(db_session, [_id(db_session, "push-a@example.com")], Note("started")) == 0
    assert browser_push.deliver(db_session, [_id(db_session, "push-b@example.com")], Note("started")) == 1


def test_a_browser_that_is_gone_is_forgotten_and_a_failure_is_not(client, db_session, service):
    player, gone, down = _user(client, "push-gone@example.com"), Browser("sparito"), Browser("guasto")
    _subscribe(client, player, gone)
    _subscribe(client, player, down)
    service.answers.update({gone.endpoint: 410, down.endpoint: 500})
    assert browser_push.deliver(db_session, [_id(db_session, "push-gone@example.com")], Note("started")) == 0
    assert gone.endpoint not in _endpoints(db_session) and down.endpoint in _endpoints(db_session)


@pytest.mark.parametrize("endpoint", [
    "https://example.com/x", "http://web.push.apple.com/x", "https://web.push.apple.com:8443/x",
    "https://push.apple.com.example.com/x", "https://web.push.apple.com@127.0.0.1/x",
    "https://169.254.169.254/latest", "file:///etc/passwd", "https://[",
])
def test_the_server_only_calls_real_push_services(client, endpoint):
    """L'indirizzo lo scrive chi si iscrive: non deve far chiamare al server quello che vuole."""
    player = _user(client, "push-ssrf@example.com")
    response = client.post("/api/push/subscribe", headers=player, json={
        "endpoint": endpoint, "keys": Browser("x").keys})
    assert response.status_code == 422, response.text


@pytest.mark.parametrize("host", [
    "fcm.googleapis.com", "web.push.apple.com", "updates.push.services.mozilla.com", "wns2-par02p.notify.windows.com"])
def test_the_usual_browsers_are_accepted(host):
    assert webpush.is_push_service(f"https://{host}/send/abc")


# ── Le frasi ─────────────────────────────────────────────

DETAILS = {"waitlist_in": ("", "24"), "reminder": ("", "10:00"), "cancelled": ("", "refunded", "requested"),
           "not_started": ("", "closed"),
           "paid": ("10.00 EUR",), "pairings": ("3",), "result_to_confirm": ("3",),
           "judge_call": ("12",)}


def _phrases():
    return {headline(kind, detail)[0] for kind in KINDS for detail in DETAILS.get(kind, ("",))}


def test_the_phrases_are_the_ones_of_the_bell_in_every_language():
    bell = (ROOT / "frontend/js/inbox.js").read_text(encoding="utf-8")
    for text in _phrases():
        assert text != "Notifica"                      # ogni tipo ha la sua
        assert f"'{text}'" in bell or f'"{text}"' in bell, text
        for lang in ("en", "es", "fr", "de"):
            assert text in browser_push._dictionary(lang), f"{lang}: {text}"


def test_no_placeholder_is_left_and_long_texts_fit():
    for lang in browser_push.LANGUAGES:
        for kind in KINDS:
            for detail in DETAILS.get(kind, ("",)):
                assert "{" not in message(Note(kind, detail=detail), lang, "Sara")["title"]
    longest = message(Note("announcement", context="à" * 200, title="è" * 200, body="🂡" * 1000), "de", "ù" * 100)
    assert len(json.dumps(longest, ensure_ascii=False).encode()) < 3900     # il limite è 4 KB, cifrato


def test_the_image_carries_the_dictionaries():
    """Senza, in produzione le notifiche uscirebbero tutte in italiano."""
    assert "COPY frontend/locales ./frontend/locales" in (ROOT / "Dockerfile").read_text(encoding="utf-8")


def test_the_migration_keeps_the_browsers_already_there():
    path = ROOT / "migrations/versions/0020_push_language.py"
    spec = importlib.util.spec_from_file_location("rev_0020", path)
    revision = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(revision)
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(sa.text("CREATE TABLE push_subscriptions (id INTEGER PRIMARY KEY, endpoint TEXT)"))
        connection.execute(sa.text("INSERT INTO push_subscriptions (endpoint) VALUES ('a'), ('b')"))
        with Operations.context(MigrationContext.configure(connection)):
            revision.upgrade()
            revision.upgrade()      # la seconda volta non fa niente
        rows = connection.execute(sa.text("SELECT lang, token_version FROM push_subscriptions")).all()
    assert rows == [("it", 0), ("it", 0)]
