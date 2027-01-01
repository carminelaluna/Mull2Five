"""
browser_push.py — Le notifiche del browser: computer, e iPhone col sito in Home.

Tutto quello che finisce nella campanella (services/inbox.py) arriva anche ai
browser in cui la persona ha premuto "Attiva le notifiche". Il messaggio è
cifrato per quel browser, quindi il testo ci va dentro già pronto: chi lo
consegna (Apple, Google, Mozilla) non lo legge.

La frase la scrive il server, nella lingua che la pagina aveva quando il browser
si è iscritto: il service worker gira a pagina chiusa e non ha i dizionari. Le
traduzioni sono quelle del sito (frontend/locales); le frasi italiane di
`headline` sono le stesse di phrase() in js/inbox.js, e un test lo controlla.

Come per i telefoni (fcm.py), l'invio sta in un thread a parte: chi chiama sta
servendo una richiesta.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from backend.app.core.webpush import push_enabled, send_push
from backend.app.models import PushSubscription, User

logger = logging.getLogger(__name__)

LOCALES = Path(__file__).resolve().parents[3] / "frontend" / "locales"
LANGUAGES = ("it", "en", "es", "fr", "de")
# Un messaggio cifrato sta in 4 KB: il testo di un annuncio si taglia, sulla
# pagina c'è tutto.
BODY_CHARS = 300
PARALLEL = 8


@dataclass(frozen=True)
class Note:
    """Una notifica della campanella, coi pezzi con cui è stata salvata."""
    kind: str
    context: str = ""
    title: str = ""
    body: str = ""
    detail: str = ""
    url: str = ""


_FIXED = {
    "registered": "Iscrizione confermata",
    "waitlisted": "Sei in lista d'attesa",
    "started": "Il torneo è iniziato",
    "announcement": "Nuovo annuncio",
    "changed": "Sono cambiati data, ora o luogo",
    "removed": "Non sei più iscritto: ti ha tolto chi organizza",
    "payment_failed": "Pagamento non riuscito: non sei più iscritto",
    "withdrawn": "Chi organizza ti ha ritirato dal torneo",
    "ticket_new": "Nuova segnalazione",
    "ticket_reply": "Nuova risposta a una segnalazione",
    "confirm_email": "Conferma la tua email: apri il link che ti abbiamo mandato",
}
_CANCELLED = {
    "refunded": "Torneo annullato: il rimborso è partito",
    "requested": "Torneo annullato: il rimborso lo fa il negozio",
}


_NOT_STARTED = {"closed": "Mai avviato: ora è fra i conclusi"}


def headline(kind: str, detail: str = "") -> tuple[str, dict[str, str]]:
    """La frase italiana di una notifica e i suoi segnaposto."""
    if kind == "waitlist_in":
        if detail:
            return "Si è liberato un posto: paga entro {ore} ore", {"ore": detail}
        return "Si è liberato un posto: sei iscritto", {}
    if kind == "paid":
        return "Pagamento ricevuto: {importo}", {"importo": detail}
    if kind == "reminder":
        return ("Si gioca domani alle {ora}", {"ora": detail}) if detail else ("Si gioca domani", {})
    if kind == "pairings":
        return "Turno {turno}: abbinamenti pronti", {"turno": detail}
    if kind == "result_to_confirm":
        return "Turno {turno}: c'è un risultato da confermare", {"turno": detail}
    if kind == "judge_call":
        return "Tavolo {tavolo}: serve un judge", {"tavolo": detail}
    if kind == "store_tournament":
        if detail:
            return "{n} tornei nuovi in un negozio che segui", {"n": detail}
        return "Torneo nuovo in un negozio che segui", {}
    if kind == "cancelled":
        return _CANCELLED.get(detail, "Torneo annullato"), {}
    if kind == "not_started":
        return _NOT_STARTED.get(detail, "Mai avviato: domani il sito lo cancella"), {}
    return _FIXED.get(kind, "Notifica"), {}


@lru_cache(maxsize=len(LANGUAGES))
def _dictionary(lang: str) -> dict[str, str]:
    if lang == "it":
        return {}
    try:
        return json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8"))
    except OSError:
        logger.error("Traduzioni %s non trovate: le notifiche del browser restano in italiano", lang)
        return {}


def _say(lang: str, text: str, params: dict[str, str]) -> str:
    said = _dictionary(lang).get(text, text)
    for name, value in params.items():
        said = said.replace(f"{{{name}}}", value)
    return said


def message(note: Note, lang: str, for_name: str = "") -> dict[str, str]:
    """Quello che il service worker mostra: titolo, testo e pagina da aprire."""
    body = note.body if len(note.body) <= BODY_CHARS else note.body[:BODY_CHARS].rstrip() + "…"
    lines = [
        " · ".join(part for part in (note.context, note.title) if part),
        body,
        _say(lang, "Per {nome}", {"nome": for_name}) if for_name else "",
    ]
    return {
        "title": _say(lang, *headline(note.kind, note.detail)),
        "body": "\n".join(line for line in lines if line),
        "url": note.url or "/",
    }


def deliver(db: Session, user_ids: Iterable[int], note: Note) -> int:
    """Manda `note` ai browser di `user_ids` e dei genitori che ne gestiscono il
    profilo. Toglie i browser che non ci sono più e quelli di sessioni chiuse.
    Ritorna quante ne ha mandate."""
    # A quale account va, e per chi: il proprio nome no, quello del figlio sì.
    targets: list[tuple[int, str]] = []
    people = select(User.id, User.display_name, User.guardian_id).where(User.id.in_(set(user_ids)))
    for person_id, name, guardian_id in db.execute(people):
        targets.append((guardian_id, name) if guardian_id else (person_id, ""))
    current = PushSubscription.token_version == func.coalesce(User.token_version, 0)
    browsers: dict[int, list] = {}
    stale: set[int] = set()
    rows = db.execute(
        select(PushSubscription.id, PushSubscription.user_id, PushSubscription.endpoint,
               PushSubscription.p256dh, PushSubscription.auth, PushSubscription.lang, current.label("current"))
        .join(User, User.id == PushSubscription.user_id)
        .where(PushSubscription.user_id.in_({account for account, _ in targets}), User.is_active.is_(True))
    ).all()
    for row in rows:
        if row.current:
            browsers.setdefault(row.user_id, []).append(row)
        else:
            stale.add(row.id)

    jobs = [(row, message(note, row.lang, name)) for account, name in targets for row in browsers.get(account, ())]
    db.rollback()   # niente connessione tenuta aperta mentre si aspettano i servizi di notifica

    def send(job) -> str:
        row, payload = job
        return send_push({"endpoint": row.endpoint, "keys": {"p256dh": row.p256dh, "auth": row.auth}}, payload)

    sent = 0
    if jobs:
        with ThreadPoolExecutor(max_workers=min(PARALLEL, len(jobs)), thread_name_prefix="push") as pool:
            for (row, _), result in zip(jobs, pool.map(send, jobs), strict=True):
                sent += result == "sent"
                if result == "gone":
                    stale.add(row.id)
    if stale:
        db.execute(delete(PushSubscription).where(PushSubscription.id.in_(stale)))
        db.commit()
    return sent


_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="browser-push")


def _deliver_now(user_ids: list[int], note: Note) -> None:
    from backend.app.db import SessionLocal

    try:
        with SessionLocal() as db:
            deliver(db, user_ids, note)
    except Exception:  # noqa: BLE001 — nella campanella la notifica c'è già
        logger.exception("Notifiche del browser non inviate a %d persone", len(user_ids))


def announce(user_ids: Iterable[int], note: Note) -> None:
    """Una notifica nuova: la manda ai browser iscritti, senza aspettare."""
    ids = sorted(set(user_ids))
    if ids and push_enabled():
        _executor.submit(_deliver_now, ids, note)
