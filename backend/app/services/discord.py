"""
discord.py — Il canale Discord del negozio: ci arrivano i tornei nuovi e i turni.

Il negozio incolla l'indirizzo webhook del suo canale: niente bot da tenere acceso né
permessi da dare. L'indirizzo è un segreto, chi ce l'ha scrive nel canale: non torna mai
al browser e non finisce nei log. Un canale lo legge chiunque: mai i nomi di chi gioca.

Si manda da un thread: se Discord è lento o spento, il turno esce lo stesso.
"""
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
from sqlalchemy import select, update
from sqlalchemy.orm import Session, object_session

from backend.app.models import Organization, StoreMember, StoreRole, Tournament, User
from backend.app.services.email_texts import Say, speak
from backend.app.services.notifications import site_page, when_and_where

logger = logging.getLogger(__name__)

API = "https://discord.com/api/webhooks/"
# Al posto dell'indirizzo, quando su Discord il canale o il webhook non c'è più. Discord
# limita chi continua a chiamarlo, e la pagina del negozio deve poterlo dire.
GONE = "gone"
MAX_CHARS = 2000
MAX_WAIT = 5.0

# scorciatoia: una coda sola per tutti i negozi, basta finché i canali sono decine.
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="discord")


def webhook_path(address: str) -> str | None:
    """"id/token" di un webhook di Discord, o None: il server non chiama altri siti."""
    found = re.fullmatch(
        r"https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks/(\d+/[\w-]+)/?(?:\?\S*)?",
        address.strip(), re.ASCII)
    return found[1] if found else None


def state(store: Organization) -> str:
    return {"": "none", GONE: "gone"}.get(store.discord_webhook, "on")


def post(path: str, text: str) -> httpx.Response:
    # `parse` vuoto: un torneo che si chiama "@everyone" non avvisa tutto il server.
    return httpx.post(API + path, json={"content": text, "allowed_mentions": {"parse": []}}, timeout=5)


def welcome_text(store: Organization, db: Session) -> str:
    say = _say(store, db)
    return say("Canale collegato a {negozio}: qui arrivano i tornei nuovi e i turni.", negozio=_plain(store.name))


def announce_tournaments(store: Organization, tournaments: list[Tournament], db: Session) -> None:
    if state(store) != "on":
        return
    say = _say(store, db)
    if len(tournaments) == 1:
        first = tournaments[0]
        _send(store, "\n".join((say("**Torneo nuovo: {torneo}**", torneo=_plain(first.name)), _plain(when_and_where(first)),
                                site_page(f"event.html?id={first.ref}"))))
        return
    text = say("**{n} tornei nuovi da {negozio}**", n=len(tournaments), negozio=_plain(store.name))
    end = "\n" + say("Tutti i tornei: {link}", link=f"<{site_page(f'store.html?s={store.slug}')}>")
    for t in tournaments:
        line = f"\n• **{_plain(t.name)}** · {_plain(when_and_where(t))} · <{site_page(f'event.html?id={t.ref}')}>"
        if len(text + line + end) > MAX_CHARS:
            break
        text += line
    _send(store, text + end)


def announce_round(tournament: Tournament, number: int) -> None:
    store, db = tournament.store, object_session(tournament)
    if store is None or db is None or state(store) != "on":
        return
    say = _say(store, db)
    _send(store, say(
        "**{torneo}**, turno {n}: gli abbinamenti sono pronti. Il tuo tavolo: {link}",
        torneo=_plain(tournament.name), n=number, link=f"<{site_page('my-registrations.html')}>"))


def _say(store: Organization, db: Session) -> Say:
    """Nella lingua di chi il negozio ce l'ha da più tempo."""
    return speak(db.scalar(
        select(User.language).join(StoreMember, StoreMember.user_id == User.id)
        .where(StoreMember.organization_id == store.id, StoreMember.role == StoreRole.OWNER)
        .order_by(StoreMember.id).limit(1)))


def _plain(text: str) -> str:
    """Un nome resta com'è scritto: per Discord *, _, # e compagni sono grafica."""
    return re.sub(r"([\\*_~`|<>\[\]#@])", r"\\\1", text)


def _send(store: Organization, text: str) -> None:
    _executor.submit(_deliver, store.discord_webhook, text)


def _deliver(path: str, text: str) -> None:
    from backend.app.db import SessionLocal

    try:
        answer = post(path, text)
        if answer.status_code == 429:
            time.sleep(min(float(answer.json()["retry_after"]), MAX_WAIT))
            answer = post(path, text)
        if answer.status_code == 404:
            with SessionLocal() as db:
                db.execute(update(Organization).where(Organization.discord_webhook == path).values(discord_webhook=GONE))
                db.commit()
        if not answer.is_success:
            logger.warning("Discord: messaggio rifiutato (%d)", answer.status_code)
    except Exception as exc:  # noqa: BLE001 — un avviso perso non ferma quelli dopo
        # Solo il tipo: il testo di un errore di httpx può contenere l'indirizzo.
        logger.warning("Discord: messaggio non partito (%s)", type(exc).__name__)
