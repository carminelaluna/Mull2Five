"""Il motore dei tavoli da quattro (services/multiplayer.py), senza database."""
import random
from collections import Counter

import pytest

from backend.app.services.multiplayer import (
    Table,
    advances,
    bracket_tables,
    compute_standings,
    first_tables,
    next_tables,
    table_sizes,
)


@pytest.mark.parametrize(("players", "sizes"), [
    (2, []), (3, [3]), (4, [4]), (5, [4, 1]), (6, [3, 3]), (7, [4, 3]), (9, [3, 3, 3]), (10, [4, 3, 3]), (12, [4, 4, 4]),
])
def test_the_fewest_tables_of_three_and_nobody_waits(players, sizes):
    assert table_sizes(players) == sizes


def test_everybody_sits_once_whatever_the_number():
    for players in range(3, 131):
        ranking = list(range(players))
        nobody_yet = Counter(), set(), set()
        for tables in (first_tables(ranking, random.Random(7)),
                       next_tables(ranking, dict.fromkeys(ranking, 0), *nobody_yet, random.Random(7))):
            assert sorted(p for table in tables for p in table) == ranking
            assert [len(table) for table in tables].count(3) == (0 if players == 5 else -players % 4)


def _tournament(players: int, rounds: int, seed: int) -> tuple[int, Counter]:
    """Un torneo finto: quante volte due persone si sono riviste, e chi è stato ai tavoli da tre."""
    rng, ranking, tables = random.Random(seed), list(range(players)), []
    played, had_bye, three, again = Counter(), set(), Counter(), 0
    for number in range(rounds):
        rows = compute_standings(ranking, tables)
        order = [row["registration_id"] for row in rows]
        points = {row["registration_id"]: row["points"] for row in rows}
        drawn = next_tables(order, points, played, had_bye, set(three), rng) if number else first_tables(ranking, rng)
        for table in drawn:
            if len(table) == 1:
                assert table[0] not in had_bye, "due bye alla stessa persona"
                had_bye.add(table[0])
            if len(table) == 3:
                three.update(table)
            for i, a in enumerate(table):
                for b in table[i + 1:]:
                    again += bool(played[frozenset((a, b))])
                    played[frozenset((a, b))] += 1
            tables.append(Table(table, winner=rng.choice(table)))
    return again, three


@pytest.mark.parametrize(("players", "rounds"), [(16, 3), (23, 4), (32, 5), (64, 5)])
def test_nobody_meets_twice_when_it_can_be_avoided(players, rounds):
    for seed in range(5):
        again, three = _tournament(players, rounds, seed)
        assert again == 0
        assert max(three.values(), default=0) <= 1


def test_with_five_players_the_bye_goes_around():
    for seed in range(5):
        _tournament(5, 5, seed)


def test_the_same_seed_draws_the_same_round():
    ranking = list(range(21))
    points = {p: 5 * (p % 3) for p in ranking}
    one, two = (next_tables(ranking, points, Counter(), set(), set(), random.Random(3)) for _ in range(2))
    assert one == two


def test_the_standings_worked_out_by_hand():
    # Primo turno: vince 1, l'altro tavolo è patta. Secondo: vince 1, vince 5.
    rows = compute_standings(list(range(1, 9)), [
        Table([1, 2, 3, 4], winner=1), Table([5, 6, 7, 8], drawn=True),
        Table([1, 2, 5, 6], winner=1), Table([3, 4, 7, 8], winner=3),
    ])
    by_id = {row["registration_id"]: row for row in rows}
    assert [by_id[p]["points"] for p in range(1, 9)] == [10, 0, 5, 0, 1, 1, 1, 1]
    assert [by_id[p]["record"] for p in (1, 2, 3, 5)] == ["2/0/0", "0/2/0", "1/1/0", "0/1/1"]
    # Gli avversari di 1: 2 e 4 a zero (valgono il 20%), 3 al 50%, 2 di nuovo, 5 e 6 al 10% (20%).
    assert by_id[1]["opponent_match_win_percentage"] == 25.0
    # Gli avversari di 2: 1 al 100% due volte, 3 al 50%, gli altri al 20%.
    assert by_id[2]["opponent_match_win_percentage"] == 51.7
    assert [row["registration_id"] for row in rows[:2]] == [1, 3]


def test_a_bye_is_a_win_against_three_players_at_the_minimum():
    [first, *_] = compute_standings([1, 2, 3, 4, 5], [Table([5]), Table([1, 2, 3, 4], drawn=True)])
    assert (first["registration_id"], first["points"], first["record"]) == (5, 5, "1/0/0")
    assert first["opponent_match_win_percentage"] == 20.0


def test_a_table_still_playing_counts_for_nobody():
    rows = compute_standings([1, 2, 3, 4], [Table([1, 2, 3, 4])])
    assert {row["points"] for row in rows} == {0} and {row["record"] for row in rows} == {"0/0/0"}


def test_the_top_sixteen_and_the_final():
    seeds = list(range(1, 17))
    assert bracket_tables(seeds, 16) == [[1, 8, 9, 16], [2, 7, 10, 15], [3, 6, 11, 14], [4, 5, 12, 13]]
    assert bracket_tables(seeds, 4) == [[1, 2, 3, 4]]
    assert [len(table) for table in bracket_tables(seeds[:12], 16)] == [3, 3, 3, 3]
    assert bracket_tables(seeds[:11], 16) == [[1, 2, 3, 4]], "un tavolo da due non è una partita di Commander"


def test_a_drawn_final_goes_to_the_best_placed():
    assert advances([9, 2, 7], None, [2, 7, 9]) == 2
    assert advances([9, 2, 7], 9, [2, 7, 9]) == 9
