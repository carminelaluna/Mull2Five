"""
env.py — Come Alembic si collega al database.

L'indirizzo arriva dalle impostazioni dell'app (DATABASE_URL), così una
migrazione si applica allo stesso database che usa il sito. I modelli servono
ad `alembic revision --autogenerate` e al confronto in CI.
"""
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from backend.app import models  # noqa: F401 — registra le tabelle su Base
from backend.app.db import DATABASE_URL, Base

config = context.config
# Solo da riga di comando. Quando chi chiama è l'app (che passa la connessione) i log
# sono già i suoi: fileConfig spegneva ogni logger già creato e alzava la soglia, e dal
# primo avvio in poi nemmeno un 500 lasciava traccia su Render (22/12/2026).
if config.config_file_name is not None and config.attributes.get("connection") is None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# `DATABASE_URL` e non `settings.database_url`: è lo stesso indirizzo, ma col
# driver normalizzato — `postgresql://` da solo manderebbe Alembic a cercare
# psycopg2, che questo progetto non installa.
config.set_main_option("sqlalchemy.url", DATABASE_URL.replace("%", "%%"))
target_metadata = Base.metadata

# Colonne che il codice non usa più e il database ha ancora. Si tolgono in due
# pubblicazioni: prima il codice, poi la migrazione, perché durante il deploy la
# versione vecchia le legge ancora. La migrazione che le toglie svuota anche qui.
RETIRED_COLUMNS = frozenset({
    ("tournaments", "early_bird_cents"), ("tournaments", "early_bird_until"),    # dal 22/12/2026
})


def still_compared(obj, name, type_, reflected, compare_to) -> bool:
    """Il confronto con i modelli (`alembic check`) salta solo le colonne ritirate."""
    return not (type_ == "column" and reflected and (obj.table.name, name) in RETIRED_COLUMNS)


def non_aspettare_i_lock(connection) -> None:
    """Un `ALTER TABLE` che non ottiene il lock deve fallire, non appendersi.

    Il 29/09/2026 una transazione lasciata aperta dall'istanza precedente ha
    bloccato l'`ALTER TABLE` di una migrazione. Le migrazioni girano dentro
    l'avvio e uvicorn apre la porta solo dopo: da fuori si vedeva un servizio
    che non parte, e il deploy è scaduto due volte prima che si capisse.
    Cinque secondi, poi la migrazione fallisce dicendo cosa sta aspettando.

    `LOCAL`: vale per la transazione della migrazione e sparisce al commit, così
    non resta appiccicato alla connessione che l'app rimette nel pool.
    """
    if connection.dialect.name == "postgresql":
        connection.exec_driver_sql("SET LOCAL lock_timeout = '5s'")


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True, include_object=still_compared,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # Se chi chiama ha già una connessione aperta (l'avvio dell'app), si usa quella.
    connection = config.attributes.get("connection", None)
    if connection is not None:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True,
                          include_object=still_compared, render_as_batch=connection.dialect.name == "sqlite")
        with context.begin_transaction():
            non_aspettare_i_lock(connection)
            context.run_migrations()
        return

    engine = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with engine.connect() as conn:
        # SQLite non sa cambiare una colonna al volo: batch mode riscrive la tabella.
        context.configure(connection=conn, target_metadata=target_metadata, compare_type=True,
                          include_object=still_compared, render_as_batch=conn.dialect.name == "sqlite")
        with context.begin_transaction():
            non_aspettare_i_lock(conn)
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
