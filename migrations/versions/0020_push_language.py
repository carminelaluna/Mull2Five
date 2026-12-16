"""La lingua e la sessione dei browser con le notifiche accese.

Due colonne su `push_subscriptions`: `lang`, perché la frase della notifica la
scrive il server, e `token_version`, perché uscendo da tutti i dispositivi quel
browser non deve ricevere più niente (services/browser_push.py). In produzione le
notifiche del browser non sono mai state accese: la tabella è vuota.

Revision ID: 0020_push_language
Revises: 0019_round_outdated
Create Date: 2026-12-16
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020_push_language"
down_revision: str | None = "0019_round_outdated"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "push_subscriptions" not in inspector.get_table_names():
        return
    columns = {c["name"] for c in inspector.get_columns("push_subscriptions")}
    if "lang" not in columns:
        op.add_column("push_subscriptions",
                      sa.Column("lang", sa.String(length=5), nullable=False, server_default="it"))
    if "token_version" not in columns:
        op.add_column("push_subscriptions",
                      sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("push_subscriptions", "token_version")
    op.drop_column("push_subscriptions", "lang")
