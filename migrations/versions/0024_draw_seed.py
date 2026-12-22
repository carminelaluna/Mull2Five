"""Il seme segreto dei sorteggi di un torneo.

Una colonna su `tournaments`, `draw_seed`, che i tornei nuovi ricevono a caso
(models.py). Su quelli che ci sono già resta vuota: il tabellone di un'eliminazione
diretta si ricava ogni volta dal sorteggio, e deve restare quello giocato.

Revision ID: 0024_draw_seed
Revises: 0023_email_confirmed
Create Date: 2026-12-22
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024_draw_seed"
down_revision: str | None = "0023_email_confirmed"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "draw_seed" not in {c["name"] for c in inspector.get_columns("tournaments")}:
        op.add_column("tournaments", sa.Column("draw_seed", sa.BigInteger(), nullable=True))


def downgrade() -> None:
    op.drop_column("tournaments", "draw_seed")
