"""
test_many_people.py — Molte più richieste insieme che connessioni al database.

Il 26/12/2026 la prova di carico ha visto il sito fermarsi con 300 telefoni e la CPU a
riposo: i lavoratori aspettavano tutti una connessione, e chi l'aveva aspettava un
lavoratore. Il perché e le misure stanno in `docs/storia.md`.
"""
import asyncio
import time
from collections import Counter

import anyio.to_thread
import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app import db as database
from backend.app.main import app

PHONES = 300


def test_many_phones_at_once_all_get_an_answer(client, db_session, monkeypatch):
    joined = client.post("/api/auth/register", json={
        "email": "folla@example.com", "display_name": "Folla", "password": "supersecret123", "role": "player"})
    phone = {"Authorization": f"Bearer {joined.json()['access_token']}"}
    db_session.close()
    # Le connessioni della produzione, ma chi resta senza lo dice dopo 5 secondi e non dopo 30.
    production = create_engine(database.engine.url, connect_args=database.connect_args,
                               pool_size=5, max_overflow=5, pool_timeout=5)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=production, autocommit=False, autoflush=False))
    app.dependency_overrides.pop(database.get_db, None)

    async def everyone():
        site = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=site, base_url="http://test", timeout=60) as web:
            return await asyncio.gather(*(web.get("/api/notifications/unread", headers=phone) for _ in range(PHONES)))

    try:
        started = time.monotonic()
        codes = Counter(answer.status_code for answer in asyncio.run(everyone()))
    finally:
        production.dispose()
    assert codes == {200: PHONES}, f"{dict(codes)} in {time.monotonic() - started:.0f} s"


def test_who_waited_too_long_is_told_to_try_again(client, monkeypatch):
    """Il posto arriva tardi: si risponde subito, senza lavorare per chi ha già rinunciato."""
    monkeypatch.setattr(database, "MAX_WAIT_SECONDS", -1)
    app.dependency_overrides.pop(database.get_db, None)
    answer = client.get("/api/tournaments")
    assert answer.status_code == 503
    assert "riprova" in answer.json()["detail"]


def test_requests_on_the_database_leave_some_workers_free():
    """Con tanti posti quanti lavoratori, o di più, il blocco torna."""
    async def workers():
        return anyio.to_thread.current_default_thread_limiter().total_tokens

    assert database.MAX_REQUESTS < asyncio.run(workers())
