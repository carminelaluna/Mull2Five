"""
store_channels.py — Da dove arriva la gente di un negozio: i link con `&da=instagram`.

Solo numeri per giorno e per canale, mai chi: il canale viaggia nell'indirizzo e non si salva né nel
browser né sull'iscrizione (cookie.html). I canali sono un elenco fisso: l'indirizzo lo può scrivere
chiunque, e nel back-office di un negozio non deve comparire una frase sua.
"""
import re
from datetime import timedelta

from fastapi import Request
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.clock import local_today
from backend.app.core.config import get_settings
from backend.app.models import Organization, StoreChannelDay, TournamentStatus
from backend.app.services.tournament_access import tournament_by_ref

# Gli stessi di frontend/js/store-channels.js, che ha i nomi da mostrare.
CHANNELS = {"instagram", "facebook", "whatsapp", "telegram", "discord", "tiktok", "email", "sito", "volantino"}
WINDOW_DAYS = 30
BOTS = re.compile(r"bot|crawl|spider|slurp|preview|headless|lighthouse|facebookexternalhit|curl|wget|python", re.I)


def not_counted(request: Request) -> bool:
    """Statistiche spente, un programma, o chi chiede di non essere contato."""
    agent = request.headers.get("user-agent", "")
    return (not get_settings().analytics_enabled or not agent or bool(BOTS.search(agent))
            or request.headers.get("dnt") == "1" or request.headers.get("sec-gpc") == "1")


def store_of_page(path: str, ref: str, db: Session) -> int | None:
    """Il negozio della pagina su cui si arriva: quella di un suo torneo, o la sua."""
    if path == "/event.html":
        tournament = tournament_by_ref(ref, db)
        return tournament.organization_id if tournament and tournament.status != TournamentStatus.DRAFT else None
    if path == "/store.html":
        return db.scalar(select(Organization.id).where(Organization.slug == ref))
    return None


def count(store_id: int | None, channel: str, db: Session, visits: int = 0, signups: int = 0) -> None:
    """Fa commit: si chiama quando il resto è già scritto."""
    if store_id is None or channel not in CHANNELS:
        return
    row = {"organization_id": store_id, "day": local_today(), "channel": channel}
    bump = update(StoreChannelDay).filter_by(**row).values(
        visits=StoreChannelDay.visits + visits, signups=StoreChannelDay.signups + signups)
    if db.execute(bump).rowcount == 0:
        db.add(StoreChannelDay(**row, visits=visits, signups=signups))
        try:
            db.commit()
            return
        except IntegrityError:   # un'altra richiesta ha appena creato la stessa riga
            db.rollback()
            db.execute(bump)
    db.commit()


def last_days(store_id: int, db: Session) -> list[dict]:
    visits = func.sum(StoreChannelDay.visits)
    rows = db.execute(
        select(StoreChannelDay.channel, visits.label("visits"), func.sum(StoreChannelDay.signups).label("signups"))
        .where(StoreChannelDay.organization_id == store_id,
               StoreChannelDay.day > local_today() - timedelta(days=WINDOW_DAYS))
        .group_by(StoreChannelDay.channel).order_by(visits.desc(), StoreChannelDay.channel)
    )
    return [dict(row._mapping) for row in rows]
