"""Il turno abbinato prima di una correzione.

Una colonna su `rounds`, `outdated`: vera quando un risultato di prima è stato
corretto a turno già abbinato, e in Regia compare l'avviso per rifarlo. I turni
che ci sono partono da falso: delle correzioni passate non si avvisa più.

Revision ID: 0019_round_outdated
Revises: 0018_tournament_public_id
Create Date: 2026-12-15
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019_round_outdated"
down_revision: str | None = "0018_tournament_public_id"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if "rounds" not in sa.inspect(bind).get_table_names():
        return
    if "outdated" not in {c["name"] for c in sa.inspect(bind).get_columns("rounds")}:
        # Col default nel database: mentre il sito nuovo parte, quello vecchio
        # crea ancora turni senza saperne niente.
        op.add_column("rounds", sa.Column("outdated", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("rounds", "outdated")
