"""Le liste coi nomi delle carte ancora da portare in inglese.

Una colonna su `decklists` e `saved_decks`, `names_pending`: vera finché dei nomi
restano da cercare su Scryfall. Prima lo sapeva solo un thread, e un riavvio (ogni
deploy) lasciava la lista com'era scritta. Ora la riprende il giro di
services/deck_check.py. Le liste che ci sono partono da falso.

Revision ID: 0022_names_pending
Revises: 0021_ticket_kind
Create Date: 2026-12-17
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022_names_pending"
down_revision: str | None = "0021_ticket_kind"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("decklists", "saved_decks")


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    present = inspector.get_table_names()
    for table in TABLES:
        if table not in present:
            continue
        if "names_pending" not in {c["name"] for c in inspector.get_columns(table)}:
            # Col default nel database: mentre il sito nuovo parte, quello vecchio
            # salva ancora liste senza saperne niente.
            op.add_column(table, sa.Column("names_pending", sa.Boolean(), nullable=False,
                                           server_default=sa.false()))


def downgrade() -> None:
    for table in TABLES:
        op.drop_column(table, "names_pending")
