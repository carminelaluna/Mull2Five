"""L'email confermata col link che arriva alla registrazione.

Una colonna su `users`, `email_confirmed_at`: vuota finché nessuno ha dimostrato
che l'indirizzo è suo, e fino ad allora il sito non gli scrive dei tornei
(services/recipients.py). Chi l'account l'aveva già aperto, con la password o con
Google, le email le riceveva: continua, senza dover confermare niente.

Revision ID: 0023_email_confirmed
Revises: 0022_names_pending
Create Date: 2026-12-22
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0023_email_confirmed"
down_revision: str | None = "0022_names_pending"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "email_confirmed_at" in {c["name"] for c in inspector.get_columns("users")}:
        return
    op.add_column("users", sa.Column("email_confirmed_at", sa.DateTime(timezone=True), nullable=True))
    op.execute(
        "UPDATE users SET email_confirmed_at = created_at "
        "WHERE password_hash IS NOT NULL OR id IN (SELECT user_id FROM user_identities)"
    )


def downgrade() -> None:
    op.drop_column("users", "email_confirmed_at")
