"""
test_hostile_input.py — Quello che nessuno dovrebbe mandare, su ogni campo di ogni rotta.

Numeri enormi, testi lunghissimi, caratteri che il database non sa scrivere, tipi
sbagliati, date impossibili. Il server può dire di no come vuole (4xx) ma non può
rompersi: un 500 è un guasto, e chi scrive non sa cosa correggere.
"""
import json
import logging
import re
from collections import Counter

import pytest
from fastapi.testclient import TestClient

from backend.app.db import engine
from backend.app.main import app
from tests.test_every_route import QUERY, body_for
from tests.world import World, routes

# Migliaia di richieste: gira con ".\\m2f collaudo", non a ogni commit.
pytestmark = pytest.mark.collaudo

HOSTILE = {
    "vuoto": "", "nullo": None, "elenco": [], "oggetto": {}, "vero": True, "meno uno": -1, "enorme": 2**63, "oltre": 10**30,
    "virgola": 1.5, "non un numero": float("nan"), "infinito": float("inf"), "carattere zero": "a\x00b", "metà di un simbolo": "\ud800", "emoji": "🃏" * 40, "lunghissimo": "a" * 60_000,
    "html": "<img src=x onerror=alert(1)>", "sql": "'; DROP TABLE users; --", "anno uno": "0001-01-01", "anno 9999": "9999-12-31",
    "a capo": "riga\r\nBcc: altri@example.com",
}
ON_SQLITE = engine.dialect.name == "sqlite"
NUMBERS = ["0", "-1", str(2**31), str(2**63), "9" * 40, "abc", "%00", "1.5"]
# Chiudono la porta a chi sta provando: qui non servono, hanno i loro test.
SKIP = {"POST /api/auth/logout-all", "DELETE /api/auth/me", "POST /api/auth/me/password", "POST /api/auth/me/email"}
ROUTES = [(method, path, details) for method, path, details in routes(app) if f"{method} {path}" not in SKIP]


@pytest.fixture
def world(client, db_session):
    logging.disable(logging.CRITICAL)   # migliaia di richieste: il log peserebbe più delle prove
    yield World(client, db_session)
    logging.disable(logging.NOTSET)


@pytest.fixture
def ask(world):
    server = TestClient(app, raise_server_exceptions=False)
    broken, seen = [], Counter()

    def send(label, method, path, **kwargs):
        # Senza dire che è JSON il corpo non verrebbe letto, e la prova non proverebbe niente.
        headers = {**(world.admin if "/admin/" in path else world.owner), "Content-Type": "application/json"}
        answer = server.request(method, path, headers=headers, **kwargs)
        seen[answer.status_code // 100] += 1
        if answer.status_code >= 400:
            world.db.rollback()     # la sessione qui è una per tutte: un errore non deve pesare su chi viene dopo
        # I numeri troppo grandi per una colonna li rifiuta PostgreSQL (main.py ne fa un 422); SQLite si
        # ferma prima, dentro la libreria, e in produzione non c'è.
        if ON_SQLITE and label.endswith(("oltre", "enorme", "indirizzo")):
            return
        if answer.status_code >= 500 and answer.status_code not in (501, 502, 503):   # giochi, Stripe e PayPal spenti
            broken.append(f"{method} {path[:90]} · {label}: {answer.status_code}")

    def verdict():
        assert not broken, f"{len(broken)} risposte 500:\n" + "\n".join(broken[:60])

    send.seen, send.verdict = seen, verdict
    return send


def _fields(details):
    schemas = app.openapi()["components"]["schemas"]
    body = details.get("requestBody")
    if not body:
        return []
    schema = next(iter(body["content"].values()))["schema"]
    if "$ref" in schema:
        schema = schemas[schema["$ref"].rsplit("/", 1)[-1]]
    return list(schema.get("properties", {}))


# In quattro parti, sennò un file solo terrebbe occupata una parte della suite.
@pytest.mark.parametrize("part", range(4))
def test_no_field_can_break_the_server(ask, world, part):
    for method, path, details in ROUTES[part::4]:
        name = f"{method} {path}"
        for field in _fields(details):
            good = body_for(name, world)
            for label, value in HOSTILE.items():
                ask(f"{field} = {label}", method, world.fill(path), params=QUERY.get(name),
                    content=json.dumps({**(good if isinstance(good, dict) else {}), field: value}))
    # Una parte dei valori strani è lecita (un nome fatto di emoji): se non ne passa nessuno,
    # le richieste si fermano prima di arrivare al codice.
    assert ask.seen[2] > 40, ask.seen
    ask.verdict()


@pytest.mark.parametrize("body", ["", "{", "null", "[]", "3", '"testo"', "[[[[[[[[[[]]]]]]]]]]", '{"a":' * 200 + "1" + "}" * 200])
def test_no_body_can_break_the_server(ask, world, body):
    for method, path, _ in ROUTES:
        if method != "GET":
            ask(f"corpo {body[:12]}", method, world.fill(path), content=body)
    ask.verdict()


def test_no_number_in_the_address_can_break_the_server(ask):
    for method, path, _ in ROUTES:
        if "{" in path:
            for number in NUMBERS:
                ask("indirizzo", method, re.sub(r"\{\w+\}", number, path))
    ask.verdict()


def test_no_filter_can_break_the_server(ask, world):
    for method, path, details in ROUTES:
        for parameter in details.get("parameters", []):
            if parameter["in"] != "query":
                continue
            for label, value in HOSTILE.items():
                if isinstance(value, str) and label not in ("metà di un simbolo", "lunghissimo") or isinstance(value, int | float):
                    ask(f"?{parameter['name']}={label}", method, world.fill(path), params={parameter["name"]: value})
    ask.verdict()
