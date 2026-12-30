"""
conftest.py — Configurazione globale per pytest.

I test backend girano su SQLite (veloce) o su Postgres, se DATABASE_URL punta
la': la CI li esegue su entrambi, perche' in produzione c'e' Postgres.
I load test in tests/load/ vengono esclusi (vedi pyproject.toml).
"""
import os
import tempfile
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import sessionmaker

# Il database dei test sta nella cartella temporanea di sistema, non nel repo.
# Sotto WSL il repo e' su /mnt/c, cioe' il disco Windows: li' SQLite e' lento e i
# lock non sono affidabili, e la suite falliva a caso — test diversi a ogni giro,
# tutti verdi se rilanciati da soli. Spostato il file su disco nativo: 320 verdi
# in 4 minuti e mezzo invece di 3-4 rossi in 8-27 minuti.
# Un file per processo: due pytest insieme non si cancellano le tabelle a vicenda.
# La CI passa il suo DATABASE_URL (SQLite e PostgreSQL), quindi qui non cambia niente.
TEST_DB_PATH = os.path.join(tempfile.gettempdir(), f"m2f_test_{os.getpid()}.db")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{TEST_DB_PATH}")
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-chars-long!")
os.environ.setdefault("APP_ENV", "test")
# Centinaia di account nei test: con i giri veri di PBKDF2 la suite durerebbe minuti in più.
os.environ.setdefault("PASSWORD_HASH_ROUNDS", "1000")
# Le email nei test partono subito: così si verifica l'invio, non la coda.
os.environ.setdefault("EMAIL_ASYNC", "false")
# Sul sito PayPal è spento: i test provano anche il suo giro.
os.environ.setdefault("PAYPAL_PAYMENTS_ENABLED", "true")

from backend.app.core.limiter import limiter  # noqa: E402
from backend.app.db import Base, get_db  # noqa: E402
from backend.app.main import app  # noqa: E402

# Il rate limiting interferisce con i test (tutte le richieste dallo stesso client)
limiter.enabled = False

TEST_DATABASE_URL = os.environ["DATABASE_URL"]

# L'engine è quello dell'app, non un secondo sullo stesso file.
#
# Prima ce n'erano due, con due pool: la fixture creava e cancellava le tabelle
# col suo mentre l'avvio dell'app scriveva col proprio, e ogni tanto una
# richiesta trovava il database a metà — 401 con un token buono, risposte
# d'errore al posto delle liste, un test diverso rosso a ogni giro.
from backend.app.db import engine  # noqa: E402

TestingSessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


@pytest.fixture
def db_session():
    """Sessione DB su tabelle ricreate da zero — isolamento totale tra i test.

    Niente transaction-rollback annidato: l'app chiama db.commit() liberamente
    (anche più volte per richiesta), quindi il pattern SAVEPOINT non è affidabile.
    """
    from backend.app import models  # noqa: F401 — registra i modelli

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    # Il negozio di default lo creava l'avvio dell'app, che qui non gira più.
    from backend.app.db import seed_default_organization

    seed_default_organization()
    session = TestingSessionLocal()
    yield session
    session.close()


@pytest.fixture
def client(db_session):
    """TestClient FastAPI con override della sessione DB e cache pulita."""
    from backend.app.core.cache import cache_invalidate

    cache_invalidate("")  # svuota la cache in-memory tra i test

    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    # Senza `with`: non parte il lifespan, che rifarebbe lo schema e lancerebbe
    # i task di fondo a ogni singolo test. Lo schema lo fa già la fixture.
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def scryfall_spento(monkeypatch):
    """Nessun test chiama Scryfall davvero. Mandare una lista fa cercare i nomi
    delle carte, e lo fanno molti test che parlano d'altro: qui Scryfall non
    risponde, e la lista resta com'è scritta. Chi lo prova ci mette il suo finto."""
    def offline(original):
        def call(url, *args, **kwargs):
            if str(url).startswith("https://api.scryfall.com"):
                raise httpx.ConnectError("Scryfall è spento nei test")
            return original(url, *args, **kwargs)
        return call

    monkeypatch.setattr(httpx, "get", offline(httpx.get))
    monkeypatch.setattr(httpx, "post", offline(httpx.post))


def _still(_mapper, _connection, tournament):
    if tournament.draw_seed is None:
        tournament.draw_seed = 0


@pytest.fixture(autouse=True)
def sorteggio_fermo():
    """I tornei nuovi nascono con un seme a caso: qui è sempre zero, o un test che
    guarda chi entra in Top per spareggio passerebbe un giorno sì e uno no. Chi
    prova il seme chiede `sorteggio_vero`."""
    from backend.app.models import Tournament

    event.listen(Tournament, "before_insert", _still)
    yield
    if event.contains(Tournament, "before_insert", _still):
        event.remove(Tournament, "before_insert", _still)


@pytest.fixture
def sorteggio_vero(sorteggio_fermo):
    """Il seme del sorteggio a caso, come sul sito."""
    from backend.app.models import Tournament

    event.remove(Tournament, "before_insert", _still)


def _confirm(_mapper, _connection, user):
    if user.password_hash and user.email_confirmed_at is None:
        user.email_confirmed_at = datetime.now(UTC)


@pytest.fixture(autouse=True)
def email_gia_confermate():
    """Chi si registra nei test ha già confermato l'email: quasi tutti parlano
    d'altro, e contano le email che partono. Chi prova la conferma chiede
    `email_da_confermare`."""
    from backend.app.models import User

    event.listen(User, "before_insert", _confirm)
    yield
    if event.contains(User, "before_insert", _confirm):
        event.remove(User, "before_insert", _confirm)


@pytest.fixture
def email_da_confermare(email_gia_confermate):
    """La registrazione com'è davvero: l'email aspetta il clic sul link."""
    from backend.app.models import User

    event.remove(User, "before_insert", _confirm)


@pytest.fixture
def all_games(monkeypatch):
    """Gli altri giochi ci sono ma sono spenti (ENABLED_GAMES=mtg): i test che
    li riguardano li accendono solo per sé."""
    from backend.app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "enabled_games", "all")


def pytest_sessionfinish(session, exitstatus):
    """Finita la suite, il database dei test non serve piu."""
    if os.environ.get("DATABASE_URL", "") != f"sqlite:///{TEST_DB_PATH}":
        return
    for suffix in ("", "-wal", "-shm"):
        try:
            os.unlink(TEST_DB_PATH + suffix)
        except OSError:
            pass
