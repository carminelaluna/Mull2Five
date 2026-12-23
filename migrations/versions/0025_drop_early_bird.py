"""Via le due colonne della quota early bird.

Il codice non le usa più dal 22/12/2026. Si tolgono adesso, in una pubblicazione
successiva: durante quel deploy la versione vecchia le leggeva ancora.

Revision ID: 0025_drop_early_bird
Revises: 0024_draw_seed
Create Date: 2026-12-24
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0025_drop_early_bird"
down_revision: str | None = "0024_draw_seed"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("tournaments")}
    for name in ("early_bird_cents", "early_bird_until"):
        if name in columns:
            op.drop_column("tournaments", name)


def downgrade() -> None:
    op.add_column("tournaments", sa.Column("early_bird_cents", sa.Integer(), nullable=True))
    op.add_column("tournaments", sa.Column("early_bird_until", sa.Date(), nullable=True))
