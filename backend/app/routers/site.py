"""
site.py — Le pagine di servizio del sito: robots.txt e sitemap.xml per i motori
di ricerca, assetlinks.json per l'app Android, i dati di chi gestisce il sito
per privacy e termini, e le statistiche delle visite.

Le statistiche non usano cookie e non salvano IP, user agent né utenti: ogni
pagina vista aggiunge uno a un contatore per giorno, pagina, dominio di
provenienza e tipo di schermo (PageView). Chi ha Do Not Track o Global Privacy
Control attivi non viene contato, e nemmeno i bot. Così non serve il consenso
(vedi cookie.html).
"""
import hashlib
import re
import secrets
from collections import Counter
from collections.abc import Callable
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote, urlsplit
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.cache import cache_get, cache_set
from backend.app.core.clock import local_today
from backend.app.core.config import get_settings
from backend.app.core.limiter import limiter
from backend.app.core.visitor import visitor_ip
from backend.app.db import get_db
from backend.app.models import (
    AnalyticsDay,
    Event,
    Organization,
    PageView,
    Season,
    Tournament,
    TournamentStatus,
    User,
    VisitorDay,
)
from backend.app.schemas import (
    AnalyticsCountOut,
    AnalyticsDayOut,
    AnalyticsOut,
    LegalOut,
    PageHitIn,
)
from backend.app.security import require_admin
from backend.app.services.page_head import (
    SHOWN,
    Head,
    apply_head,
    circuit_head,
    store_head,
    tournament_head,
)
from backend.app.services.registrations import registered_count
from backend.app.services.tournament_access import tournament_by_ref
from backend.app.services.tournament_views import tournament_out

router = APIRouter(tags=["site"])
api_router = APIRouter(tags=["site"])

# Le pagine riservate: i motori di ricerca non hanno niente da trovarci.
PRIVATE_PAGES = (
    "organizer.html", "control.html", "my-registrations.html", "decks.html", "account.html", "history.html",
    "timer.html", "display.html", "sandbox-checkout.html", "forgot-password.html",
    "reset-password.html", "confirm-email.html", "grazie.html",
)
PUBLIC_PAGES = (
    "", "events.html", "stores.html", "circuits.html", "decklists.html", "leaderboard.html",
    "login.html", "privacy.html", "termini.html", "cookie.html", "elimina-account.html",
    "iphone.html", "organizers.html",
)
SITEMAP_TTL = 3600
# Solo pagine del sito, senza query: player.html?email=… non deve finire nei numeri.
PAGE = re.compile(r"^/[a-z0-9-]{1,40}\.html$")
BOTS = re.compile(r"bot|crawl|spider|slurp|preview|headless|lighthouse|facebookexternalhit|curl|wget|python", re.I)


def site_url(request: Request) -> str:
    """L'indirizzo pubblico del sito: SITE_URL, poi FRONTEND_URL, poi quello della richiesta."""
    settings = get_settings()
    if settings.site_url:
        return settings.site_url.rstrip("/")
    configured = str(settings.frontend_url).rstrip("/")
    if "127.0.0.1" not in configured and "localhost" not in configured:
        return configured
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    return f"{proto}://{request.headers.get('host', request.url.netloc)}"


@router.get("/robots.txt", include_in_schema=False)
def robots(request: Request) -> Response:
    # Un ambiente di prova non va indicizzato: gli stessi eventi su due domini
    # si fanno concorrenza da soli, e un giocatore che ci arriva da Google si
    # iscriverebbe a un torneo che non esiste. Vale per staging e per sviluppo.
    if get_settings().is_copy:
        return Response("User-agent: *\nDisallow: /\n", media_type="text/plain")
    # Le API restano aperte: le pagine pubbliche si riempiono da lì, e i motori
    # di ricerca che eseguono JavaScript devono poterle leggere.
    lines = ["User-agent: *", "Allow: /", "Disallow: /docs", "Disallow: /redoc"]
    lines += [f"Disallow: /{page}" for page in PRIVATE_PAGES]
    lines += ["", f"Sitemap: {site_url(request)}/sitemap.xml", ""]
    return Response("\n".join(lines), media_type="text/plain")


@router.get("/sitemap.xml", include_in_schema=False)
def sitemap(request: Request, db: Session = Depends(get_db)) -> Response:
    base = site_url(request)
    key = f"site:sitemap:{base}"
    body = cache_get(key)
    if body is None:
        body = _sitemap(base, db)
        cache_set(key, body, ttl=SITEMAP_TTL)
    return Response(body, media_type="application/xml")


def _sitemap(base: str, db: Session) -> str:
    """Le pagine pubbliche, i tornei dell'ultimo anno e quelli in arrivo, i
    negozi, i circuiti e le manifestazioni pubbliche."""
    since = local_today() - timedelta(days=365)
    visible = (TournamentStatus.PUBLISHED, TournamentStatus.RUNNING, TournamentStatus.COMPLETED)
    urls = [f"{base}/{page}" for page in PUBLIC_PAGES]
    urls += [f"{base}/event.html?id={code or tid}" for code, tid in db.execute(
        select(Tournament.public_id, Tournament.id)
        .where(Tournament.status.in_(visible), Tournament.starts_on >= since)
        .order_by(Tournament.starts_on.desc()).limit(40_000)
    )]
    urls += [f"{base}/store.html?s={slug}" for slug in db.scalars(
        select(Organization.slug)
        .where(Organization.is_default.is_(False), Organization.closed_at.is_(None))
        .order_by(Organization.id)
    )]
    urls += [f"{base}/series.html?c={slug}" for slug in db.scalars(
        select(Season.slug).where(Season.is_public.is_(True), Season.is_active.is_(True), Season.slug.is_not(None))
    )]
    urls += [f"{base}/event-page.html?e={slug}" for slug in db.scalars(select(Event.slug).where(Event.is_public.is_(True)))]
    items = "\n".join(f"  <url><loc>{escape(url)}</loc></url>" for url in urls)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{items}\n</urlset>\n')


@lru_cache(maxsize=8)
def _page_file(dist: str, name: str) -> str:
    """La pagina com'è uscita dalla build: cambia solo con un deploy, che riavvia."""
    return (Path(dist) / name).read_text(encoding="utf-8")


def _page(request: Request, name: str, head_for: Callable[[str], Head | None]) -> Response:
    """La pagina del frontend con la testa scritta dal server (page_head.py).

    Senza FRONTEND_DIST, in sviluppo, le pagine le serve Vite e qui non arriva
    nessuno. Senza una testa (torneo che non c'è, bozza, negozio chiuso) la
    pagina esce com'è: ci pensa il JavaScript a dire che non c'è.
    """
    dist = get_settings().frontend_dist
    if not dist:
        return Response(status_code=404)
    html = _page_file(dist, name)
    head = head_for(site_url(request))
    return HTMLResponse(apply_head(html, head) if head else html)


@router.api_route("/event.html", methods=["GET", "HEAD"], include_in_schema=False)
def event_page(request: Request, db: Session = Depends(get_db)) -> Response:
    def head(base: str) -> Head | None:
        tournament = tournament_by_ref(request.query_params.get("id", ""), db)
        if not tournament or tournament.status not in SHOWN:
            return None
        # Come GET /api/tournaments/{id}: la pagina e la sua anteprima dicono gli stessi numeri.
        return tournament_head(
            tournament_out(tournament, registered_count(tournament.id, db), db), tournament.location, base)
    page = _page(request, "event.html", head)
    # I dati del torneo si chiedono insieme agli script, non dopo: è l'indirizzo che usa
    # tournamentOfPage (js/tournament-link.js), e la risposta non dipende da chi è entrato.
    ref = quote(request.query_params.get("id", ""), safe="")
    if ref:
        page.headers["Link"] = f"</api/tournaments/by-ref/{ref}/detail>; rel=preload; as=fetch; crossorigin"
    return page


@router.api_route("/store.html", methods=["GET", "HEAD"], include_in_schema=False)
def store_page(request: Request, db: Session = Depends(get_db)) -> Response:
    def head(base: str) -> Head | None:
        store = db.scalar(select(Organization).where(
            Organization.slug == request.query_params.get("s", ""),
            Organization.is_default.is_(False), Organization.closed_at.is_(None)))
        return store_head(store, base) if store else None
    return _page(request, "store.html", head)


@router.api_route("/series.html", methods=["GET", "HEAD"], include_in_schema=False)
def circuit_page(request: Request, db: Session = Depends(get_db)) -> Response:
    def head(base: str) -> Head | None:
        season = db.scalar(select(Season).where(
            Season.slug == request.query_params.get("c", ""), Season.is_public.is_(True)))
        return circuit_head(season, base) if season else None
    return _page(request, "series.html", head)


@router.get("/.well-known/assetlinks.json", include_in_schema=False)
def asset_links() -> JSONResponse:
    """Il legame fra il sito e l'app Android (docs/android.md).

    Android apre nell'app i link a /event.html (il QR dell'iscrizione
    compreso) solo se trova qui il suo pacchetto e l'impronta del certificato
    che la firma; altrimenti li apre nel browser, come sempre. Senza impronte
    la lista è vuota: il sito non riconosce nessuna app."""
    settings = get_settings()
    fingerprints = [f.strip().upper() for f in settings.android_cert_fingerprints.split(",") if f.strip()]
    if not fingerprints:
        return JSONResponse([])
    return JSONResponse([{
        "relation": ["delegate_permission/common.handle_all_urls"],
        "target": {
            "namespace": "android_app",
            "package_name": settings.android_package,
            "sha256_cert_fingerprints": fingerprints,
        },
    }])


@api_router.get("/site/legal", response_model=LegalOut)
def legal() -> LegalOut:
    """Chi gestisce il sito, per le pagine privacy e termini (da LEGAL_* sul server)."""
    settings = get_settings()
    return LegalOut(name=settings.legal_name, email=settings.legal_email, address=settings.legal_address,
                    vat_id=settings.legal_vat_id, complete=bool(settings.legal_name and settings.legal_email))


# ── Statistiche delle visite ─────────────────────────────────────────────

def _not_counted(request: Request) -> bool:
    agent = request.headers.get("user-agent", "")
    return (not agent or bool(BOTS.search(agent))
            or request.headers.get("dnt") == "1" or request.headers.get("sec-gpc") == "1")


# In sviluppo le pagine stanno su localhost e l'API risponde su 127.0.0.1:
# sono la stessa cosa.
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "testserver"}


def _same_site(host: str, own: set[str]) -> bool:
    """Vero se il dominio è del sito, anche quando in sviluppo cambia nome."""
    if not host:
        return False
    return host in own or (host in LOCAL_HOSTS and bool(own & LOCAL_HOSTS))


def _visitor_code(request: Request, salt: str) -> str:
    """L'impronta di chi sta guardando, per contarlo una volta sola al giorno.
    L'IP e lo user agent entrano nel conto ma non vengono mai salvati, e il
    segreto del giorno si cancella il giorno dopo: il codice resta un numero."""
    ip = visitor_ip(request)
    agent = request.headers.get("user-agent", "")
    return hashlib.sha256(f"{salt}|{ip}|{agent}".encode()).hexdigest()[:32]


def _count_visitor(db: Session, day, request: Request) -> None:
    """Uno in più se è la prima pagina che questa persona apre oggi."""
    today = db.get(AnalyticsDay, day)
    if today is None:
        today = AnalyticsDay(day=day, salt=secrets.token_hex(16), visitors=0)
        db.add(today)
        db.flush()
        # Il segreto dei giorni passati non serve più: senza, i codici vecchi
        # non si possono ricollegare a nessuno.
        db.execute(update(AnalyticsDay).where(AnalyticsDay.day < day).values(salt=""))
        db.execute(delete(VisitorDay).where(VisitorDay.day < day))
    code = _visitor_code(request, today.salt)
    db.add(VisitorDay(day=day, code=code))
    try:
        db.commit()
    except IntegrityError:      # già contato oggi
        db.rollback()
        return
    db.execute(update(AnalyticsDay).where(AnalyticsDay.day == day).values(visitors=AnalyticsDay.visitors + 1))
    db.commit()


def _device(width: int) -> str:
    if width and width < 640:
        return "mobile"
    if width and width < 1024:
        return "tablet"
    return "desktop"


def _count(db: Session, match: dict, entry: int) -> None:
    where = [getattr(PageView, key) == value for key, value in match.items()]
    bump = update(PageView).where(*where).values(views=PageView.views + 1, entries=PageView.entries + entry)
    if db.execute(bump).rowcount == 0:
        db.add(PageView(**match, views=1, entries=entry))
        try:
            db.commit()
            return
        except IntegrityError:   # un'altra richiesta ha appena creato la stessa riga
            db.rollback()
            db.execute(bump)
    db.commit()


@api_router.post("/analytics/hit", status_code=204)
@limiter.limit("60/minute")
def page_hit(request: Request, payload: PageHitIn, db: Session = Depends(get_db)) -> Response:
    """Una pagina vista. Risponde sempre 204: chi non viene contato non lo sa."""
    if not get_settings().analytics_enabled or _not_counted(request):
        return Response(status_code=204)
    path = urlsplit(payload.path).path or "/"
    path = "/index.html" if path == "/" else path
    if not PAGE.match(path):
        return Response(status_code=204)
    host = (urlsplit(payload.referrer).hostname or "").lower().removeprefix("www.")[:120]
    # I domini del sito: quello configurato, quello della richiesta e quello che
    # mette il proxy davanti.
    own = {(urlsplit(url).hostname or "").lower().removeprefix("www.")
           for url in (site_url(request), str(request.url))} - {""}
    forwarded_host = (request.headers.get("x-forwarded-host") or "").split(",")[0].strip().lower()
    if forwarded_host:
        own.add(forwarded_host.removeprefix("www.").split(":")[0])
    # Il conteggio vale solo se arriva da una pagina del sito: altrimenti
    # chiunque potrebbe gonfiare i numeri da fuori.
    sender = request.headers.get("origin") or request.headers.get("referer") or ""
    sender_host = (urlsplit(sender).hostname or "").lower().removeprefix("www.")
    if sender and not _same_site(sender_host, own):
        return Response(status_code=204)
    internal = _same_site(host, own) and bool(host)
    day = local_today()
    _count(db, {"day": day, "path": path, "referrer": "" if internal else host,
                "device": _device(payload.width)}, entry=0 if internal else 1)
    _count_visitor(db, day, request)
    return Response(status_code=204)


@api_router.get("/admin/analytics", response_model=AnalyticsOut)
def analytics(
    days: int = Query(30, ge=1, le=365),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AnalyticsOut:
    """Le visite degli ultimi giorni: per giorno, pagine, provenienza e schermi."""
    since = local_today() - timedelta(days=days - 1)
    rows = db.scalars(select(PageView).where(PageView.day >= since)).all()
    visitors = dict(db.execute(
        select(AnalyticsDay.day, AnalyticsDay.visitors).where(AnalyticsDay.day >= since)
    ).all())
    per_day: dict = {since + timedelta(days=i): [0, 0] for i in range(days)}
    pages: Counter = Counter()
    referrers: Counter = Counter()
    devices: Counter = Counter()
    for row in rows:
        per_day.setdefault(row.day, [0, 0])
        per_day[row.day][0] += row.views
        per_day[row.day][1] += row.entries
        pages[row.path] += row.views
        if row.entries:
            referrers[row.referrer] += row.entries
        devices[row.device] += row.views

    def top(counter: Counter, n: int) -> list[AnalyticsCountOut]:
        return [AnalyticsCountOut(label=label, count=count) for label, count in counter.most_common(n)]

    return AnalyticsOut(
        enabled=get_settings().analytics_enabled,
        total_views=sum(v for v, _ in per_day.values()),
        total_entries=sum(e for _, e in per_day.values()),
        total_visitors=sum(visitors.get(day, 0) for day in per_day),
        days=[AnalyticsDayOut(day=day, views=v, entries=e, visitors=visitors.get(day, 0))
              for day, (v, e) in sorted(per_day.items())],
        pages=top(pages, 15), referrers=top(referrers, 10), devices=top(devices, 3),
    )


# ── Città già note ────────────────────────────────────────
# Le città si scrivevano a mano e finivano scritte in tre modi ("Roma", "roma",
# "ROMA"). Qui si restituiscono quelle che il sito conosce già, così la seconda
# persona che apre un negozio a Roma sceglie quella di chi c'era prima. Nessun
# elenco esterno: cresce con i dati, e a database vuoto non propone niente.
@api_router.get("/cities", response_model=list[str])
def known_cities(q: str = "", db: Session = Depends(get_db)) -> list[str]:
    from backend.app.models import Event, Location, Organization, Tournament

    prefisso = q.strip().lower()
    conteggio: dict[str, int] = {}
    for colonna in (Organization.city, Location.city, Tournament.city, Event.city):
        for (citta,) in db.execute(select(colonna).where(colonna != "")).all():
            pulita = citta.strip()
            if pulita and pulita.lower().startswith(prefisso):
                conteggio[pulita] = conteggio.get(pulita, 0) + 1
    # Le più usate per prime: sono quelle giuste più spesso.
    return [c for c, _ in sorted(conteggio.items(), key=lambda kv: (-kv[1], kv[0]))][:10]
