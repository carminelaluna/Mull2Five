"""
store_discord.py — Il titolare collega il canale Discord del negozio, e lo scollega.
"""
import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.models import Organization, User
from backend.app.routers.store_calendar import open_store_by_slug
from backend.app.schemas import StoreDiscordIn
from backend.app.security import require_organizer
from backend.app.services import discord
from backend.app.services.stores import is_store_owner

router = APIRouter(prefix="/organizations", tags=["organizations"])


def _owned(
    store: Organization = Depends(open_store_by_slug),
    user: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> Organization:
    if not is_store_owner(user, store.id, db):
        raise HTTPException(status_code=403, detail="Il canale Discord lo collega il titolare del negozio")
    return store


@router.put("/{slug}/discord", status_code=204)
def connect_discord(payload: StoreDiscordIn, store: Organization = Depends(_owned), db: Session = Depends(get_db)) -> Response:
    """Si salva solo un canale che ha ricevuto il messaggio di prova."""
    path = discord.webhook_path(payload.webhook_url)
    if not path:
        raise HTTPException(status_code=422, detail="Non è l'indirizzo di un webhook di Discord: copialo dalle impostazioni del canale")
    text = discord.welcome_text(store, db)
    db.commit()   # Discord può metterci secondi: nel frattempo la connessione al database serve ad altri
    try:
        answer = discord.post(path, text)
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Discord non risponde: riprova fra poco") from None
    if answer.status_code in (401, 404):
        raise HTTPException(status_code=422, detail="Discord non conosce questo indirizzo: copialo di nuovo dal canale")
    if answer.status_code == 400:
        raise HTTPException(status_code=422, detail="Discord ha rifiutato il messaggio: scegli un canale di testo, non un forum")
    if not answer.is_success:
        raise HTTPException(status_code=502, detail="Discord non risponde: riprova fra poco")
    store.discord_webhook = path
    db.commit()
    return Response(status_code=204)


@router.delete("/{slug}/discord", status_code=204)
def disconnect_discord(store: Organization = Depends(_owned), db: Session = Depends(get_db)) -> Response:
    store.discord_webhook = ""
    db.commit()
    return Response(status_code=204)
