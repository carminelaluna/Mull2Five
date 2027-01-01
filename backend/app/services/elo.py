"""
elo.py — L'Elo personale: un numero che ognuno vede solo per sé.

Non si salva: si rifà da capo rileggendo in ordine le partite dei tornei chiusi, così un
risultato corretto o un torneo riaperto si sistemano da soli. Resta in memoria qualche minuto.

scorciatoia: rilegge tutte le partite, va bene fino a circa 50.000; oltre, o se la risposta
supera il secondo, il punteggio va in una tabella.
"""
from collections.abc import Iterable

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from backend.app.core.cache import cache_get, cache_set
from backend.app.models import (
    Pairing,
    Penalty,
    Registration,
    Round,
    Tournament,
    TournamentStatus,
    User,
)
from backend.app.schemas import EloOut

START = 1500
K = 32             # quanto sposta al massimo una partita
SHOW_FROM = 10     # sotto, il numero non vuol dire niente
STEADY_FROM = 30   # da qui non è più «provvisorio»

SCORE = {"A": 1.0, "B": 0.0, "D": 0.5}


def rate(matches: Iterable[tuple[int, int, float]]) -> dict[int, list]:
    """Da (giocatore, avversario, punti del primo) in ordine di gioco a {giocatore: [Elo, partite]}."""
    ratings: dict[int, list] = {}
    for a, b, score in matches:
        mine, other = ratings.setdefault(a, [START, 0]), ratings.setdefault(b, [START, 0])
        change = K * (score - 1 / (1 + 10 ** ((other[0] - mine[0]) / 400)))
        mine[0] += change
        other[0] -= change
        mine[1] += 1
        other[1] += 1
    return ratings


def played_matches(db: Session) -> list[tuple[int, int, float]]:
    """Le partite a due davvero giocate, di Magic, nei tornei chiusi. Fuori i turni liberi, i
    tavoli da tre e quattro, lo 0-0 (è una patta concordata) e chi ha perso a tavolino."""
    reg_a, reg_b = aliased(Registration), aliased(Registration)
    by_penalty = set(map(tuple, db.execute(
        select(Penalty.round_id, Penalty.registration_id).where(Penalty.kind.in_(("match_loss", "disqualification")))
    )))
    rows = db.execute(
        select(Pairing.round_id, reg_a.id, reg_b.id, reg_a.player_id, reg_b.player_id,
               Pairing.result, Pairing.match_wins_a, Pairing.match_wins_b)
        .join(Round, Round.id == Pairing.round_id)
        .join(Tournament, Tournament.id == Round.tournament_id)
        .join(reg_a, reg_a.id == Pairing.player_a_registration_id)
        .join(reg_b, reg_b.id == Pairing.player_b_registration_id)
        .where(Tournament.status == TournamentStatus.COMPLETED, Tournament.game == "mtg",
               Pairing.player_c_registration_id.is_(None), Pairing.result.in_(SCORE))
        .order_by(Tournament.starts_on, Tournament.start_time, Tournament.id, Round.number, Pairing.id)
    )
    return [
        (a, b, SCORE[result])
        for round_id, id_a, id_b, a, b, result, wins_a, wins_b in rows
        if not (result == "D" and wins_a == wins_b == 0)
        and (round_id, id_a) not in by_penalty and (round_id, id_b) not in by_penalty
    ]


def all_ratings(db: Session) -> dict[str, list]:
    """Il conto di tutti, con gli id come testo perché passa dal JSON della cache."""
    ratings = cache_get("elo", in_process=True)
    if ratings is None:
        ratings = {str(player): row for player, row in rate(played_matches(db)).items()}
        cache_set("elo", ratings, ttl=300, in_process=True)
    return ratings


def my_elo(user: User, db: Session) -> EloOut:
    # Per i minori si aspetta il legale (docs/legale.md): non lo vede nemmeno il genitore.
    if user.guardian_id:
        raise HTTPException(status_code=404, detail="Questo profilo non ha un Elo")
    rating, games = all_ratings(db).get(str(user.id), (None, 0))
    return EloOut(rating=round(rating) if games >= SHOW_FROM else None, games=games,
                  games_to_go=max(0, SHOW_FROM - games), provisional=games < STEADY_FROM)
