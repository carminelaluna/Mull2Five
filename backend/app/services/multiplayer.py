"""
multiplayer.py — I tavoli da quattro: abbinamenti, tabellone e classifica di Commander.

Funzioni pure su numeri, senza database (tests/test_multiplayer.py). Seguono il
«Multiplayer Tournament Addendum» di TopDeck (topdeck.gg/mtr-ipg-addendum, letto il
31/12/2026): spareggi mai sotto il 20%, un bye vale come tre avversari al 20%, in
finale una patta la vince chi è messo meglio.

Le regole di un turno, dalla più importante:
1. meno tavoli da tre possibile, e nessuno resta fermo (solo in cinque c'è un bye);
2. nessuno rigioca contro chi ha già incontrato, se si può evitare;
3. in un tavolo da tre non ci va chi c'è già stato;
4. si gioca con chi ha gli stessi punti, o i più vicini possibile;
5. a pari punti decide il caso.
"""
import random
from collections import Counter
from dataclasses import dataclass, field

SEATS = 4
REMATCH = 10**12       # più di qualunque differenza di punti
THREE_AGAIN = 10**10   # tornare a un tavolo da tre: peggio dei punti, meglio di un reincontro
NEAR = 10              # oltre questa distanza fra i tavoli uno scambio non serve quasi mai
TRIES = 12             # partenze diverse nei tornei piccoli, dove i reincontri sono difficili da evitare
SMALL = 40

FLOOR = 0.20
BYE_OPPONENTS = 3


def table_sizes(players: int) -> list[int]:
    """Quanti posti ha ogni tavolo. Con meno di tre non si gioca; 1 è il bye."""
    if players < 3:
        return []
    threes = -players % SEATS
    if threes * 3 > players:         # solo con cinque
        return [SEATS, 1]
    return [SEATS] * ((players - threes * 3) // SEATS) + [3] * threes


def first_tables(players: list[int], rng: random.Random) -> list[list[int]]:
    """Il primo turno: tutto a caso, anche il posto al tavolo."""
    shuffled = players[:]
    rng.shuffle(shuffled)
    return _split(shuffled, table_sizes(len(shuffled)))


def next_tables(
    ranking: list[int],
    points: dict[int, int],
    played: Counter[frozenset],
    had_bye: set[int],
    had_three: set[int],
    rng: random.Random,
) -> list[list[int]]:
    """I tavoli del turno, dal primo all'ultimo; il posto è l'ordine nel tavolo.

    `ranking` è la classifica dal primo all'ultimo; `played` conta quante volte
    ogni coppia si è già incontrata.
    """
    sizes = table_sizes(len(ranking))
    if not sizes:
        return []
    playing, alone = ranking[:], []
    if sizes[-1] == 1:
        alone = [next((p for p in reversed(ranking) if p not in had_bye), ranking[-1])]
        playing.remove(alone[0])
        sizes = sizes[:-1]

    def cost(table: list[int]) -> int:
        total = sum(THREE_AGAIN for p in table if p in had_three) if len(table) == 3 else 0
        for i, a in enumerate(table):
            for b in table[i + 1:]:
                total += (points[a] - points[b]) ** 2 + REMATCH * played[frozenset((a, b))]
        return total

    best, best_cost = [], None
    for _ in range(TRIES if len(playing) <= SMALL else 1):
        order = sorted(playing)
        rng.shuffle(order)
        order.sort(key=lambda p: -points[p])
        tables = _improve(_split(order, sizes), cost)
        total = sum(map(cost, tables))
        if best_cost is None or total < best_cost:
            best, best_cost = tables, total
        if best_cost < THREE_AGAIN:       # niente reincontri: un'altra partenza cambia poco
            break
    rank = {player: index for index, player in enumerate(ranking)}
    best.sort(key=lambda table: min(rank[p] for p in table))
    for table in best:
        rng.shuffle(table)
    return best + ([alone] if alone else [])


def _split(players: list[int], sizes: list[int]) -> list[list[int]]:
    rest = iter(players)
    return [[next(rest) for _ in range(size)] for size in sizes]


def _improve(tables: list[list[int]], cost) -> list[list[int]]:
    """Scambia due giocatori fra tavoli vicini finché uno scambio fa risparmiare."""
    costs = [cost(table) for table in tables]
    changed = True
    while changed:
        changed = False
        for i in range(len(tables)):
            for j in range(i + 1, min(i + 1 + NEAR, len(tables))):
                if not costs[i] and not costs[j]:
                    continue
                for x in range(len(tables[i])):
                    for y in range(len(tables[j])):
                        tables[i][x], tables[j][y] = tables[j][y], tables[i][x]
                        one, two = cost(tables[i]), cost(tables[j])
                        if one + two < costs[i] + costs[j]:
                            costs[i], costs[j] = one, two
                            changed = True
                        else:
                            tables[i][x], tables[j][y] = tables[j][y], tables[i][x]
    return tables


def default_rounds(players: int) -> int:
    """I turni consigliati dall'addendum: a quattro ne bastano meno che a due."""
    for limit, rounds in ((16, 3), (34, 4), (128, 5), (208, 6), (304, 7), (540, 8), (960, 9)):
        if players <= limit:
            return rounds
    return 10


def bracket_tables(seeds: list[int], cut: int) -> list[list[int]]:
    """Il primo turno del tabellone: la finale, o quattro tavoli da 1-8-9-16 a 4-5-12-13.
    Il posto al tavolo lo dà la classifica: comincia chi è messo meglio."""
    if cut < 16 or len(seeds) < 12:      # con meno di dodici un tavolo resterebbe da due
        return [seeds[:SEATS]]
    return [[seeds[i] for i in (first, 7 - first, 8 + first, 15 - first) if i < len(seeds)] for first in range(SEATS)]


def advances(table: list[int], winner: int | None, seeds: list[int]) -> int:
    """Chi passa il turno: chi ha vinto o, se è patta, il meglio classificato."""
    return winner if winner is not None else min(table, key=seeds.index)


@dataclass
class Table:
    players: list[int]           # uno solo: il bye
    winner: int | None = None
    drawn: bool = False          # senza vincitore e senza patta non è ancora finito
    lost: list[int] = field(default_factory=list)   # chi ha perso a tavolino: anche se è patta


def compute_standings(players: list[int], tables: list[Table], win: int = 5, draw: int = 1, loss: int = 0) -> list[dict]:
    """La classifica: punti, poi quanto hanno vinto gli avversari (OMW%), poi gli
    avversari degli avversari. Le percentuali escono da 0 a 100, a un decimale."""
    points, record = Counter(), {p: [0, 0, 0] for p in players}    # vittorie, sconfitte, patte
    opponents: dict[int, list[int | None]] = {p: [] for p in players}
    for table in tables:
        if len(table.players) == 1:
            [alone] = table.players
            points[alone] += win
            record[alone][0] += 1
            opponents[alone] += [None] * BYE_OPPONENTS
            continue
        if table.winner is None and not table.drawn:
            continue
        for p in table.players:
            opponents[p] += [other for other in table.players if other != p]
            outcome = 0 if p == table.winner else 2 if table.drawn and p not in table.lost else 1
            record[p][outcome] += 1
            points[p] += (win, loss, draw)[outcome]

    def average(values: list[float]) -> float:
        return round(sum(values) / len(values), 10) if values else 0.0

    def of(values: dict[int, float], p: int) -> float:
        return average([FLOOR if o is None else values[o] for o in opponents[p]])

    own = {p: max(points[p] / (win * sum(record[p])), FLOOR) if sum(record[p]) else 0.0 for p in players}
    omw = {p: of(own, p) for p in players}
    oomw = {p: of(omw, p) for p in players}
    order = sorted(players, key=lambda p: (points[p], omw[p], oomw[p]), reverse=True)
    return [{
        "position": position, "registration_id": p, "points": points[p],
        "record": "/".join(map(str, record[p])),
        "match_win_percentage": round(own[p] * 100, 1),
        "opponent_match_win_percentage": round(omw[p] * 100, 1),
        "opponent_opponent_win_percentage": round(oomw[p] * 100, 1),
    } for position, p in enumerate(order, start=1)]
