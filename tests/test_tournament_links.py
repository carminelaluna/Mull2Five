"""
test_tournament_links.py — Il torneo nei link: un codice casuale, non un numero.

Il codice sta negli indirizzi, l'API continua a usare il numero e i link vecchi
(QR stampati, email già partite) restano validi. In fondo, la migrazione 0018
che dà un codice ai tornei che c'erano già.
"""
from datetime import timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import StaticPool

from backend.app.core.clock import local_today
from backend.app.models import Tournament, new_tournament_code


def _organizer(client):
    client.post("/api/auth/register", json={
        "email": "link-org@example.com", "display_name": "Negozio Link",
        "password": "supersecret123", "role": "organizer",
        "age_confirmed": True, "terms_accepted": True,
    })
    login = client.post("/api/auth/login", json={"email": "link-org@example.com", "password": "supersecret123"})
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _tournament(client, org, name="Modern del venerdì"):
    created = client.post("/api/tournaments", headers=org, json={
        "name": name, "format": "Modern",
        "starts_on": str(local_today() + timedelta(days=5)), "start_time": "20:30",
        "capacity": 8, "entry_fee_cents": 0, "currency": "EUR", "status": "published",
        "pay_at_event": True, "decklist_required": False,
    })
    assert created.status_code == 201, created.text
    return created.json()


def test_il_codice_si_detta_e_non_sembra_un_numero():
    codes = {new_tournament_code() for _ in range(500)}
    assert len(codes) == 500
    for code in codes:
        assert len(code) == 10 and code[0].isalpha()
        assert not set(code) & set("01ilo")


def test_il_link_apre_il_torneo_col_codice_e_col_numero(client):
    org = _organizer(client)
    first, second = _tournament(client, org), _tournament(client, org, "Legacy")
    assert first["public_id"] and first["public_id"] != second["public_id"]

    expected = {"id": first["id"], "public_id": first["public_id"]}
    assert client.get(f"/api/tournaments/by-ref/{first['public_id']}").json() == expected
    assert client.get(f"/api/tournaments/by-ref/{first['id']}").json() == expected


@pytest.mark.parametrize("ref", ["abcdefghjk", "999999", "9" * 30, "%C2%B2", "%00", "ABC", "a-b", "a" * 200])
def test_un_link_sbagliato_e_un_404(client, ref):
    assert client.get(f"/api/tournaments/by-ref/{ref}").status_code == 404


def test_la_pagina_del_torneo_lo_chiede_intero_in_una_volta(client):
    org = _organizer(client)
    first = _tournament(client, org)
    page = client.get(f"/api/tournaments/by-ref/{first['public_id']}/detail")
    assert page.status_code == 200
    assert page.json() == client.get(f"/api/tournaments/{first['id']}").json()
    assert client.get("/api/tournaments/by-ref/abcdefghjk/detail").status_code == 404


def test_senza_codice_i_link_portano_il_numero(client, db_session):
    """Un torneo creato dalla versione vecchia del sito durante un deploy."""
    tid = _tournament(client, _organizer(client))["id"]
    tournament = db_session.get(Tournament, tid)
    tournament.public_id = None
    db_session.commit()
    assert tournament.ref == str(tid)
    assert client.get(f"/api/tournaments/by-ref/{tid}").json() == {"id": tid, "public_id": None}
    assert f"/event.html?id={tid}<" in client.get("/sitemap.xml").text


def _upgrade(connection):
    import importlib.util
    from pathlib import Path

    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    path = Path(__file__).resolve().parent.parent / "migrations/versions/0018_tournament_public_id.py"
    spec = importlib.util.spec_from_file_location("revision_0018", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with Operations.context(MigrationContext.configure(connection)):
        module.upgrade()


def test_la_migrazione_da_un_codice_a_ogni_torneo():
    engine = sa.create_engine("sqlite://", poolclass=StaticPool)
    with engine.begin() as connection:
        connection.execute(sa.text("CREATE TABLE tournaments (id INTEGER PRIMARY KEY, name VARCHAR(180))"))
        connection.execute(sa.text("INSERT INTO tournaments (id, name) VALUES (:id, :name)"),
                           [{"id": n, "name": f"Torneo {n}"} for n in (1, 2, 24)])
        _upgrade(connection)
        read = sa.text("SELECT id, public_id FROM tournaments ORDER BY id")
        before = connection.execute(read).all()
        assert [row.id for row in before] == [1, 2, 24]
        assert len({row.public_id for row in before}) == 3 and all(row.public_id for row in before)

        # Un torneo nato senza, e la revisione che riparte: lui ne riceve uno, gli
        # altri tengono il loro.
        connection.execute(sa.text("INSERT INTO tournaments (id, name) VALUES (25, 'Nato durante il deploy')"))
        _upgrade(connection)
        after = connection.execute(read).all()
        assert after[:3] == before and after[3].public_id

        index = next(i for i in sa.inspect(connection).get_indexes("tournaments")
                     if i["name"] == "ix_tournaments_public_id")
        assert index["unique"] and index["column_names"] == ["public_id"]
