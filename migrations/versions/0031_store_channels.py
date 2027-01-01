"""Visite e iscrizioni di un negozio per canale, giorno per giorno.

Revision ID: 0031_store_channels
Revises: 0030_store_discord
Create Date: 2027-01-01
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031_store_channels"
down_revision: str | None = "0030_store_discord"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # All'avvio `create_all` (db.py) può aver già creato la tabella dal modello, uguale a questa.
    if "store_channel_days" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "store_channel_days",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(),
                  sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("visits", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("signups", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("organization_id", "day", "channel", name="uq_store_channel_days"),
    )


def downgrade() -> None:
    op.drop_table("store_channel_days")
