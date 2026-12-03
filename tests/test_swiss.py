"""
test_swiss.py — Gli abbinamenti svizzeri (services/swiss.py).

Le regole, in ordine: nessuno rigioca contro lo stesso avversario se si può
evitare, si gioca contro chi ha gli stessi punti, e a pari punti decide il caso.
"""
import random
from collections import Counter

import pytest

from backend.app.services.swiss import swiss_pairs


def _pairs(ranking, points, played=(), had_bye=(), seed=1):
    return swiss_pairs(ranking, points, Counter(frozenset(p) for p in played), set(had_bye), random.Random(seed))


def _as_sets(pairs):
    return {frozenset(pair) for pair in pairs}


def test_equal_points_play_each_other():
    points = {1: 6, 2: 6, 3: 3, 4: 3, 5: 0, 6: 0}
    assert _as_sets(_pairs([1, 2, 3, 4, 5, 6], points)) == {
        frozenset((1, 2)), frozenset((3, 4)), frozenset((5, 6))}


def test_a_rematch_at_the_bottom_changes_the_pairs_above():
    # 5 e 6 hanno già giocato: si scambiano con 3 e 4, e 1-2 resta com'è.
    points = {1: 6, 2: 6, 3: 3, 4: 3, 5: 0, 6: 0}
    pairs = _as_sets(_pairs([1, 2, 3, 4, 5, 6], points, played=[(5, 6)]))
    assert frozenset((1, 2)) in pairs
    assert frozenset((5, 6)) not in pairs


def test_only_one_way_without_rematches_is_found():
    # Di sei giocatori, tutte le coppie già giocate tranne quelle di un solo turno.
    free = {frozenset((1, 6)), frozenset((2, 5)), frozenset((3, 4))}
    played = [(a, b) for a in range(1, 7) for b in range(a + 1, 7) if frozenset((a, b)) not in free]
    points = {1: 9, 2: 9, 3: 6, 4: 3, 5: 3, 6: 0}
    assert _as_sets(_pairs([1, 2, 3, 4, 5, 6], points, played)) == free


def test_when_everybody_has_met_the_least_played_pair_again():
    played = [(1, 2), (3, 4), (1, 3), (2, 4), (1, 4), (2, 3), (1, 2), (3, 4), (1, 3), (2, 4)]
    points = {1: 3, 2: 3, 3: 3, 4: 3}
    assert _as_sets(_pairs([1, 2, 3, 4], points, played)) == {frozenset((1, 4)), frozenset((2, 3))}


def test_the_bye_goes_to_the_lowest_who_has_not_had_it():
    points = {1: 6, 2: 3, 3: 3, 4: 0, 5: 0}
    assert (5, None) in _pairs([1, 2, 3, 4, 5], points)
    assert (4, None) in _pairs([1, 2, 3, 4, 5], points, had_bye=[5])
    assert (3, None) in _pairs([1, 2, 3, 4, 5], points, had_bye=[4, 5])


def test_the_bye_moves_if_it_avoids_a_rematch():
    # Con il bye al 5 resterebbero 1, 2, 3 e 4, che fra loro hanno giocato tutti.
    played = [(1, 2), (1, 3), (1, 4), (2, 3), (2, 4), (3, 4)]
    points = {1: 3, 2: 3, 3: 3, 4: 3, 5: 3}
    pairs = _pairs([1, 2, 3, 4, 5], points, played)
    rematches = [p for p in pairs if None not in p and frozenset(p) in {frozenset(x) for x in played}]
    assert len(rematches) == 1      # due coppie fra cinque: una col 5, l'altra per forza ripetuta
    assert (5, None) not in pairs


def test_chance_decides_inside_a_score_group():
    ranking, points = list(range(1, 9)), {i: 3 for i in range(1, 9)}
    results = {frozenset(_as_sets(_pairs(ranking, points, seed=s))) for s in range(20)}
    assert len(results) > 5
    # Lo stesso sorteggio dà sempre lo stesso turno: l'anteprima è quello che poi si crea.
    assert _pairs(ranking, points, seed=7) == _pairs(ranking, points, seed=7)


def test_the_best_ranked_sit_at_the_first_tables():
    points = {1: 6, 2: 6, 3: 3, 4: 3, 5: 0, 6: 0, 7: 0}
    pairs = _pairs([1, 2, 3, 4, 5, 6, 7], points)
    assert [pair[0] for pair in pairs] == sorted((pair[0] for pair in pairs), key=[1, 2, 3, 4, 5, 6, 7].index)
    assert pairs[-1] == (7, None)
    assert pairs[0] == (1, 2)


@pytest.mark.parametrize(("players", "rounds"), [(6, 3), (7, 4), (8, 4), (9, 4), (11, 4), (16, 5), (20, 5), (33, 6), (64, 6)])
def test_a_whole_tournament_has_no_rematches(players, rounds):
    """Con i turni di un torneo normale una ripetizione si può sempre evitare.

    Sei giocatori per tre turni erano il caso peggiore: una volta su due qualcuno
    si incontrava due volte (03/12/2026).
    """
    for seed in range(15):
        rng = random.Random(seed)
        points = dict.fromkeys(range(players), 0)
        played, had_bye = Counter(), set()
        for number in range(rounds):
            ranking = sorted(points, key=lambda p: (-points[p], p))
            pairs = swiss_pairs(ranking, points, played, had_bye, random.Random(seed * 100 + number))
            assert sorted(p for pair in pairs for p in pair if p is not None) == list(range(players))
            for a, b in pairs:
                if b is None:
                    assert a not in had_bye
                    had_bye.add(a)
                    points[a] += 3
                    continue
                assert frozenset((a, b)) not in played, f"ripetizione al turno {number + 1}"
                played[frozenset((a, b))] += 1
                points[rng.choice((a, b))] += 3


def test_three_hundred_players_are_paired_quickly():
    import time

    points = {i: 3 * (i % 5) for i in range(300)}
    ranking = sorted(points, key=lambda p: (-points[p], p))
    played = Counter(frozenset((ranking[i], ranking[i + 1])) for i in range(0, 300, 2))
    start = time.perf_counter()
    pairs = _pairs(ranking, points, played)
    assert time.perf_counter() - start < 5
    assert len(pairs) == 150
    assert not any(frozenset(p) in played for p in pairs)
