"""
test_startup.py — Quello che succede all'avvio: i log restano accesi, e la RLS
non si mette in coda dietro il sito che sta ancora servendo.
"""
import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from backend.app.db import _is_sqlite, enable_row_level_security, engine, sync_alembic
from backend.app.main import app

only_postgres = pytest.mark.skipif(_is_sqlite, reason="La RLS esiste solo su PostgreSQL")


@pytest.fixture
def no_alembic_version():
    """`create_all` dei test non conosce la tabella di Alembic: la si toglie prima e dopo."""
    def drop():
        with engine.begin() as connection:
            connection.execute(text("DROP TABLE IF EXISTS alembic_version"))
    drop()
    yield
    drop()


def test_the_logs_survive_the_migrations(client, caplog, monkeypatch, no_alembic_version):
    """fileConfig di Alembic spegneva i logger dell'app: dal primo avvio un 500 non
    lasciava traccia nei log di Render."""
    names = ["backend.app.main", "backend.app.services.payments", "uvicorn.error"]
    loggers = [logging.getLogger(name) for name in names]
    root_level = logging.getLogger().level

    sync_alembic(database_was_empty=True)

    assert not any(logger.disabled for logger in loggers)
    assert logging.getLogger().level == root_level

    def broken(*args, **kwargs):
        raise RuntimeError("guasto di prova")

    monkeypatch.setattr("backend.app.routers.tournaments.tournament_by_ref", broken)
    response = TestClient(app, raise_server_exceptions=False).get("/api/tournaments/by-ref/abc")
    assert response.status_code == 500
    assert "Errore non gestito" in caplog.text and "guasto di prova" in caplog.text


def test_the_calls_to_other_sites_stay_out_of_the_logs():
    """A livello INFO httpx scrive l'indirizzo intero, e in quello di Telegram c'è il token."""
    assert not logging.getLogger("httpx").isEnabledFor(logging.INFO)


def test_a_database_error_hides_the_values(db_session):
    """Un errore del database finisce nei log e su Telegram: senza email né nomi."""
    with pytest.raises(Exception) as error:
        db_session.execute(text("SELECT * FROM non_esiste WHERE email = :e"), {"e": "tizio@example.com"})
    assert "tizio@example.com" not in str(error.value)
    db_session.rollback()


@only_postgres
def test_rls_touches_only_the_tables_without_it(db_session):
    def altered():
        done = []
        with engine.begin() as connection:
            execute = connection.execute

            class Spy:
                def execute(self, statement, *args):
                    if "ALTER TABLE" in str(statement):
                        done.append(str(statement))
                    return execute(statement, *args)

            enable_row_level_security(Spy())
        return done

    assert altered()              # tabelle appena create: vanno chiuse tutte
    assert altered() == []        # al secondo avvio non c'è niente da toccare
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE tickets DISABLE ROW LEVEL SECURITY"))
    assert altered() == ['ALTER TABLE "tickets" ENABLE ROW LEVEL SECURITY']


@only_postgres
def test_a_restart_does_not_wait_for_who_is_reading(db_session):
    """L'istanza di prima ha una transazione aperta su una tabella: chi parte non la aspetta."""
    from backend.app.db import apply_row_level_security

    apply_row_level_security()
    with engine.connect() as reader:
        reader.execute(text("SELECT count(*) FROM users"))
        with engine.begin() as connection:
            connection.execute(text("SET LOCAL lock_timeout = '1s'"))
            enable_row_level_security(connection)
        apply_row_level_security()
