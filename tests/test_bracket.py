"""
test_bracket.py — Il tabellone (services/bracket.py): chi gioca contro chi, e
chi salta il primo turno. Gli iscritti qui sono numeri: 1 è la testa di serie 1.
"""
from dataclasses import dataclass

import pytest

from backend.app.services.bracket import bracket_rounds, first_matches


@dataclass
class _Pairing:
    player_a_registration_id: int
    player_b_registration_id: int | None
    result: str = "A"
    table_number: int = 1


def test_the_first_two_seeds_can_only_meet_in_the_final():
    assert first_matches([1, 2, 3, 4, 5, 6, 7, 8]) == [[1, 8], [4, 5], [2, 7], [3, 6]]
    assert first_matches([1, 2, 3, 4]) == [[1, 4], [2, 3]]
    assert first_matches([1, 2]) == [[1, 2]]


@pytest.mark.parametrize("players", range(2, 33))
def test_byes_are_only_in_the_first_round_and_for_the_best_seeds(players):
    matches = first_matches(list(range(1, players + 1)))
    byes = [m[0] for m in matches if len(m) == 1]
    size = 1
    while size < players:
        size *= 2
    assert sorted(byes) == list(range(1, size - players + 1))
    # Dopo il primo turno i rimasti sono una potenza di due: nessuno salta più.
    assert len(matches) == max(1, size // 2)


def test_five_players_play_everybody_to_the_final():
    """Uno saltava due turni e arrivava in finale senza giocare."""
    seeds = [1, 2, 3, 4, 5]
    first = [_Pairing(m[0], m[1] if len(m) > 1 else None) for m in first_matches(seeds)]
    _, second = bracket_rounds([first], seeds)
    assert [len(m) for m in second] == [2, 2]
    assert second == [[1, 4], [2, 3]]


def test_table_numbers_do_not_change_the_bracket():
    """Un tavolo fisso sposta il numero del tavolo, non l'incontro successivo."""
    seeds = [1, 2, 3, 4, 5, 6, 7, 8]
    first = [_Pairing(1, 8, table_number=9), _Pairing(4, 5, table_number=1),
             _Pairing(2, 7, table_number=2), _Pairing(3, 6, table_number=3)]
    ordered, following = bracket_rounds([first[::-1]], seeds)
    assert [p.player_a_registration_id for p in ordered[0]] == [1, 4, 2, 3]
    assert following == [[1, 4], [2, 3]]
    second = [_Pairing(2, 3, "B", table_number=1), _Pairing(1, 4, "A", table_number=9)]
    ordered, following = bracket_rounds([first, second], seeds)
    assert [p.player_a_registration_id for p in ordered[1]] == [1, 2]
    assert following == [[1, 3]]


def test_a_round_written_by_hand_follows_its_tables():
    seeds = [1, 2, 3, 4]
    by_hand = [_Pairing(3, 4, "A", table_number=2), _Pairing(1, 2, "B", table_number=1)]
    ordered, following = bracket_rounds([by_hand], seeds)
    assert [p.table_number for p in ordered[0]] == [1, 2]
    assert following == [[2, 3]]


def test_nobody_gets_two_byes_in_a_bracket_written_by_hand():
    seeds = [1, 2, 3, 4, 5]
    by_hand = [_Pairing(1, 2, "A", 1), _Pairing(3, 4, "A", 2), _Pairing(5, None, "A", 3)]
    _, following = bracket_rounds([by_hand], seeds)
    assert [5] not in following
    assert sorted(len(m) for m in following) == [1, 2]


def test_one_player_left_means_the_bracket_is_over():
    _, following = bracket_rounds([[_Pairing(1, 2, "B")]], [1, 2])
    assert following == [[2]]
