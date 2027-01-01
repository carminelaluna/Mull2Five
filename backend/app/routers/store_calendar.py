"""
store_calendar.py — I tornei di un negozio fuori dal nostro sito: il calendario da
collegare al proprio e il riquadro da incollare nel sito del negozio. Pubblici.
"""
from datetime import timedelta
from html import escape

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from backend.app.core.clock import local_today
from backend.app.db import get_db
from backend.app.models import Organization, Tournament, TournamentStatus
from backend.app.routers.organizations import in_calendar
from backend.app.routers.site import site_url
from backend.app.routers.tournament_exports import ical, tournament_to_vevent
from backend.app.schemas import TournamentOut
from backend.app.services.browser_push import LANGUAGES
from backend.app.services.email_texts import Say, speak
from backend.app.services.page_head import money
from backend.app.services.tournament_views import tournament_with_counts

router = APIRouter(prefix="/organizations/{slug}", tags=["organizations"])

# Chi si collega tiene nel suo calendario anche i tornei appena giocati.
CALENDAR_PAST_DAYS = 90
WIDGET_ROWS = 10
# Il sito di un negozio può avere molte visite: il browser non richiede a ogni pagina.
CACHE = {"Cache-Control": "public, max-age=300"}
# L'unica pagina nostra che un altro sito può incorniciare. Per questo non ha script né
# moduli, e non può caricare niente: dentro il sito di un altro non legge e non salva nulla.
WIDGET_CSP = ("default-src 'none'; style-src 'unsafe-inline'; font-src 'self'; "
              "base-uri 'none'; form-action 'none'; frame-ancestors *")


def open_store_by_slug(slug: str, db: Session = Depends(get_db)) -> Organization:
    store = db.scalar(select(Organization).where(Organization.slug == slug, Organization.closed_at.is_(None)))
    if not store or store.is_default:   # quello di default è un deposito, non un negozio
        raise HTTPException(status_code=404, detail="Negozio non trovato")
    return store


@router.get("/calendar.ics")
def store_calendar(
    request: Request, store: Organization = Depends(open_store_by_slug), db: Session = Depends(get_db),
) -> Response:
    """I tornei del negozio come calendario da collegare: i nuovi compaiono da soli."""
    base = site_url(request)
    tournaments = db.scalars(
        select(Tournament).options(selectinload(Tournament.location)).where(
            Tournament.organization_id == store.id,
            Tournament.status.in_([TournamentStatus.PUBLISHED, TournamentStatus.RUNNING, TournamentStatus.COMPLETED]),
            Tournament.starts_on >= local_today() - timedelta(days=CALENDAR_PAST_DAYS),
        ).order_by(Tournament.starts_on, Tournament.id)
    )
    events = [tournament_to_vevent(t, f"{base}/event.html?id={t.ref}") for t in tournaments]
    return Response(ical(events, name=store.name), media_type="text/calendar", headers=CACHE)


@router.get("/widget.html")
def store_widget(
    request: Request, store: Organization = Depends(open_store_by_slug), db: Session = Depends(get_db),
) -> HTMLResponse:
    """I prossimi tornei in una pagina piccola, da incollare nel sito del negozio."""
    upcoming = tournament_with_counts(
        select(Tournament).where(Tournament.organization_id == store.id, in_calendar(local_today()))
        .order_by(Tournament.starts_on, Tournament.start_time, Tournament.id).limit(WIDGET_ROWS), db,
    )
    wanted = request.headers.get("accept-language", "")[:2].lower()
    language = wanted if wanted in LANGUAGES else "it"
    return HTMLResponse(_page(store, upcoming, site_url(request), language), headers={
        **CACHE, "Vary": "Accept-Language", "Content-Security-Policy": WIDGET_CSP})


def _page(store: Organization, tournaments: list[TournamentOut], base: str, language: str) -> str:
    say = speak(language)
    rows = "".join(_row(t, base, say) for t in tournaments)
    content = f"<ul>{rows}</ul>" if rows else f"<p>{escape(say('Nessun torneo in programma.'))}</p>"
    return f"""<!doctype html>
<html lang="{language}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>{escape(store.name)} — Mull2Five</title>
<style>{STYLE}</style>
</head>
<body>
<h1>{escape(say("Prossimi tornei"))}</h1>
{content}
<a class="all" href="{base}/store.html?s={escape(store.slug)}" target="_blank" rel="noopener">{escape(say("Tutti i tornei su Mull2Five"))}</a>
</body>
</html>"""


def _row(t: TournamentOut, base: str, say: Say) -> str:
    weekday = (say("lun"), say("mar"), say("mer"), say("gio"), say("ven"), say("sab"), say("dom"))[t.starts_on.weekday()]
    fee = money(t.entry_fee_now_cents, t.currency) if t.entry_fee_now_cents else say("Gratis")
    details = " · ".join(part for part in (t.start_time, t.format, fee) if part)
    return (f'<li><a href="{base}/event.html?id={escape(str(t.public_id or t.id))}" target="_blank" rel="noopener">'
            f'<time datetime="{t.starts_on}">{escape(weekday)}<b>{t.starts_on:%d/%m}</b></time>'
            f"<span><strong>{escape(t.name)}</strong>{escape(details)}</span></a></li>")


# Gli stessi colori di styles.css, che da qui non si carica: il riquadro vive nella pagina di un altro.
STYLE = """
@font-face { font-family: Archivo; src: url("/fonts/archivo-latin-wght-normal.woff2") format("woff2"); font-weight: 100 900; }
* { box-sizing: border-box; }
body { margin: 0; padding: 16px; background: #0d0d0f; color: #fff; font: 400 15px/1.4 Archivo, Arial, sans-serif; }
h1 { margin: 0 0 12px; font-size: 20px; font-weight: 800; }
ul { margin: 0; padding: 0; list-style: none; display: grid; gap: 8px; }
li a { display: flex; gap: 14px; align-items: center; padding: 12px; border-radius: 12px; background: #1b1b21; color: #c9c9d1; text-decoration: none; }
li a:hover { background: #24242b; }
a:focus-visible { outline: 3px solid #c6ff3d; outline-offset: 2px; }
time { flex: none; width: 58px; padding: 6px 0; border-radius: 8px; background: #c6ff3d; color: #0d0d0f; text-align: center; font-size: 13px; }
time b { display: block; font-size: 16px; }
li span { min-width: 0; overflow-wrap: anywhere; }
strong { display: block; color: #fff; }
p { margin: 0; color: #c9c9d1; }
.all { display: inline-block; margin-top: 14px; color: #c6ff3d; font-weight: 600; }
"""
