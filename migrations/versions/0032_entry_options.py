"""I tipi di biglietto di un torneo, e quello scelto da ogni iscritto.

Revision ID: 0032_entry_options
Revises: 0031_store_channels
Create Date: 2027-01-01
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0032_entry_options"
down_revision: str | None = "0031_store_channels"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    # All'avvio `create_all` (db.py) può aver già creato la tabella dal modello, uguale a questa.
    if "entry_options" not in inspector.get_table_names():
        op.create_table(
            "entry_options",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tournament_id", sa.Integer(),
                      sa.ForeignKey("tournaments.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(80), nullable=False),
            sa.Column("price_cents", sa.Integer(), nullable=False),
            sa.Column("places", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("closed", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.UniqueConstraint("tournament_id", "name", name="uq_entry_options_name"),
        )
        op.create_index("ix_entry_options_tournament_id", "entry_options", ["tournament_id"])
    if "entry_option_id" not in {c["name"] for c in inspector.get_columns("registrations")}:
        # Scritta per intero: `add_column` mette la chiave esterna a parte, e SQLite la rifiuta.
        op.execute("ALTER TABLE registrations ADD COLUMN entry_option_id INTEGER "
                   "REFERENCES entry_options (id) ON DELETE SET NULL")
        op.create_index("ix_registrations_entry_option_id", "registrations", ["entry_option_id"])


def downgrade() -> None:
    op.drop_index("ix_registrations_entry_option_id", table_name="registrations")
    op.drop_column("registrations", "entry_option_id")
    op.drop_table("entry_options")
