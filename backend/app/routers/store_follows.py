"""
store_follows.py — Seguire un negozio, smettere, e l'elenco di quelli che si seguono.
"""
from fastapi import APIRouter, Depends, Response
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.models import Organization, StoreFollow, User
from backend.app.routers.store_calendar import open_store_by_slug
from backend.app.schemas import FollowedStoreOut
from backend.app.security import get_current_user

router = APIRouter(prefix="/organizations", tags=["organizations"])


@router.get("/following", response_model=list[FollowedStoreOut])
def followed_stores(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[Organization]:
    return list(db.scalars(
        select(Organization).join(StoreFollow, StoreFollow.organization_id == Organization.id)
        .where(StoreFollow.user_id == user.id).order_by(Organization.name)
    ))


@router.put("/{slug}/follow", status_code=204)
def follow_store(
    store: Organization = Depends(open_store_by_slug),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    db.add(StoreFollow(user_id=user.id, organization_id=store.id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()   # lo seguiva già
    return Response(status_code=204)


@router.delete("/{slug}/follow", status_code=204)
def unfollow_store(
    store: Organization = Depends(open_store_by_slug),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    db.execute(delete(StoreFollow).where(
        StoreFollow.user_id == user.id, StoreFollow.organization_id == store.id))
    db.commit()
    return Response(status_code=204)
