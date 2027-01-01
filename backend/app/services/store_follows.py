"""
store_follows.py — Chi segue un negozio, e l'avviso quando esce un torneo nuovo.

L'avviso è solo nella campanella (con le notifiche del telefono e del browser di chi le
ha accese): un'email aspetta la risposta del legale, può valere come promozione.
"""
from datetime import UTC, datetime, timedelta
from itertools import groupby

from sqlalchemy import func, select
from sqlalchemy.orm import Session, contains_eager

from backend.app.core.clock import local_today
from backend.app.models import Organization, StoreFollow, Tournament, TournamentStatus, User
from backend.app.services import discord
from backend.app.services.inbox import event_url, notify
from backend.app.services.notifications import when_and_where
from backend.app.services.stores import suspended_among

# Il negozio deve aver finito: chi pubblica cinque tornei di fila, o ne annulla subito uno
# sbagliato, manda un avviso solo, e giusto.
QUIET = timedelta(minutes=20)


def followers_count(organization_id: int, db: Session) -> int:
    return db.scalar(select(func.count(StoreFollow.id)).where(StoreFollow.organization_id == organization_id)) or 0


def tell_followers(db: Session, now: datetime | None = None) -> int:
    """Dice a chi segue un negozio, e al suo canale Discord, che ci sono tornei nuovi: un avviso per negozio.
    Ritorna per quanti tornei. Gira ogni dieci minuti."""
    now = now or datetime.now(UTC)
    new = db.scalars(
        select(Tournament).join(Tournament.store).options(contains_eager(Tournament.store)).where(
            Tournament.followers_told_at.is_(None),
            Tournament.status == TournamentStatus.PUBLISHED,
            Tournament.starts_on >= local_today(),
            Tournament.source == "",   # quelli importati non li ha pubblicati il negozio
            Organization.closed_at.is_(None),
        ).order_by(Tournament.organization_id, Tournament.starts_on, Tournament.id)
        # Durante un deploy girano due server: lo stesso avviso non parte da tutti e due.
        .with_for_update(of=Tournament, skip_locked=True)
    ).all()
    ready = [(store, tournaments) for store, tournaments in
             ((store, list(group)) for store, group in groupby(new, key=lambda t: t.store))
             if max(t.created_at for t in tournaments) <= now - QUIET]
    for _, tournaments in ready:
        for tournament in tournaments:
            tournament.followers_told_at = now
    # Prima si segna, poi si avvisa: meglio un avviso perso che uno ripetuto ogni dieci minuti.
    db.commit()
    for store, tournaments in ready:
        _ring(store, tournaments, db)
        discord.announce_tournaments(store, tournaments, db)
    return sum(len(tournaments) for _, tournaments in ready)


def _ring(store: Organization, tournaments: list[Tournament], db: Session) -> None:
    followers = db.scalars(
        select(StoreFollow.user_id).join(User, User.id == StoreFollow.user_id)
        .where(StoreFollow.organization_id == store.id, User.is_active.is_(True))
    ).all()
    # A chi il negozio tiene fuori non si propone un torneo a cui non può iscriversi.
    welcome = set(followers) - suspended_among(list(followers), store.id, db)
    first = tournaments[0]
    if len(tournaments) == 1:
        notify(db, welcome, "store_tournament", context=store.name, title=first.name,
               body=when_and_where(first), url=event_url(first.id))
    else:
        notify(db, welcome, "store_tournament", context=store.name, detail=str(len(tournaments)),
               url=f"/store.html?s={store.slug}")
