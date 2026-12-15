"""Il codice dei tornei nei link, al posto del numero progressivo.

Una colonna su `tournaments`, `public_id`: i tornei che ci sono ne ricevono uno
a testa, quelli nuovi lo prendono dal modello. I link col numero restano validi
(`tournament_by_ref` in services/tournament_access.py).

Resta facoltativa: mentre il sito nuovo parte, quello vecchio risponde ancora e
crea tornei senza codice. Di quelli i link portano il numero, come prima.

Revision ID: 0018_tournament_public_id
Revises: 0017_store_closed_at
Create Date: 2026-12-15
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from backend.app.models import new_tournament_code

revision: str = "0018_tournament_public_id"
down_revision: str | None = "0017_store_closed_at"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEX = "ix_tournaments_public_id"


def upgrade() -> None:
    bind = op.get_bind()
    if "tournaments" not in sa.inspect(bind).get_table_names():
        return
    if "public_id" not in {c["name"] for c in sa.inspect(bind).get_columns("tournaments")}:
        # Senza default: PostgreSQL aggiunge la colonna senza riscrivere la tabella.
        op.add_column("tournaments", sa.Column("public_id", sa.String(16), nullable=True))
    missing = bind.execute(sa.text(
        "SELECT id FROM tournaments WHERE public_id IS NULL OR public_id = ''"
    )).scalars().all()
    if missing:
        bind.execute(sa.text("UPDATE tournaments SET public_id = :code WHERE id = :id"),
                     [{"id": tid, "code": new_tournament_code()} for tid in missing])
    # L'indice unico per ultimo, quando ogni riga ha già il suo codice.
    if INDEX not in {i["name"] for i in sa.inspect(bind).get_indexes("tournaments")}:
        op.create_index(INDEX, "tournaments", ["public_id"], unique=True)


def downgrade() -> None:
    op.drop_index(INDEX, table_name="tournaments")
    op.drop_column("tournaments", "public_id")
