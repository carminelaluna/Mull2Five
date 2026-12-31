"""I tavoli da quattro di Commander: terzo e quarto posto, chi ha vinto, i punti.

I tornei che ci sono già restano a due giocatori, con 3 punti per una vittoria.

Revision ID: 0027_four_player_tables
Revises: 0026_user_language
Create Date: 2026-12-31
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0027_four_player_tables"
down_revision: str | None = "0026_user_language"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SETTINGS = {"table_size": "2", "points_win": "3", "points_draw": "1", "points_loss": "0"}
SEATS = ("player_c_registration_id", "player_d_registration_id")


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    present = _columns("tournaments")
    for name, value in SETTINGS.items():
        if name not in present:
            op.add_column("tournaments", sa.Column(name, sa.Integer(), nullable=False, server_default=value))
    present = _columns("pairings")
    for name in SEATS:
        if name not in present:
            with op.batch_alter_table("pairings") as batch:
                batch.add_column(sa.Column(name, sa.Integer(), nullable=True))
                batch.create_foreign_key(f"pairings_{name}_fkey", "registrations", [name], ["id"])
            op.create_index(f"ix_pairings_{name}", "pairings", [name])
    for table in ("pairings", "pairing_result_reports"):
        if "winner_seat" not in _columns(table):
            op.add_column(table, sa.Column("winner_seat", sa.Integer(), nullable=True))


def downgrade() -> None:
    for table in ("pairing_result_reports", "pairings"):
        op.drop_column(table, "winner_seat")
    for name in SEATS:
        op.drop_index(f"ix_pairings_{name}", table_name="pairings")
        with op.batch_alter_table("pairings") as batch:
            batch.drop_constraint(f"pairings_{name}_fkey", type_="foreignkey")
            batch.drop_column(name)
    for name in SETTINGS:
        op.drop_column("tournaments", name)
