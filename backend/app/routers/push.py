"""
push.py — Le notifiche del browser: la chiave pubblica, accendere e spegnere.

Cosa si manda e quando sta in services/browser_push.py.
"""
from fastapi import APIRouter, Depends, Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.app.core.webpush import public_key, push_enabled
from backend.app.db import get_db
from backend.app.models import PushSubscription, User
from backend.app.routers.notifications import MAX_DEVICES, _account
from backend.app.schemas import PushSubscriptionIn, PushUnsubscribeIn, VapidKeyOut
from backend.app.security import get_current_user

router = APIRouter(prefix="/push", tags=["push"])


@router.get("/vapid-key", response_model=VapidKeyOut)
def get_vapid_key() -> VapidKeyOut:
    return VapidKeyOut(public_key=public_key(), enabled=push_enabled())


@router.post("/subscribe", status_code=201)
def subscribe(
    payload: PushSubscriptionIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Accende le notifiche su questo browser, o ne aggiorna lingua e sessione. Se
    prima c'era dentro un altro account, da adesso è di chi c'è ora."""
    account = _account(user, request, db)
    browser = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == payload.endpoint))
    if browser is None:
        browser = PushSubscription(endpoint=payload.endpoint)
        db.add(browser)
    browser.user_id = account.id
    browser.p256dh = payload.keys.p256dh
    browser.auth = payload.keys.auth
    browser.lang = payload.lang
    browser.token_version = account.token_version or 0
    db.flush()
    extra = db.scalars(
        select(PushSubscription.id).where(PushSubscription.user_id == account.id)
        .order_by(PushSubscription.id.desc()).offset(MAX_DEVICES)
    ).all()
    if extra:
        db.execute(delete(PushSubscription).where(PushSubscription.id.in_(extra)))
    db.commit()
    return {"status": "subscribed"}


@router.post("/unsubscribe", status_code=200)
def unsubscribe(
    payload: PushUnsubscribeIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    account = _account(user, request, db)
    db.execute(delete(PushSubscription).where(
        PushSubscription.endpoint == payload.endpoint, PushSubscription.user_id == account.id))
    db.commit()
    return {"status": "unsubscribed"}
