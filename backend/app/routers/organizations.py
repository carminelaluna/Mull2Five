"""
Router organizzazioni (multi-tenant). Elenco pubblico dei negozi e org corrente.
Un organizzatore apre il proprio negozio e ne decide lo staff; l'admin
li vede e li crea tutti.
"""
from datetime import UTC, date, datetime

import stripe
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from backend.app.core.cache import cache_invalidate
from backend.app.core.clock import local_today
from backend.app.core.config import get_settings
from backend.app.core.problems import Problem
from backend.app.core.tenant import resolve_org
from backend.app.db import get_db
from backend.app.models import (
    ApiKey,
    Location,
    Organization,
    StoreMember,
    StoreRole,
    Suspension,
    Tournament,
    TournamentStatus,
    User,
    UserRole,
)
from backend.app.schemas import (
    ApiKeyCreatedOut,
    ApiKeyIn,
    ApiKeyOut,
    LocationIn,
    LocationOut,
    OrganizationCreateIn,
    OrganizationOut,
    OrganizationUpdate,
    StoreCreate,
    StoreMemberIn,
    StoreMemberOut,
    StoreMemberRoleIn,
    StoreMembershipOut,
    StorePaymentsOut,
    StorePaypalIn,
    StoreProfileOut,
    StripeLinkOut,
    SuspensionIn,
    SuspensionOut,
)
from backend.app.security import get_current_user, require_admin, require_organizer
from backend.app.services import discord
from backend.app.services.api_keys import SHOWN_CHARS, hash_key, new_key
from backend.app.services.payments import stripe_call, takes_cards
from backend.app.services.slugs import slugify
from backend.app.services.store_follows import followers_count
from backend.app.services.stores import (
    active_suspension,
    can_manage_store,
    is_store_owner,
    keep_place,
    known_players,
    open_store,
    staff_only,
    store_ids,
    store_role,
)
from backend.app.services.tournament_views import haversine_km, tournament_with_counts

router = APIRouter(prefix="/organizations", tags=["organizations"])


def in_calendar(today: date):
    """In programma come nella ricerca degli eventi (events.js): pubblicato o in
    corso, da oggi in poi. Le bozze non sono pubbliche."""
    return and_(
        Tournament.status.in_([TournamentStatus.PUBLISHED, TournamentStatus.RUNNING]),
        Tournament.starts_on >= today,
    )


# Concluso come nella ricerca: chiuso dall'organizzatore. Contarli per data
# (fino al 30/11/2026) metteva fra i conclusi anche i tornei mai giocati e le
# bozze, e il negozio diceva "3 conclusi" dove la ricerca ne trovava zero.
_CONCLUDED = Tournament.status == TournamentStatus.COMPLETED


def _org_counts(org_ids: list[int], db: Session) -> dict[int, tuple[int, int]]:
    """Tornei in programma e tornei conclusi, per ogni negozio, in una query sola.

    L'elenco pubblico dei negozi ne mostra tanti insieme: una query a testa
    voleva dire un viaggio al database a testa, e il database sta altrove."""
    if not org_ids:
        return {}
    rows = db.execute(
        select(
            Tournament.organization_id,
            func.sum(case((in_calendar(local_today()), 1), else_=0)),
            func.sum(case((_CONCLUDED, 1), else_=0)),
        )
        .where(Tournament.organization_id.in_(org_ids))
        .group_by(Tournament.organization_id)
    ).all()
    return {row[0]: (int(row[1] or 0), int(row[2] or 0)) for row in rows}


def _org_out(org: Organization, db: Session, counts: tuple[int, int] | None = None) -> OrganizationOut:
    """Un negozio come lo vede l'API. `counts` è per chi ne serializza tanti e
    i conteggi li ha già presi tutti insieme."""
    upcoming, past = counts if counts is not None else _org_counts([org.id], db).get(org.id, (0, 0))
    return OrganizationOut.model_validate(org).model_copy(update={
        "upcoming_count": upcoming,
        "past_count": past,
    })


def _my_org_out(org: Organization, role: str, db: Session) -> OrganizationOut:
    """Il negozio per chi ci lavora."""
    return _org_out(org, db).model_copy(update={
        "my_role": role, "takes_cards": takes_cards(org), "followers_count": followers_count(org.id, db),
        "discord": discord.state(org)})


@router.get("", response_model=list[OrganizationOut])
def list_organizations(
    near_lat: float | None = None,
    near_lng: float | None = None,
    radius_km: float | None = None,
    premium_only: bool = False,
    db: Session = Depends(get_db),
) -> list[OrganizationOut]:
    """Elenco pubblico dei negozi, con conteggi e distanza opzionale. Il negozio
    di default non c'è: è un deposito interno, non un posto dove giocare. Nemmeno
    i negozi chiusi (`close_store`)."""
    stmt = select(Organization).where(Organization.is_default.is_(False), Organization.closed_at.is_(None))
    if premium_only:
        stmt = stmt.where(Organization.is_premium.is_(True))
    found = db.scalars(stmt.order_by(Organization.name)).all()
    counts = _org_counts([o.id for o in found], db)
    orgs = [_org_out(o, db, counts.get(o.id, (0, 0))) for o in found]
    if near_lat is None or near_lng is None:
        return orgs
    located = []
    for o in orgs:
        if o.latitude is None or o.longitude is None:
            continue
        distance = haversine_km(near_lat, near_lng, o.latitude, o.longitude)
        if radius_km is not None and distance > radius_km:
            continue
        located.append(o.model_copy(update={"distance_km": round(distance, 1)}))
    located.sort(key=lambda o: o.distance_km or 0)
    return located


@router.get("/{slug}/profile", response_model=StoreProfileOut)
def store_profile(slug: str, db: Session = Depends(get_db)) -> StoreProfileOut:
    """Pagina pubblica del negozio: anagrafica, prossimi eventi e albo d'oro."""
    org = db.scalar(
        select(Organization).where(Organization.slug == slug, Organization.closed_at.is_(None))
    )
    if not org:
        raise HTTPException(status_code=404, detail="Negozio non trovato")
    # Le stesse regole dei conteggi (`_org_counts`) e della ricerca degli eventi.
    base = select(Tournament).where(Tournament.organization_id == org.id)
    upcoming = tournament_with_counts(
        base.where(in_calendar(local_today())).order_by(Tournament.starts_on.asc()).limit(20), db
    )
    past = tournament_with_counts(
        base.where(_CONCLUDED).order_by(Tournament.starts_on.desc()).limit(20), db
    )
    return StoreProfileOut(organization=_org_out(org, db), upcoming=upcoming, past=past,
                           locations=_locations_of(org, db))


@router.patch("/{slug}", response_model=OrganizationOut)
def update_organization(
    slug: str,
    payload: OrganizationUpdate,
    user: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> OrganizationOut:
    """L'organizzatore cura il profilo del proprio negozio; l'admin quello di tutti."""
    org = db.scalar(select(Organization).where(Organization.slug == slug))
    if not org:
        raise HTTPException(status_code=404, detail="Negozio non trovato")
    if not can_manage_store(user, org.id, db):
        raise HTTPException(status_code=403, detail="Puoi modificare solo il tuo negozio")
    for field, value in payload.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(org, field, value)
    db.commit()
    db.refresh(org)
    return _org_out(org, db)


@router.get("/mine", response_model=OrganizationOut)
def my_organization(user: User = Depends(require_organizer), db: Session = Depends(get_db)) -> OrganizationOut:
    """Il negozio per cui lavora chi è collegato: quello che cura dal backoffice.
    404 finché non ne ha uno: il negozio di default non è di nessuno."""
    org = db.get(Organization, user.organization_id) if user.organization_id else None
    role = store_role(user.id, org.id, db) if org else None
    # All'admin basta averlo scelto, ma non il negozio di default: senza un
    # negozio suo deve vedere "Apri il negozio" come tutti.
    if org and not role and user.role == UserRole.ADMIN and not org.is_default:
        role = StoreRole.OWNER
    if not org or not role:
        raise HTTPException(status_code=404, detail="Non fai ancora parte di un negozio")
    return _my_org_out(org, role, db)


@router.post("/mine", response_model=OrganizationOut, status_code=201)
def create_my_store(
    payload: StoreCreate,
    user: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> OrganizationOut:
    """Apre il proprio negozio: chi lo crea ne è il titolare. I tornei, gli
    eventi e i tag creati finora senza negozio vengono con lui."""
    if user.role != UserRole.ADMIN and staff_only(user, db):
        raise HTTPException(
            status_code=403,
            detail="Fai parte dello staff di un negozio: per aprirne uno tuo chiedi a chi gestisce il sito",
        )
    org = open_store(user, payload.name, db, city=payload.city)
    db.commit()
    _forget_tournaments()
    return _my_org_out(org, StoreRole.OWNER, db)


@router.get("/memberships", response_model=list[StoreMembershipOut])
def my_memberships(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[StoreMembershipOut]:
    """I negozi per cui si lavora, per passare dall'uno all'altro."""
    rows = db.execute(
        select(Organization, StoreMember.role)
        .join(StoreMember, StoreMember.organization_id == Organization.id)
        .where(StoreMember.user_id == user.id)
        .order_by(Organization.name)
    ).all()
    return [
        StoreMembershipOut(slug=org.slug, name=org.name, role=role, current=org.id == user.organization_id)
        for org, role in rows
    ]


@router.post("/{slug}/use", response_model=OrganizationOut)
def use_store(slug: str, user: User = Depends(require_organizer), db: Session = Depends(get_db)) -> OrganizationOut:
    """Lavora per questo negozio: i tornei nuovi nascono qui."""
    org = _store(slug, db)
    role = store_role(user.id, org.id, db)
    if not role:
        raise HTTPException(status_code=403, detail="Non fai parte dello staff di questo negozio")
    user.organization_id = org.id
    db.commit()
    return _my_org_out(org, role, db)


@router.get("/current", response_model=OrganizationOut)
def current_organization(org: Organization = Depends(resolve_org)) -> Organization:
    if not org:
        raise HTTPException(status_code=404, detail="Nessuna organizzazione configurata")
    return org


@router.post("", response_model=OrganizationOut, status_code=201)
def create_organization(
    payload: OrganizationCreateIn,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Organization:
    name = payload.name
    slug = slugify(payload.slug or name, "org", Organization.slug.type.length)
    if db.scalar(select(Organization).where(Organization.slug == slug)):
        raise HTTPException(status_code=409, detail="Slug già in uso")
    org = Organization(slug=slug, name=name, is_default=False)
    db.add(org)
    db.commit()
    db.refresh(org)
    return org


# ── Sedi ──────────────────────────────────────────────────────


def _store(slug: str, db: Session) -> Organization:
    org = db.scalar(select(Organization).where(Organization.slug == slug))
    if not org:
        raise HTTPException(status_code=404, detail="Negozio non trovato")
    return org


def _managed_store(slug: str, user: User, db: Session) -> Organization:
    org = _store(slug, db)
    if not can_manage_store(user, org.id, db):
        raise HTTPException(status_code=403, detail="Puoi modificare solo il tuo negozio")
    return org


def _locations_of(org: Organization, db: Session) -> list[Location]:
    return list(db.scalars(
        select(Location).where(Location.organization_id == org.id).order_by(Location.name)
    ).all())


def _store_location(org: Organization, location_id: int, db: Session) -> Location:
    location = db.get(Location, location_id)
    if not location or location.organization_id != org.id:
        raise HTTPException(status_code=404, detail="Sede non trovata")
    return location


@router.get("/{slug}/locations", response_model=list[LocationOut])
def list_locations(slug: str, db: Session = Depends(get_db)) -> list[Location]:
    """Le sedi del negozio: pubbliche, come l'indirizzo."""
    return _locations_of(_store(slug, db), db)


@router.post("/{slug}/locations", response_model=LocationOut, status_code=201)
def create_location(
    slug: str,
    payload: LocationIn,
    user: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> Location:
    org = _managed_store(slug, user, db)
    location = Location(organization_id=org.id, **payload.model_dump())
    db.add(location)
    db.commit()
    db.refresh(location)
    return location


@router.put("/{slug}/locations/{location_id}", response_model=LocationOut)
def update_location(
    slug: str,
    location_id: int,
    payload: LocationIn,
    user: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> Location:
    location = _store_location(_managed_store(slug, user, db), location_id, db)
    for field, value in payload.model_dump().items():
        setattr(location, field, value)
    db.commit()
    db.refresh(location)
    _forget_tournaments()
    return location


@router.delete("/{slug}/locations/{location_id}", status_code=204)
def delete_location(
    slug: str,
    location_id: int,
    user: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> None:
    """Toglie una sede. I tornei che la usavano tengono scritto dove si sono
    giocati: lo storico non deve perdere il luogo."""
    location = _store_location(_managed_store(slug, user, db), location_id, db)
    for tournament in db.scalars(select(Tournament).where(Tournament.location_id == location.id)).all():
        keep_place(tournament)
    db.delete(location)
    db.commit()
    _forget_tournaments()


# ── Incassi online del negozio ────────────────────────────
# Stripe Connect (account Express): il titolare collega il suo account e i
# pagamenti con carta dei tornei del negozio arrivano lì. PayPal: gli ordini
# hanno come beneficiario l'email PayPal del negozio.

def _payments_owner_store(slug: str, user: User, db: Session) -> Organization:
    org = _store(slug, db)
    if not is_store_owner(user, org.id, db):
        raise HTTPException(status_code=403, detail="Gli incassi del negozio li gestisce il titolare")
    return org


def _payments_out(org: Organization) -> StorePaymentsOut:
    settings = get_settings()
    status = "none" if not org.stripe_account_id else ("active" if org.stripe_charges_enabled else "pending")
    return StorePaymentsOut(
        stripe_available=bool(settings.stripe_secret_key), stripe_status=status,
        stripe_account_id=org.stripe_account_id,
        paypal_available=settings.paypal_payments_enabled, paypal_email=org.paypal_email,
        platform_fee_percent=settings.platform_fee_percent,
    )


STRIPE_REFUSES_ACCOUNT = "{chi} ha rifiutato il collegamento del conto: {motivo}"


@router.get("/{slug}/payments", response_model=StorePaymentsOut)
def store_payments(slug: str, user: User = Depends(require_organizer), db: Session = Depends(get_db)) -> StorePaymentsOut:
    return _payments_out(_payments_owner_store(slug, user, db))


def _stripe_v2():
    """I conti nuovi Stripe li fa aprire solo da qui (Accounts v2). Il resto, notifiche
    comprese, li legge come prima."""
    return stripe.StripeClient(get_settings().stripe_secret_key, http_client=stripe.default_http_client,
                               max_network_retries=stripe.max_network_retries).v2.core


@router.post("/{slug}/stripe/connect", response_model=StripeLinkOut)
def connect_stripe(slug: str, user: User = Depends(require_organizer), db: Session = Depends(get_db)) -> StripeLinkOut:
    """Il link per collegare (o finire di configurare) l'account Stripe del negozio."""
    org = _payments_owner_store(slug, user, db)
    if not org.stripe_account_id:
        with stripe_call(STRIPE_REFUSES_ACCOUNT):
            account = _stripe_v2().accounts.create({
                "display_name": org.name, "contact_email": user.email, "identity": {"country": "IT"},
                # Un conto Stripe completo, del negozio: commissioni, contestazioni e
                # saldo negativo restano fra lui e Stripe.
                "dashboard": "full",
                "defaults": {"responsibilities": {"fees_collector": "stripe", "losses_collector": "stripe"}},
                "configuration": {"merchant": {"capabilities": {"card_payments": {"requested": True}}}},
                "metadata": {"organization_id": str(org.id)},
            })
        org.stripe_account_id = account.id
        org.stripe_charges_enabled = False
        db.commit()
    back = f"{str(get_settings().frontend_url).rstrip('/')}/organizer.html?sezione=negozio"
    with stripe_call(STRIPE_REFUSES_ACCOUNT):
        link = _stripe_v2().account_links.create({
            "account": org.stripe_account_id,
            "use_case": {"type": "account_onboarding", "account_onboarding": {
                "refresh_url": f"{back}&stripe=refresh", "return_url": f"{back}&stripe=return"}},
        })
    return StripeLinkOut(url=link.url)


@router.post("/{slug}/stripe/refresh", response_model=StorePaymentsOut)
def refresh_stripe(slug: str, user: User = Depends(require_organizer), db: Session = Depends(get_db)) -> StorePaymentsOut:
    """Al ritorno da Stripe: l'account può già incassare?"""
    org = _payments_owner_store(slug, user, db)
    if org.stripe_account_id:
        with stripe_call(STRIPE_REFUSES_ACCOUNT):
            org.stripe_charges_enabled = bool(stripe.Account.retrieve(org.stripe_account_id).charges_enabled)
        db.commit()
        _forget_tournaments()
    return _payments_out(org)


@router.delete("/{slug}/stripe", status_code=204)
def disconnect_stripe(slug: str, user: User = Depends(require_organizer), db: Session = Depends(get_db)) -> None:
    """Scollega l'account: nei tornei del negozio si paga al banco. L'account su Stripe resta suo."""
    org = _payments_owner_store(slug, user, db)
    org.stripe_account_id = ""
    org.stripe_charges_enabled = False
    db.commit()
    _forget_tournaments()


@router.put("/{slug}/paypal", response_model=StorePaymentsOut)
def set_store_paypal(
    slug: str, payload: StorePaypalIn, user: User = Depends(require_organizer), db: Session = Depends(get_db),
) -> StorePaymentsOut:
    org = _payments_owner_store(slug, user, db)
    org.paypal_email = payload.paypal_email.strip().lower()
    db.commit()
    return _payments_out(org)


# ── Chiavi dell'API pubblica ──────────────────────────────
# Le crea e le revoca il titolare: danno i dati del negozio a un altro programma.

MAX_API_KEYS = 10


def _key_owner_store(slug: str, user: User, db: Session) -> Organization:
    org = _store(slug, db)
    if not is_store_owner(user, org.id, db):
        raise HTTPException(status_code=403, detail="Le chiavi API le gestisce il titolare del negozio")
    return org


def _api_key_out(key: ApiKey, db: Session) -> ApiKeyOut:
    author = db.get(User, key.created_by_id) if key.created_by_id else None
    return ApiKeyOut(id=key.id, name=key.name, prefix=key.prefix, created_at=key.created_at,
                     last_used_at=key.last_used_at, created_by=author.display_name if author else None)


@router.get("/{slug}/api-keys", response_model=list[ApiKeyOut])
def list_api_keys(slug: str, user: User = Depends(require_organizer), db: Session = Depends(get_db)) -> list[ApiKeyOut]:
    org = _key_owner_store(slug, user, db)
    keys = db.scalars(select(ApiKey).where(ApiKey.organization_id == org.id, ApiKey.revoked_at.is_(None))
                      .order_by(ApiKey.created_at, ApiKey.id)).all()
    return [_api_key_out(key, db) for key in keys]


@router.post("/{slug}/api-keys", response_model=ApiKeyCreatedOut, status_code=201)
def create_api_key(
    slug: str, payload: ApiKeyIn, user: User = Depends(require_organizer), db: Session = Depends(get_db),
) -> ApiKeyCreatedOut:
    """Una chiave nuova: la risposta è l'unica volta che si vede in chiaro."""
    org = _key_owner_store(slug, user, db)
    active = db.scalars(select(ApiKey.id).where(ApiKey.organization_id == org.id, ApiKey.revoked_at.is_(None))).all()
    if len(active) >= MAX_API_KEYS:
        raise Problem(409, "Al massimo {n} chiavi attive: revocane una", n=MAX_API_KEYS)
    raw = new_key()
    key = ApiKey(organization_id=org.id, created_by_id=user.id, name=payload.name.strip(),
                 prefix=raw[:SHOWN_CHARS], key_hash=hash_key(raw))
    db.add(key)
    db.commit()
    db.refresh(key)
    return ApiKeyCreatedOut(**_api_key_out(key, db).model_dump(), key=raw)


@router.delete("/{slug}/api-keys/{key_id}", status_code=204)
def revoke_api_key(slug: str, key_id: int, user: User = Depends(require_organizer), db: Session = Depends(get_db)) -> None:
    org = _key_owner_store(slug, user, db)
    key = db.get(ApiKey, key_id)
    if not key or key.organization_id != org.id or key.revoked_at:
        raise HTTPException(status_code=404, detail="Chiave non trovata")
    key.revoked_at = datetime.now(UTC)
    db.commit()


def _forget_tournaments() -> None:
    """Le liste in cache mostrano ancora la sede vecchia: via."""

    cache_invalidate("tournaments:")


# ── Staff del negozio ─────────────────────────────────────────


def _owned_store(slug: str, user: User, db: Session) -> Organization:
    org = _store(slug, db)
    if not is_store_owner(user, org.id, db):
        raise HTTPException(status_code=403, detail="Lo staff lo decide il titolare del negozio")
    return org


def _member(org: Organization, user_id: int, db: Session) -> StoreMember:
    member = db.scalar(
        select(StoreMember).where(StoreMember.organization_id == org.id, StoreMember.user_id == user_id)
    )
    if not member:
        raise HTTPException(status_code=404, detail="Non fa parte dello staff")
    return member


def _other_owners(org: Organization, user_id: int, db: Session) -> int:
    return len(db.scalars(
        select(StoreMember.id).where(
            StoreMember.organization_id == org.id,
            StoreMember.role == StoreRole.OWNER,
            StoreMember.user_id != user_id,
        )
    ).all())


def _member_out(member: StoreMember) -> StoreMemberOut:
    return StoreMemberOut(
        user_id=member.user_id, display_name=member.user.display_name, email=member.user.email,
        role=member.role, created_at=member.created_at,
    )


@router.get("/{slug}/members", response_model=list[StoreMemberOut])
def list_members(slug: str, user: User = Depends(require_organizer), db: Session = Depends(get_db)) -> list[StoreMemberOut]:
    org = _managed_store(slug, user, db)
    members = db.scalars(
        select(StoreMember).where(StoreMember.organization_id == org.id).order_by(StoreMember.created_at)
    ).all()
    return [_member_out(m) for m in members]


@router.post("/{slug}/members", response_model=StoreMemberOut, status_code=201)
def add_member(
    slug: str,
    payload: StoreMemberIn,
    user: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> StoreMemberOut:
    """Aggiunge allo staff un account che esiste già. Chi era solo giocatore
    diventa organizzatore: senza, il backoffice non gli si aprirebbe."""
    org = _owned_store(slug, user, db)
    person = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not person:
        raise HTTPException(status_code=404, detail="Nessun account con questa email: deve prima registrarsi")
    if store_role(person.id, org.id, db):
        raise HTTPException(status_code=409, detail="Fa già parte dello staff")
    member = StoreMember(organization_id=org.id, user_id=person.id, role=payload.role)
    db.add(member)
    if person.role == UserRole.PLAYER:
        person.role = UserRole.ORGANIZER
    # Chi non lavorava ancora per nessun negozio comincia da questo.
    if not store_role(person.id, person.organization_id, db):
        person.organization_id = org.id
    db.commit()
    db.refresh(member)
    return _member_out(member)


@router.patch("/{slug}/members/{user_id}", response_model=StoreMemberOut)
def change_member_role(
    slug: str,
    user_id: int,
    payload: StoreMemberRoleIn,
    user: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> StoreMemberOut:
    org = _owned_store(slug, user, db)
    member = _member(org, user_id, db)
    if member.role == StoreRole.OWNER and payload.role != StoreRole.OWNER and not _other_owners(org, user_id, db):
        raise HTTPException(status_code=409, detail="Il negozio resterebbe senza titolare")
    member.role = payload.role
    db.commit()
    db.refresh(member)
    return _member_out(member)


@router.delete("/{slug}/members/{user_id}", status_code=204)
def remove_member(
    slug: str,
    user_id: int,
    user: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> None:
    """Toglie qualcuno dallo staff; ognuno può anche andarsene da sé. I tornei
    che ha creato restano al negozio. Chi era solo nello staff, e non lavora per
    nessun altro negozio, torna giocatore: sennò uscendo potrebbe aprirne uno."""
    org = _store(slug, db)
    if user_id != user.id and not is_store_owner(user, org.id, db):
        raise HTTPException(status_code=403, detail="Lo staff lo decide il titolare del negozio")
    member = _member(org, user_id, db)
    if member.role == StoreRole.OWNER and not _other_owners(org, user_id, db):
        raise HTTPException(status_code=409, detail="Il negozio resterebbe senza titolare")
    person = member.user
    was_staff = member.role != StoreRole.OWNER
    db.delete(member)
    db.flush()
    if was_staff and person.role == UserRole.ORGANIZER and not store_ids(person, db):
        person.role = UserRole.PLAYER
        # La pagina aperta crede ancora al ruolo di prima.
        person.token_version = (person.token_version or 0) + 1
    if person.organization_id == org.id:
        # Torna al negozio di default, o a un altro di cui fa ancora parte.
        other = db.scalar(select(StoreMember.organization_id).where(StoreMember.user_id == person.id))
        person.organization_id = other or db.scalar(
            select(Organization.id).where(Organization.is_default.is_(True))
        )
    db.commit()


# ── Sospensioni ──────────────────────────────────────────────


def _suspension_out(suspension: Suspension, today: date) -> SuspensionOut:
    return SuspensionOut(
        id=suspension.id, user_id=suspension.user_id,
        display_name=suspension.user.display_name, email=suspension.user.email,
        reason=suspension.reason, ends_on=suspension.ends_on, created_at=suspension.created_at,
        created_by_name=suspension.created_by.display_name if suspension.created_by else None,
        lifted_at=suspension.lifted_at, active=suspension.is_active(today),
    )


@router.get("/{slug}/suspensions", response_model=list[SuspensionOut])
def list_suspensions(slug: str, user: User = Depends(require_organizer), db: Session = Depends(get_db)) -> list[SuspensionOut]:
    """Tutte, anche quelle finite o revocate: lo storico serve a decidere la prossima."""
    org = _managed_store(slug, user, db)
    today = local_today()
    rows = [_suspension_out(s, today) for s in db.scalars(
        select(Suspension).where(Suspension.organization_id == org.id).order_by(Suspension.created_at.desc())
    ).all()]
    return sorted(rows, key=lambda s: not s.active)   # prima quelle in corso


@router.post("/{slug}/suspensions", response_model=SuspensionOut, status_code=201)
def suspend_player(
    slug: str,
    payload: SuspensionIn,
    user: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> SuspensionOut:
    """Esclude un giocatore dagli eventi del negozio. Le iscrizioni che ha già
    restano: l'organizzatore le vede segnalate negli avvisi del torneo e decide."""
    org = _managed_store(slug, user, db)
    if payload.user_id:
        known = known_players([payload.user_id], org.id, user, db)
        person = db.get(User, payload.user_id) if known else None
    else:
        person = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not person and payload.user_id:
        raise HTTPException(status_code=404, detail="Non si è mai iscritto a un torneo del negozio")
    if not person:
        raise HTTPException(status_code=404, detail="Nessun account con questa email")
    today = local_today()
    if payload.ends_on and payload.ends_on < today:
        raise HTTPException(status_code=422, detail="La fine della sospensione è già passata")
    if store_role(person.id, org.id, db):
        raise HTTPException(status_code=409, detail="Fa parte dello staff del negozio")
    if active_suspension(person.id, org.id, db):
        raise HTTPException(status_code=409, detail="È già sospeso: revoca quella in corso per cambiarla")
    suspension = Suspension(
        organization_id=org.id, user_id=person.id, reason=payload.reason.strip(),
        ends_on=payload.ends_on, created_by_id=user.id,
    )
    db.add(suspension)
    db.commit()
    db.refresh(suspension)
    return _suspension_out(suspension, today)


@router.post("/{slug}/suspensions/{suspension_id}/lift", response_model=SuspensionOut)
def lift_suspension(
    slug: str,
    suspension_id: int,
    user: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> SuspensionOut:
    org = _managed_store(slug, user, db)
    suspension = db.get(Suspension, suspension_id)
    if not suspension or suspension.organization_id != org.id:
        raise HTTPException(status_code=404, detail="Sospensione non trovata")
    today = local_today()
    if not suspension.is_active(today):
        raise HTTPException(status_code=409, detail="Non è più in corso")
    suspension.lifted_at = datetime.now(UTC)
    suspension.lifted_by_id = user.id
    db.commit()
    db.refresh(suspension)
    return _suspension_out(suspension, today)

