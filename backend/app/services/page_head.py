"""page_head.py — Titolo, descrizione e dati strutturati delle pagine pubbliche.

Le pagine del torneo, del negozio e del circuito sono una sola pagina per tutti
(`event.html?id=…`): il contenuto lo scrive il JavaScript. Chi non lo esegue —
le anteprime di WhatsApp e Telegram, e i motori di ricerca al primo passaggio —
vedeva "Torneo — Mull2Five" per ogni torneo. Qui il server riscrive la testa
della pagina con il nome vero, una descrizione, l'indirizzo canonico e, per il
torneo, i dati strutturati `Event` di schema.org che Google usa per gli eventi.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, time
from html import escape

from backend.app.core.clock import local_zone
from backend.app.models import Location, Organization, Season, TournamentStatus
from backend.app.schemas import TournamentOut

MONTHS = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio",
          "agosto", "settembre", "ottobre", "novembre", "dicembre")
# I tornei che si mostrano: una bozza resta con la testa generica.
SHOWN = (TournamentStatus.PUBLISHED, TournamentStatus.RUNNING,
         TournamentStatus.COMPLETED, TournamentStatus.CANCELLED)
DESCRIPTION_MAX = 160


@dataclass
class Head:
    title: str
    description: str
    url: str
    structured: dict | None = None


def _shorten(text: str, limit: int = DESCRIPTION_MAX) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def _day(t: TournamentOut) -> str:
    when = f"{t.starts_on.day} {MONTHS[t.starts_on.month - 1]} {t.starts_on.year}"
    return f"{when} alle {t.start_time}" if t.start_time else when


def _money(cents: int, currency: str) -> str:
    if cents <= 0:
        return "gratis"
    amount = f"{cents / 100:.2f}".replace(".", ",").removesuffix(",00")
    return f"{amount} €" if currency.upper() == "EUR" else f"{amount} {currency.upper()}"


def _start(t: TournamentOut) -> str:
    """L'inizio in ISO 8601 con il fuso del negozio; senza orario, il solo giorno."""
    if not t.start_time:
        return t.starts_on.isoformat()
    hours, _, minutes = t.start_time.partition(":")
    moment = datetime.combine(t.starts_on, time(int(hours), int(minutes or 0)), tzinfo=local_zone())
    return moment.isoformat()


def tournament_head(t: TournamentOut, location: Location | None, base: str) -> Head:
    url = f"{base}/event.html?id={t.public_id or t.id}"
    store = t.organization_name or t.organizer_name or "Mull2Five"
    place = t.location_name or (location.name if location else "") or t.venue
    where = "online" if t.is_online else ", ".join(p for p in (place, t.city) if p)
    if t.status == TournamentStatus.COMPLETED:
        description = f"Risultati e classifica di {t.name}, torneo di {t.format} del {_day(t)} da {store}."
    elif t.status == TournamentStatus.CANCELLED:
        description = f"{t.name}, torneo di {t.format} del {_day(t)} da {store}: annullato."
    else:
        seats = f"{t.registered_players}/{t.capacity} posti" if t.capacity else f"{t.registered_players} iscritti"
        description = (f"{t.name}: torneo di {t.format} il {_day(t)} da {store}"
                       f"{', ' + where if where else ''}. Quota {_money(t.entry_fee_now_cents, t.currency)}, "
                       f"{seats}. Iscriviti online.")

    organizer: dict = {"@type": "Organization", "name": store}
    if t.organization_slug:
        organizer["url"] = f"{base}/store.html?s={t.organization_slug}"
    event: dict = {
        "@context": "https://schema.org",
        "@type": "Event",
        "name": t.name,
        "url": url,
        "startDate": _start(t),
        "description": _shorten(t.description or description, 500),
        "image": [f"{base}/og-image-1200x630.png"],
        "eventStatus": "https://schema.org/EventCancelled" if t.status == TournamentStatus.CANCELLED
        else "https://schema.org/EventScheduled",
        "organizer": organizer,
    }
    if t.is_online:
        event["eventAttendanceMode"] = "https://schema.org/OnlineEventAttendanceMode"
        event["location"] = {"@type": "VirtualLocation", "url": url}
    else:
        event["eventAttendanceMode"] = "https://schema.org/OfflineEventAttendanceMode"
        address = {"@type": "PostalAddress", "addressCountry": "IT"}
        if location and location.address:
            address["streetAddress"] = location.address
        city = t.city or (location.city if location else "")
        if city:
            address["addressLocality"] = city
        venue: dict = {"@type": "Place", "name": place or store, "address": address}
        if t.latitude is not None and t.longitude is not None:
            venue["geo"] = {"@type": "GeoCoordinates", "latitude": t.latitude, "longitude": t.longitude}
        event["location"] = venue
    if t.status in (TournamentStatus.PUBLISHED, TournamentStatus.RUNNING):
        full = bool(t.capacity) and t.registered_players >= t.capacity
        event["offers"] = {
            "@type": "Offer",
            "url": url,
            "price": f"{t.entry_fee_now_cents / 100:.2f}",
            "priceCurrency": t.currency.upper(),
            "availability": "https://schema.org/SoldOut" if full else "https://schema.org/InStock",
        }
    return Head(f"{t.name} — Mull2Five", _shorten(description), url, event)


def store_head(store: Organization, base: str) -> Head:
    where = f" a {store.city}" if store.city else ""
    description = store.description or (
        f"{store.name}{where}: il calendario dei tornei, le sedi e i risultati degli eventi conclusi.")
    return Head(f"{store.name} — Mull2Five", _shorten(description), f"{base}/store.html?s={store.slug}")


def circuit_head(season: Season, base: str) -> Head:
    description = season.description or f"{season.name}: classifica del circuito, tappe e regole dei punti."
    return Head(f"{season.name} — Mull2Five", _shorten(description), f"{base}/series.html?c={season.slug}")


def _set_meta(html: str, attr: str, key: str, value: str) -> str:
    """Cambia il content di un <meta> che c'è già; se manca lo aggiunge."""
    tag = f'<meta {attr}="{key}" content="{escape(value)}" />'
    pattern = re.compile(rf'<meta {attr}="{re.escape(key)}" content="[^"]*"\s*/?>')
    if pattern.search(html):
        return pattern.sub(lambda _: tag, html, count=1)
    return html.replace("</head>", f"    {tag}\n  </head>", 1)


def apply_head(html: str, head: Head) -> str:
    html = re.sub(r"<title>.*?</title>", lambda _: f"<title>{escape(head.title)}</title>",
                  html, count=1, flags=re.S)
    html = _set_meta(html, "name", "description", head.description)
    html = _set_meta(html, "property", "og:title", head.title)
    html = _set_meta(html, "property", "og:description", head.description)
    html = _set_meta(html, "property", "og:url", head.url)
    added = [f'<link rel="canonical" href="{escape(head.url)}" />']
    if head.structured:
        # Un "</script>" nel nome di un torneo chiuderebbe lo <script>: in JSON
        # "<" è lo stesso "<", e nell'HTML non apre niente.
        data = json.dumps(head.structured, ensure_ascii=False).replace("<", "\\u003c")
        added.append(f'<script type="application/ld+json">{data}</script>')
    block = "".join(f"    {line}\n" for line in added)
    return html.replace("</head>", f"{block}  </head>", 1)
