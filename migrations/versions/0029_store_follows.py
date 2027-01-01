"""Chi segue un negozio, e quando l'avviso di un torneo nuovo è partito.

Revision ID: 0029_store_follows
Revises: 0028_lost_seats
Create Date: 2027-01-01
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0029_store_follows"
down_revision: str | None = "0028_lost_seats"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    # All'avvio `create_all` (db.py) può aver già creato la tabella dal modello, uguale a questa.
    if "store_follows" not in inspector.get_table_names():
        op.create_table(
            "store_follows",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("organization_id", sa.Integer(),
                      sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("user_id", "organization_id", name="uq_store_follows_user_store"),
        )
        op.create_index("ix_store_follows_organization_id", "store_follows", ["organization_id"])
    if "followers_told_at" not in {c["name"] for c in inspector.get_columns("tournaments")}:
        op.add_column("tournaments", sa.Column("followers_told_at", sa.DateTime(timezone=True), nullable=True))
        # Quelli che ci sono già non sono una novità: nessun avviso per loro.
        op.execute("UPDATE tournaments SET followers_told_at = created_at")


def downgrade() -> None:
    op.drop_column("tournaments", "followers_told_at")
    op.drop_index("ix_store_follows_organization_id", table_name="store_follows")
    op.drop_table("store_follows")
