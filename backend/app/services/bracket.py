"""
bracket.py — Il tabellone: Top cut ed eliminazione diretta.

Funzioni pure, senza database (tests/test_bracket.py). Il tabellone è quello
classico: l'1 e il 2 si incontrano solo in finale, e se i giocatori non sono una
potenza di due i migliori saltano il primo turno (e solo quello).

L'ordine degli incontri si ricava dal tabellone stesso, mai dal numero del
tavolo: un tavolo fisso faceva incontrare in semifinale le persone sbagliate.
"""


def top_cut_for(players: int, table_size: int = 2) -> int:
    """La Top cut automatica (`top_cut_size` a zero): 4 fino a 16 giocatori, 8 da 17 in su.
    A tavoli da quattro è una finale sola. Gli stessi numeri stanno in console.js e nell'app."""
    return 4 if table_size > 2 or players <= 16 else 8


def bracket_slots(size: int) -> list[int]:
    """Le teste di serie (da 0) nell'ordine del tabellone: con 8 sono
    1-8, 4-5, 2-7 e 3-6."""
    slots = [0]
    while len(slots) < size:
        last = 2 * len(slots) - 1
        slots = [seed for slot in slots for seed in (slot, last - slot)]
    return slots


def first_matches(seeds: list[int]) -> list[list[int]]:
    """Gli incontri del primo turno, dall'alto in basso. Uno da solo ha il bye."""
    slots = bracket_slots(len(seeds))
    if len(slots) == 1:
        return [seeds[:]] if seeds else []
    return [[seeds[slot] for slot in slots[i:i + 2] if slot < len(seeds)] for i in range(0, len(slots), 2)]


def _next_matches(winners: list[int], had_bye: set[int]) -> list[list[int]]:
    """I vincitori a due a due. Sono dispari solo in un tabellone scritto a mano:
    allora il bye va a chi non l'ha ancora avuto."""
    alone = None
    if len(winners) > 1 and len(winners) % 2:
        alone = next((w for w in reversed(winners) if w not in had_bye), winners[-1])
    playing = [w for w in winners if w != alone]
    matches = [playing[i:i + 2] for i in range(0, len(playing), 2)]
    return matches + ([[alone]] if alone is not None else [])


def players_of(pairing) -> list[int]:
    return [rid for rid in (pairing.player_a_registration_id, pairing.player_b_registration_id) if rid is not None]


def winner_of(pairing) -> int | None:
    if pairing.player_b_registration_id is None or pairing.result == "A":
        return pairing.player_a_registration_id
    return pairing.player_b_registration_id if pairing.result == "B" else None


def bracket_rounds(rounds: list[list], seeds: list[int]) -> tuple[list[list], list[list[int]]]:
    """I turni del tabellone con gli incontri in ordine, e gli incontri del turno dopo.

    `rounds` sono gli abbinamenti turno per turno, `seeds` i giocatori dal più
    forte. Un turno scritto a mano con incontri diversi da quelli previsti segue
    l'ordine dei suoi tavoli.
    """
    expected, had_bye, ordered = first_matches(seeds), set(), []
    for pairings in rounds:
        place = {frozenset(match): i for i, match in enumerate(expected)}
        if all(frozenset(players_of(p)) in place for p in pairings):
            in_order = sorted(pairings, key=lambda p: place[frozenset(players_of(p))])
        else:
            in_order = sorted(pairings, key=lambda p: p.table_number)
        ordered.append(in_order)
        had_bye |= {p.player_a_registration_id for p in pairings if p.player_b_registration_id is None}
        winners = [winner for p in in_order if (winner := winner_of(p)) is not None]
        expected = _next_matches(winners, had_bye)
    return ordered, expected
