"""
store_channels.py — Quante visite e quante iscrizioni arrivano da ogni canale del negozio.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.models import Organization, User
from backend.app.routers.store_calendar import open_store_by_slug
from backend.app.schemas import StoreChannelOut
from backend.app.security import require_organizer
from backend.app.services.store_channels import last_days
from backend.app.services.stores import can_manage_store

router = APIRouter(prefix="/organizations", tags=["organizations"])


@router.get("/{slug}/channels", response_model=list[StoreChannelOut])
def store_channels(
    store: Organization = Depends(open_store_by_slug),
    user: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> list[dict]:
    """Gli ultimi trenta giorni, dal canale che porta più gente."""
    if not can_manage_store(user, store.id, db):
        raise HTTPException(status_code=403, detail="Puoi vedere solo il tuo negozio")
    return last_days(store.id, db)
