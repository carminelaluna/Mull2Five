"""
round_robin.py — Il girone all'italiana: tutti contro tutti, e ognuno una volta sola.

Il calendario dipende solo da chi c'era al primo turno, non dai risultati. Chi doveva ancora
incontrare un ritirato ha il turno libero, che vale una vittoria; le partite già giocate restano.
"""
MIN_PLAYERS, MAX_PLAYERS = 3, 8


def rounds_needed(players: int) -> int:
    """In dispari uno riposa a ogni turno, quindi serve un turno in più."""
    return players - 1 if players % 2 == 0 else players


def pairs_of_round(players: list[int], number: int) -> list[list[int]]:
    """Gli incontri del turno `number` (da 1). Da solo è chi riposa.

    Il primo resta fermo e gli altri girano di un posto a ogni turno: così si incontrano tutti."""
    still, *others = players + [None] * (len(players) % 2)
    turn = (number - 1) % len(others)
    ring = [still, *others[turn:], *others[:turn]]
    half = len(ring) // 2
    return [[p for p in pair if p is not None] for pair in zip(ring[:half], reversed(ring[half:]), strict=True)]


def settings_problem(structure: str, capacity: int, team_size: int) -> str | None:
    """Perché un girone non si può fare con queste impostazioni."""
    if structure != "round_robin":
        return None
    if team_size > 1:
        return "I tornei a squadre si giocano in svizzera"
    if not MIN_PLAYERS <= capacity <= MAX_PLAYERS:
        return "Un girone è da 3 a 8 giocatori: cambia i posti"
    return None
