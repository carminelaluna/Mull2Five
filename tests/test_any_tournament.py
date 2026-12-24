"""
test_any_tournament.py — Tornei interi, giocati a caso, con le regole sempre vere.

Invece di un esempio scelto a mano, tanti tornei di grandezze diverse con risultati,
pareggi e ritiri a caso (sempre gli stessi, il seme è scritto). Dopo ogni turno si
controlla quello che vale per qualunque torneo, e la classifica si rifà qui da capo,
con le formule del regolamento scritte una seconda volta: se le due non sono uguali,
una delle due è sbagliata.
"""
import math
import random

import pytest

from backend.app.core.clock import local_today
from tests.world import PASSWORD

RESULTS = [(2, 0), (2, 1), (1, 2), (0, 2), (1, 1), (1, 0), (0, 0)]
FLOOR = 0.33


@pytest.fixture
def shop(client):
    account = {"email": "caso@example.com", "display_name": "Caso", "password": PASSWORD, "role": "organizer"}
    token = client.post("/api/auth/register", json=account).json()["access_token"]
    head = {"Authorization": f"Bearer {token}"}

    def call(method, path, json=None, ok=(200, 201, 204)):
        answer = client.request(method, f"/api{path}", headers=head, json=json)
        assert answer.status_code in ok, f"{method} {path}: {answer.status_code} {answer.text[:300]}"
        return answer.json() if answer.content else None
    call("POST", "/organizations/mine", {"name": "Negozio a caso"})
    return call


def new_tournament(call, players, **fields):
    tid = call("POST", "/tournaments", {
        "name": "A caso", "format": "Modern", "starts_on": str(local_today()), "capacity": 64, "entry_fee_cents": 0,
        "currency": "EUR", "status": "published", "pay_at_event": True, "decklist_required": False,
        "pairings_public": True, "standings_public": True, **fields})["id"]
    csv = "email,name\n" + "\n".join(f"caso-{n:02d}@example.com,Giocatore {n:02d}" for n in range(players))
    call("POST", f"/tournaments/{tid}/import", {"csv_text": csv, "mark_paid": True, "dry_run": False})
    regs = call("GET", f"/tournaments/{tid}/registrations?page_size=200")
    regs = regs["items"] if isinstance(regs, dict) else regs
    assert len(regs) == players
    return tid, [reg["id"] for reg in regs]


def seats(round_):
    return [(p["player_a_registration_id"], p["player_b_registration_id"]) for p in round_["pairings"]]


class Book:
    """Il registro tenuto a mano: chi ha giocato con chi, e come è finita."""

    def __init__(self, players):
        self.games = {pid: [] for pid in players}   # (avversario, vinte, perse, pari)

    def write(self, a, b, wins_a, wins_b, draws=0):
        self.games[a].append((b, wins_a, wins_b, draws))
        if b:
            self.games[b].append((a, wins_b, wins_a, draws))

    def points(self, pid):
        return sum(3 if o is None or w > lost else 1 if w == lost else 0 for o, w, lost, _ in self.games[pid])

    def match_win(self, pid):
        played = len(self.games[pid])
        return max(self.points(pid) / (3 * played), FLOOR) if played else 0

    def game_win(self, pid):
        if not self.games[pid]:
            return 0
        total = sum(w + lost + d for _, w, lost, d in self.games[pid])
        scored = sum(3 * w + d for _, w, _, d in self.games[pid])
        return max(scored / (3 * total) if total else 0, FLOOR)

    def opponents(self, pid, value):
        values = [value(o) for o, *_ in self.games[pid] if o is not None]
        return sum(values) / len(values) if values else 0

    def rank(self, pid):
        return tuple(round(v, 6) for v in (self.points(pid), self.opponents(pid, self.match_win), self.game_win(pid),
                                           self.opponents(pid, self.game_win)))


def check_standings(call, tid, book):
    rows = call("GET", f"/tournaments/{tid}/standings")
    seen = [row["registration_id"] for row in rows]
    assert len(seen) == len(set(seen))
    assert [row["position"] for row in rows] == list(range(1, len(rows) + 1))
    for row in rows:
        points, omw, gw, ogw = book.rank(row["registration_id"])
        assert row["points"] == points, row
        assert abs(row["opponent_match_win_percentage"] - omw * 100) < 0.11, (row, omw)
        assert abs(row["game_win_percentage"] - gw * 100) < 0.11, (row, gw)
        assert abs(row["opponent_game_win_percentage"] - ogw * 100) < 0.11, (row, ogw)
    ranks = [book.rank(pid) for pid in seen]
    assert ranks == sorted(ranks, reverse=True)
    return rows


@pytest.mark.parametrize("seed", range(14))
def test_a_swiss_tournament_played_at_random(shop, seed):
    call, rng = shop, random.Random(seed)
    players = [2, 3, 4, 5, 6, 7, 8, 9, 11, 13, 16, 17, 21, 24][seed]
    tid, regs = new_tournament(call, players)
    book, playing, byes, met = Book(regs), set(regs), {}, set()
    round_ = call("POST", f"/tournaments/{tid}/start")
    planned = max(1, math.ceil(math.log2(players)))

    for number in range(1, planned + 1):
        pairs = seats(round_)
        # Ognuno siede una volta sola, nessuno resta in piedi, al massimo uno riposa.
        seated = [pid for pair in pairs for pid in pair if pid]
        assert sorted(seated) == sorted(playing)
        resting = [a for a, b in pairs if b is None]
        assert len(resting) == len(playing) % 2
        tables = [p["table_number"] for p in round_["pairings"] if p["player_b_registration_id"]]
        assert len(tables) == len(set(tables))
        for pid in resting:
            byes[pid] = byes.get(pid, 0) + 1
            assert byes[pid] == 1 or len(byes) >= len(playing), "secondo bye con altri che non l'hanno avuto"
            book.write(pid, None, 2, 0)
        for pair in pairs:
            if pair[1]:
                assert frozenset(pair) not in met or len(playing) <= number + 1, "rivincita evitabile"
                met.add(frozenset(pair))

        for pairing in round_["pairings"]:
            a, b = pairing["player_a_registration_id"], pairing["player_b_registration_id"]
            if b:
                wins_a, wins_b = rng.choice(RESULTS)
                call("PATCH", f"/tournaments/{tid}/pairings/{pairing['id']}/result", {"match_wins_a": wins_a, "match_wins_b": wins_b})
                book.write(a, b, wins_a, wins_b)
        check_standings(call, tid, book)
        if number == planned:
            break
        # Qualcuno va a casa, ma si resta sempre almeno in due.
        if len(playing) > 4 and rng.random() < 0.5:
            gone = rng.choice(sorted(playing))
            call("PATCH", f"/tournaments/{tid}/registrations/{gone}/drop?dropped=true")
            playing.discard(gone)
        round_ = call("POST", f"/tournaments/{tid}/rounds")

    call("POST", f"/tournaments/{tid}/close")
    rows = check_standings(call, tid, book)
    # Quello che vede il pubblico è la stessa classifica, nello stesso ordine.
    public = call("GET", f"/tournaments/{tid}/public-results")
    assert [row["name"] for row in public["standings"]] == [row["name"] for row in rows]


@pytest.mark.parametrize("players", [2, 3, 5, 6, 8, 11, 16])
def test_a_knockout_has_one_winner_who_never_lost(shop, players):
    call, rng = shop, random.Random(players)
    tid, regs = new_tournament(call, players, structure="single_elimination")
    round_ = call("POST", f"/tournaments/{tid}/start")
    alive, rounds = set(regs), 0
    while True:
        rounds += 1
        pairs = seats(round_)
        assert sorted(pid for pair in pairs for pid in pair if pid) == sorted(alive)
        assert rounds == 1 or all(b for _, b in pairs), "un bye dopo il primo turno"
        for pairing in round_["pairings"]:
            a, b = pairing["player_a_registration_id"], pairing["player_b_registration_id"]
            if b:
                first = rng.random() < 0.5
                call("PATCH", f"/tournaments/{tid}/pairings/{pairing['id']}/result",
                     {"match_wins_a": 2 if first else 0, "match_wins_b": 0 if first else 2})
                alive.discard(b if first else a)
        if len(alive) == 1:
            break
        round_ = call("POST", f"/tournaments/{tid}/rounds")
    assert rounds == math.ceil(math.log2(players))
    call("POST", f"/tournaments/{tid}/close")
    assert call("GET", f"/tournaments/{tid}/standings")[0]["registration_id"] in alive


@pytest.mark.parametrize("fee", [1, 99, 500, 1999, 100_000])
@pytest.mark.parametrize("percent, cents", [(0, 0), (1, 0), (33, 0), (50, 0), (99, 0), (100, 0), (0, 1), (0, 500), (0, 10**6)])
def test_a_discount_never_makes_a_strange_price(fee, percent, cents):
    """Mai sotto zero, mai sopra la quota, mai mezzi centesimi, e uno sconto non può alzare il prezzo."""
    from types import SimpleNamespace

    from backend.app.services.payments import amount_due

    tournament = SimpleNamespace(entry_fee_cents=fee)
    code = SimpleNamespace(percent_off=percent, cents_off=cents)
    price = amount_due(SimpleNamespace(tournament=tournament, discount_code=code))
    assert isinstance(price, int) and 0 <= price <= fee
    # Il prezzo giusto, al mezzo centesimo di arrotondamento.
    assert abs(price - (fee * (100 - percent) / 100 if percent else max(0, fee - cents))) <= 0.5
    if percent == 100 or cents >= fee:
        assert price == 0
