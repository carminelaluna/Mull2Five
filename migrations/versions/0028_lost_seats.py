"""Chi ha perso a tavolino a un tavolo da quattro, mentre gli altri continuano.

Revision ID: 0028_lost_seats
Revises: 0027_four_player_tables
Create Date: 2026-12-31
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0028_lost_seats"
down_revision: str | None = "0027_four_player_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if "lost_seats" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("pairings")}:
        op.add_column("pairings", sa.Column("lost_seats", sa.String(4), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("pairings", "lost_seats")
