"""Il canale Discord del negozio.

Revision ID: 0030_store_discord
Revises: 0029_store_follows
Create Date: 2027-01-01
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030_store_discord"
down_revision: str | None = "0029_store_follows"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if "discord_webhook" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("organizations")}:
        op.add_column("organizations", sa.Column("discord_webhook", sa.String(200), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("organizations", "discord_webhook")
