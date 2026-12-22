"""
Router giochi — l'elenco dei giochi supportati, per il frontend.

Formati, formato dei match e sistema di spareggi vivono in backend/app/games.py:
il frontend li legge da qui invece di tenerne una copia.
"""
from fastapi import APIRouter, Response

from backend.app.games import games_catalog

router = APIRouter(prefix="/games", tags=["games"])


@router.get("")
def list_games(response: Response) -> list[dict]:
    # Cambiano solo con una pubblicazione: ogni pagina li vuole, il browser li tiene un'ora.
    response.headers["Cache-Control"] = "public, max-age=3600"
    return games_catalog()
