"""
test_standings.py — Spareggi per gioco, su tornei scritti a mano.

I valori attesi sono calcolati a mano dai regolamenti (vedi services/standings.py):
se cambiano, è cambiata la regola, non un dettaglio.
"""
from backend.app.services.standings import Match, Player, compute_standings, rank_by_bracket


def _order(rows):
    return [r["name"] for r in rows]


def _by_name(rows):
    return {r["name"]: r for r in rows}


# ── Magic Tournament Rules (anche Lorcana e Star Wars Unlimited) ──


def _mtr_tournament():
    players = [Player(i, n) for i, n in enumerate("ABCD", start=1)]
    a, b, c, d = 1, 2, 3, 4
    matches = [
        Match(a, b, "A", 2, 0), Match(c, d, "A", 2, 0),   # turno 1
        Match(a, c, "A", 2, 1), Match(b, d, "A", 2, 0),   # turno 2
    ]
    return players, matches


def test_mtr_game_win_breaks_a_tie_on_omw():
    rows = compute_standings(*_mtr_tournament(), system="mtr")
    # B e C: 3 punti e OMW 66,5% entrambi; C ha vinto più giochi (60% contro 50%).
    assert _order(rows) == ["A", "C", "B", "D"]
    r = _by_name(rows)
    assert (r["C"]["opponent_match_win_percentage"], r["C"]["game_win_percentage"]) == (66.5, 60.0)
    assert (r["B"]["opponent_match_win_percentage"], r["B"]["game_win_percentage"]) == (66.5, 50.0)
    assert r["A"]["opponent_game_win_percentage"] == 55.0   # B 50% e C 60%


def test_mtr_percentages_never_go_below_33():
    r = _by_name(compute_standings(*_mtr_tournament(), system="mtr"))
    # D non ha vinto né un match né un gioco: per gli spareggi vale 33%, non 0.
    assert r["D"]["match_win_percentage"] == 33.0
    assert r["D"]["game_win_percentage"] == 33.0


def test_mtr_only_unfinished_games_still_count_as_33():
    """Uno 0-0 non ha giochi da contare: valeva 0%, sotto chi li aveva persi tutti."""
    r = _by_name(compute_standings([Player(1, "A"), Player(2, "B")], [Match(1, 2, "D", 0, 0)], system="mtr"))
    assert r["A"]["game_win_percentage"] == r["B"]["opponent_game_win_percentage"] == 33.0


def test_mtr_standings_match_eventlink():
    """Un torneo vero di dieci giocatori: posizioni e percentuali sono quelle di
    EventLink. Col minimo a un terzo C era quinto, alla pari di OMW con D ed E."""
    players = [Player(i, n) for i, n in enumerate("ABCDEFGHIJ", start=1)]
    ids = {p.name: p.id for p in players}
    games = [
        "CF 2-1", "IE 0-2", "HG 1-2", "BD 2-1", "JA 0-2",   # turno 1
        "GE 0-2", "CD 0-2", "BA 0-2", "IF 0-2", "JH 1-2",   # turno 2
        "AE 2-0", "FG 2-1", "CH 2-1", "BJ 2-1", "DI 2-0",   # turno 3
    ]
    matches = [Match(ids[g[0]], ids[g[1]], "A" if g[3] > g[5] else "B", int(g[3]), int(g[5])) for g in games]
    rows = compute_standings(players, matches, system="mtr")
    assert _order(rows)[:5] == ["A", "B", "C", "D", "E"]
    shown = [(r["points"], r["opponent_match_win_percentage"], r["game_win_percentage"],
              r["opponent_game_win_percentage"]) for r in rows[:5]]
    assert shown == [(9, 55.4, 100.0, 49.9), (6, 66.6, 50.0, 68.1), (6, 55.6, 50.0, 59.5),
                     (6, 55.4, 71.4, 44.3), (6, 55.4, 66.7, 56.8)]


def test_mtr_a_bye_is_a_win_but_not_an_opponent():
    players = [Player(1, "A"), Player(2, "B"), Player(3, "C")]
    matches = [Match(1, None, None), Match(2, 3, "A", 2, 0)]
    r = _by_name(compute_standings(players, matches, system="mtr"))
    assert (r["A"]["points"], r["A"]["record"]) == (3, "1/0/0")
    # Senza avversari veri l'OMW di A è 0, e il bye non entra nell'OMW di nessuno.
    assert r["A"]["opponent_match_win_percentage"] == 0.0
    assert r["B"]["opponent_match_win_percentage"] == 33.0


# ── One Piece ──


def test_onepiece_excludes_byes_from_the_win_rate():
    players = [Player(1, "A"), Player(2, "B"), Player(3, "C")]
    matches = [
        Match(1, 2, "A", 1, 0), Match(3, None, None),   # turno 1: bye a C
        Match(3, 1, "A", 1, 0), Match(2, None, None),   # turno 2: bye a B
    ]
    rows = compute_standings(players, matches, system="onepiece")
    # A e B a 3 punti: A ha vinto la sua partita vera, B ha solo il bye.
    assert _order(rows) == ["C", "A", "B"]
    r = _by_name(rows)
    assert r["C"]["match_win_percentage"] == 100.0   # 1 su 1, il bye non conta
    assert r["B"]["match_win_percentage"] == 33.0    # 0 su 1, portato al minimo 0,33
    assert r["A"]["opponent_match_win_percentage"] == 66.5   # media di B 0,33 e C 1,0


# ── Pokémon ──


def test_pokemon_bye_is_not_a_win_for_win_percentage():
    players = [Player(1, "A"), Player(2, "B"), Player(3, "C"), Player(4, "D", dropped=True)]
    matches = [
        Match(1, 2, "A", 2, 0), Match(3, 4, "A", 2, 0),   # turno 1, poi D lascia
        Match(1, 3, "A", 2, 1), Match(2, None, None),     # turno 2: bye a B
    ]
    rows = compute_standings(players, matches, system="pokemon", total_rounds=2)
    r = _by_name(rows)
    # B ha 3 punti ma solo dal bye: la sua win % resta al minimo del 25%.
    assert r["B"]["match_win_percentage"] == 25.0
    # A 6 punti, poi B e C a 3: passa B per Op Win % (A 100% contro la media di C, 62,5%).
    assert _order(rows) == ["A", "B", "C", "D"]
    assert r["C"]["opponent_match_win_percentage"] == 62.5


def test_pokemon_caps_players_who_dropped_at_75_percent():
    players = [Player(1, "X", dropped=True), Player(2, "Y")]
    matches = [Match(1, 2, "A", 2, 0)]
    r = _by_name(compute_standings(players, matches, system="pokemon", total_rounds=3))
    assert r["X"]["match_win_percentage"] == 75.0   # 1 su 1, ma ha lasciato
    assert r["Y"]["opponent_match_win_percentage"] == 75.0


def test_pokemon_head_to_head_settles_a_full_tie():
    # Quattro giocatori, tutti 1-1 con gli stessi spareggi; A ha battuto B.
    players = [Player(2, "B"), Player(1, "A"), Player(3, "C"), Player(4, "D")]
    matches = [
        Match(1, 2, "A", 2, 0), Match(3, 4, "A", 2, 0),
        Match(2, 3, "A", 2, 0), Match(4, 1, "A", 2, 0),
    ]
    rows = compute_standings(players, matches, system="pokemon", total_rounds=2)
    names = _order(rows)
    assert names.index("A") < names.index("B")


# ── Il piazzamento con un tabellone ──


def _rows(*names):
    return [{"registration_id": i, "name": n, "position": i} for i, n in enumerate(names, start=1)]


def test_the_winner_of_the_final_is_first():
    # Svizzera: A, B, C, D, E. Semifinali A-D e B-C, finale A-B vinta da B.
    rounds = [[(1, 4, "A"), (2, 3, "A")], [(1, 2, "B")]]
    rows = rank_by_bracket(_rows("A", "B", "C", "D", "E"), rounds)
    # Chi perde in semifinale resta nell'ordine della svizzera; chi non è entrato, dietro.
    assert _order(rows) == ["B", "A", "C", "D", "E"]
    assert [r["position"] for r in rows] == [1, 2, 3, 4, 5]


def test_the_cut_is_above_everybody_else_even_if_it_has_fewer_points():
    # Il terzo si è ritirato prima della Top 2: al suo posto è entrato il quarto.
    rows = rank_by_bracket(_rows("A", "B", "Ritirato", "D"), [[(1, 4, "B")]])
    assert _order(rows) == ["D", "A", "B", "Ritirato"]


def test_while_the_cut_is_being_played():
    # Prima semifinale finita (vince D), seconda ancora in gioco.
    rows = rank_by_bracket(_rows("A", "B", "C", "D", "E"), [[(1, 4, "B"), (2, 3, "")]])
    assert _order(rows) == ["D", "B", "C", "A", "E"]


def test_a_bye_in_the_bracket_is_a_step_forward():
    rows = rank_by_bracket(_rows("A", "B", "C"), [[(1, None, "A"), (2, 3, "B")], [(1, 3, "B")]])
    assert _order(rows) == ["C", "A", "B"]


def test_without_a_bracket_nothing_moves():
    rows = _rows("A", "B")
    assert rank_by_bracket(rows, []) == rows
