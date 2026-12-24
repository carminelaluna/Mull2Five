"""La lingua di chi riceve le email.

Vuota per gli account di prima: finché il sito o l'app non la dicono, le email
partono in italiano come sempre.

Revision ID: 0026_user_language
Revises: 0025_drop_early_bird
Create Date: 2026-12-24
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026_user_language"
down_revision: str | None = "0025_drop_early_bird"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if "language" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("users")}:
        op.add_column("users", sa.Column("language", sa.String(5), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "language")
