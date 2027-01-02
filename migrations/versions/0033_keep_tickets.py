"""Le segnalazioni messe da parte, che non si cancellano dopo due anni.

Revision ID: 0033_keep_tickets
Revises: 0032_entry_options
Create Date: 2027-01-02
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0033_keep_tickets"
down_revision: str | None = "0032_entry_options"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if "keep" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("tickets")}:
        op.add_column("tickets", sa.Column("keep", sa.Boolean(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("tickets", "keep")
