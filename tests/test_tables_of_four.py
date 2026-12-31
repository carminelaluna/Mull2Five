"""
test_tables_of_four.py — Le fondamenta dei tavoli da quattro di Commander.

Lo schema (migrazione 0027) e il posto solo che dice chi siede a un tavolo,
`Pairing.seated`: chi sta al terzo o al quarto posto deve contare come gli altri.
"""
import importlib.util
import re
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import StaticPool

from backend.app.models import Notification, Pairing, Registration, Round, Tournament
from backend.app.services.notifications import notify_result_to_confirm
from backend.app.services.pairings import (
    calculate_standings,
    previous_opponents,
    swiss_field_size,
)
from backend.app.services.registrations import registered_count
from tests.test_round_redo import Floor

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def table(client, db_session):
    """Un turno con un tavolo solo, da quattro: P0, P1, P2 e P3."""
    floor = Floor(client, "four", 4)
    number = int(floor.url.rsplit("/", 1)[1])
    round_ = db_session.scalar(sa.select(Round).where(Round.tournament_id == number))
    for pairing in list(round_.pairings):
        db_session.delete(pairing)
    a, b, c, d = floor.regs
    pairing = Pairing(round_id=round_.id, table_number=1, player_a_registration_id=a, player_b_registration_id=b,
                      player_c_registration_id=c, player_d_registration_id=d)
    db_session.add(pairing)
    db_session.commit()
    return floor, pairing, number


def test_everybody_at_the_table_is_seated_in_order(table):
    floor, pairing, _ = table
    assert pairing.seated_ids == floor.regs
    assert [r.id for r in pairing.seated] == floor.regs


def test_the_third_and_the_fourth_have_played_like_the_others(table, db_session):
    floor, _, number = table
    tournament = db_session.get(Tournament, number)
    met = previous_opponents(number, db_session)
    assert len(met) == 6 and set(met.values()) == {1}, "a un tavolo da quattro si incontrano sei coppie"
    fourth = db_session.get(Registration, floor.regs[3])
    fourth.dropped = True
    db_session.commit()
    assert registered_count(number, db_session) == 4, "chi si ritira dopo aver giocato resta fra gli iscritti"
    assert swiss_field_size(tournament, []) == 4
    assert floor.regs[3] in {row.registration_id for row in calculate_standings(number, db_session)}


def test_the_fourth_sees_the_table_and_can_call_the_judge(table, client):
    floor, pairing, _ = table
    mine = client.get(f"{floor.url}/my-pairings", headers=floor.players[3])
    assert mine.status_code == 200, mine.text
    assert [p["id"] for round_ in mine.json() for p in round_["pairings"]] == [pairing.id]
    called = client.post(f"{floor.url}/pairings/{pairing.id}/judge-call", headers=floor.players[3])
    assert called.status_code in (200, 201, 204), called.text


def test_the_other_three_are_asked_to_confirm(table, db_session):
    floor, pairing, _ = table
    notify_result_to_confirm(pairing, floor.regs[2])
    db_session.commit()
    told = set(db_session.scalars(sa.select(Notification.user_id).where(Notification.kind == "result_to_confirm")))
    assert told == {r.player_id for r in pairing.seated if r.id != floor.regs[2]}


def test_nobody_asks_for_the_first_two_seats_by_hand():
    """Una condizione o un caricamento coi soli due posti si scorda il terzo e il quarto."""
    by_hand = re.compile(r"Pairing\.player_[ab]_registration_id == \w*[rR]egistration|load\(Pairing\.player_")
    found = [f"{path.name}:{number}" for path in sorted((ROOT / "backend/app").rglob("*.py"))
             for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1) if by_hand.search(line)]
    assert not found, "si usa Pairing.has_seat, seated o with_players"


# ── La migrazione ─────────────────────────────────────────────

def _run(connection, step: str, revision: str = "0027_four_player_tables") -> None:
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    spec = importlib.util.spec_from_file_location(revision, ROOT / f"migrations/versions/{revision}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with Operations.context(MigrationContext.configure(connection)):
        getattr(module, step)()


def test_the_migration_leaves_the_tables_of_two_alone():
    engine = sa.create_engine("sqlite://", poolclass=StaticPool)
    with engine.begin() as connection:
        def run(sql, rows=None):
            return connection.execute(sa.text(sql), rows or {})

        for name, columns in (("tournaments", "name TEXT"), ("registrations", "name TEXT"),
                              ("pairings", "player_a_registration_id INTEGER, player_b_registration_id INTEGER, result TEXT"),
                              ("pairing_result_reports", "pairing_id INTEGER")):
            run(f"CREATE TABLE {name} (id INTEGER PRIMARY KEY, {columns})")
        run("INSERT INTO tournaments (id, name) VALUES (:id, 'T')", [{"id": n} for n in (1, 2, 3)])
        run("INSERT INTO pairings VALUES (:id, :a, :b, 'A')", [{"id": 1, "a": 1, "b": 2}, {"id": 2, "a": 3, "b": None}])
        run("INSERT INTO pairing_result_reports VALUES (1, 1)")
        for _ in range(2):   # anche se riparte da capo
            _run(connection, "upgrade")
        # Un torneo creato dal sito vecchio, che le colonne non le conosce.
        run("INSERT INTO tournaments (id, name) VALUES (4, 'T')")
        assert set(run("SELECT table_size, points_win, points_draw, points_loss FROM tournaments").all()) == {(2, 3, 1, 0)}
        assert run("SELECT * FROM pairings").mappings().all() == [
            {"id": n, "player_a_registration_id": a, "player_b_registration_id": b, "result": "A",
             "player_c_registration_id": None, "player_d_registration_id": None, "winner_seat": None}
            for n, a, b in ((1, 1, 2), (2, 3, None))]
        _run(connection, "downgrade")
        assert run("SELECT * FROM pairings").all() == [(1, 1, 2, "A"), (2, 3, None, "A")]
        assert len(run("SELECT * FROM tournaments").all()[0]) == 2


def test_the_lost_seats_start_empty():
    engine = sa.create_engine("sqlite://", poolclass=StaticPool)
    with engine.begin() as connection:
        connection.execute(sa.text("CREATE TABLE pairings (id INTEGER PRIMARY KEY, result TEXT)"))
        connection.execute(sa.text("INSERT INTO pairings VALUES (1, 'A'), (2, '')"))
        for _ in range(2):
            _run(connection, "upgrade", "0028_lost_seats")
        connection.execute(sa.text("INSERT INTO pairings (id, result) VALUES (3, '')"))   # dal sito vecchio
        assert connection.execute(sa.text("SELECT lost_seats FROM pairings")).scalars().all() == ["", "", ""]
        _run(connection, "downgrade", "0028_lost_seats")
        assert connection.execute(sa.text("SELECT * FROM pairings")).all() == [(1, "A"), (2, ""), (3, "")]
