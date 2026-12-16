"""Le richieste di account organizzatore fra le segnalazioni.

`tickets.kind`: "general" per quelle scritte a mano, "organizer" per quelle del
modulo "Chiedi di organizzare" (services/organizer_requests.py).

Revision ID: 0021_ticket_kind
Revises: 0020_push_language
Create Date: 2026-12-16
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021_ticket_kind"
down_revision: str | None = "0020_push_language"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "tickets" not in inspector.get_table_names():
        return
    if "kind" not in {c["name"] for c in inspector.get_columns("tickets")}:
        op.add_column("tickets",
                      sa.Column("kind", sa.String(length=20), nullable=False, server_default="general"))


def downgrade() -> None:
    op.drop_column("tickets", "kind")
