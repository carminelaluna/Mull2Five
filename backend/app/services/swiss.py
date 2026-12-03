"""
swiss.py — Gli abbinamenti di un turno svizzero.

Funzioni pure su numeri, senza database (tests/test_swiss.py). Valgono per i
giocatori, per i pod e per le squadre. Le regole, dalla più importante:
1. nessuno rigioca contro lo stesso avversario, se si può evitare;
2. si gioca contro chi ha gli stessi punti, o il più vicino possibile;
3. il bye va al più basso in classifica che non l'ha ancora avuto;
4. a pari punti decide il caso.

Ogni coppia ha un costo, e si cerca il turno che costa meno. Prima si prendeva
il primo avversario libero scendendo la classifica, senza tornare indietro: gli
ultimi restavano con le coppie già giocate, anche quando un altro turno le
evitava (con 6 giocatori una volta su due, 03/12/2026).
"""
import random
from collections import Counter

REMATCH = 10**9        # più di qualunque differenza di punti
STEP = 10**4           # un punto di differenza pesa più dell'ordine in classifica
EXACT_UP_TO = 40       # oltre, la ricerca esatta non serve e costa troppo
SEARCH_LIMIT = 20_000  # tentativi della ricerca esatta

Pair = tuple[int, int | None]


def swiss_pairs(
    ranking: list[int],
    points: dict[int, int],
    played: Counter[frozenset],
    had_bye: set[int],
    rng: random.Random,
) -> list[Pair]:
    """Le coppie del turno, dal primo tavolo all'ultimo; il bye (None) è in fondo.

    `ranking` è la classifica dal primo all'ultimo; `played` conta quante volte
    ogni coppia si è già incontrata.
    """
    if not ranking:
        return []
    rank = {player: index for index, player in enumerate(ranking)}
    order = sorted(ranking)
    rng.shuffle(order)
    order.sort(key=lambda player: -points[player])
    lowest = points[order[-1]]

    def cost(a: int, b: int | None) -> int:
        if b is None:
            waste = STEP * (points[a] - lowest) ** 2 + len(ranking) - 1 - rank[a]
            return waste + (REMATCH if a in had_bye else 0)
        return STEP * (points[a] - points[b]) ** 2 + REMATCH * played[frozenset((a, b))]

    # Chi avrà il bye è la scelta con meno strade: si parte da lì.
    players: list[int | None] = list(order)
    if len(players) % 2:
        players.insert(0, None)
    pairs = _improve(_greedy(players, cost), cost)
    if len(players) <= EXACT_UP_TO:
        pairs = _search(players, points, lowest, cost, pairs)

    seated = [(a, b) if b is None or (a is not None and rank[a] < rank[b]) else (b, a) for a, b in pairs]
    return sorted(seated, key=lambda pair: (pair[1] is None, rank[pair[0]]))


def _between(a, b, cost) -> int:
    return cost(b, None) if a is None else cost(a, b)


def _greedy(players: list, cost) -> list[tuple]:
    """Un primo turno: ognuno con l'avversario che costa meno fra i rimasti."""
    remaining, pairs = players[:], []
    while remaining:
        first = remaining.pop(0)
        best = min(range(len(remaining)), key=lambda i: _between(first, remaining[i], cost))
        pairs.append((first, remaining.pop(best)))
    return pairs


def _improve(pairs: list[tuple], cost) -> list[tuple]:
    """Scambia gli avversari fra due coppie finché uno scambio fa risparmiare."""
    pairs, changed = pairs[:], True
    while changed:
        changed = False
        for i in range(len(pairs)):
            for j in range(i + 1, len(pairs)):
                (a, b), (c, d) = pairs[i], pairs[j]
                now = _pair_cost(pairs[i], cost) + _pair_cost(pairs[j], cost)
                if now == 0:
                    continue
                for swap in (((a, c), (b, d)), ((a, d), (b, c))):
                    if _pair_cost(swap[0], cost) + _pair_cost(swap[1], cost) < now:
                        pairs[i], pairs[j] = swap
                        changed = True
                        break
    return pairs


def _pair_cost(pair: tuple, cost) -> int:
    a, b = pair
    return _between(b, a, cost) if b is None else _between(a, b, cost)


def _search(players: list, points: dict[int, int], lowest: int, cost, found: list[tuple]) -> list[tuple]:
    """Il turno migliore in assoluto, provando le coppie una alla volta.

    Una strada si lascia appena non può più battere il turno migliore trovato:
    il minimo che le resta da pagare è abbinare i rimasti in fila, per punti,
    come se nessuno si fosse mai incontrato.
    """
    best, best_cost = found, sum(_pair_cost(pair, cost) for pair in found)
    steps = 0

    def least(remaining: list) -> int:
        values = [points[player] if player is not None else lowest for player in remaining]
        if remaining and remaining[0] is None:
            values = values[1:] + values[:1]     # il bye vale come l'ultimo
        return sum(STEP * (values[i] - values[i + 1]) ** 2 for i in range(0, len(values), 2))

    def walk(remaining: list, pairs: list[tuple], spent: int) -> None:
        nonlocal best, best_cost, steps
        if not remaining:
            best, best_cost = pairs[:], spent
            return
        first, others = remaining[0], remaining[1:]
        choices = sorted((_between(first, other, cost), i) for i, other in enumerate(others))
        for price, i in choices:
            steps += 1
            if steps > SEARCH_LIMIT:
                return
            rest = others[:i] + others[i + 1:]
            if spent + price + least(rest) >= best_cost:
                continue
            pairs.append((first, others[i]))
            walk(rest, pairs, spent + price)
            pairs.pop()

    walk(players, [], 0)
    return best
