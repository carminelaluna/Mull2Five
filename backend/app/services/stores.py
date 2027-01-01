"""
stores.py — Chi lavora per un negozio.

Far parte del negozio è esplicito (StoreMember). L'organization_id sull'account
dice solo per quale negozio si sta lavorando adesso: alla registrazione è il
negozio di default per tutti, quindi da solo non dà nessun diritto.

Il negozio di default è un deposito interno, non un negozio di qualcuno: dal
25/11/2026 chi crea un torneo senza far parte di un negozio ne riceve uno col
suo nome (`working_store`). Prima quei tornei uscivano a nome di "Mull2Five".
"""
from sqlalchemy import ColumnElement, and_, delete, false, func, or_, select, text
from sqlalchemy.orm import Session, aliased

from backend.app.core.clock import local_today
from backend.app.models import (
    Event,
    Location,
    Organization,
    PlayerTag,
    Registration,
    Season,
    StoreFollow,
    StoreMember,
    StoreRole,
    Suspension,
    Tournament,
    TournamentStatus,
    TournamentTemplate,
    User,
    UserRole,
    now_utc,
)
from backend.app.services.slugs import unique_slug

# Le parole che l'API usa dopo /organizations/: un negozio con quello slug non
# si raggiungerebbe.
RESERVED_SLUGS = {"mine", "current", "memberships"}

# Quello che un organizzatore crea, e la colonna che dice chi l'ha creato: è
# ciò che lo segue nel negozio che apre.
_OWN_ROWS = (
    (Tournament, Tournament.organizer_id),
    (Event, Event.organizer_id),
    (Season, Season.organizer_id),
    (TournamentTemplate, TournamentTemplate.created_by_id),
    (PlayerTag, PlayerTag.created_by_id),
)


def can_organize(user: User) -> bool:
    """Un giocatore non gestisce tornei, nemmeno quelli che aveva creato quando
    era organizzatore."""
    return user.role in {UserRole.ORGANIZER, UserRole.ADMIN}


def store_role(user_id: int, organization_id: int | None, db: Session) -> str | None:
    """Il ruolo nel negozio, o None per chi non ne fa parte."""
    if organization_id is None:
        return None
    return db.scalar(
        select(StoreMember.role).where(
            StoreMember.organization_id == organization_id, StoreMember.user_id == user_id
        )
    )


def store_ids(user: User, db: Session) -> list[int]:
    """I negozi di cui si fa parte."""
    return list(db.scalars(select(StoreMember.organization_id).where(StoreMember.user_id == user.id)))


def can_manage_store(user: User, organization_id: int, db: Session) -> bool:
    """Profilo, sedi e tornei del negozio: chiunque ne faccia parte, e l'admin."""
    return user.role == UserRole.ADMIN or store_role(user.id, organization_id, db) is not None


def is_store_owner(user: User, organization_id: int, db: Session) -> bool:
    """Decidere chi fa parte dello staff spetta al titolare."""
    return user.role == UserRole.ADMIN or store_role(user.id, organization_id, db) == StoreRole.OWNER


def staff_only(user: User, db: Session) -> bool:
    """Lavora per qualche negozio, ma non è titolare di nessuno."""
    roles = set(db.scalars(select(StoreMember.role).where(StoreMember.user_id == user.id)))
    return bool(roles) and StoreRole.OWNER not in roles


def can_create_tournaments(user: User, organization_id: int | None, db: Session) -> bool:
    """I tornei di un negozio li crea il titolare: chi è solo nello staff li
    gestisce. Senza negozio (None, o quello di default) crea chi non è nello
    staff di nessuno: il primo torneo gliene apre uno."""
    if user.role == UserRole.ADMIN:
        return True
    org = db.get(Organization, organization_id) if organization_id else None
    if org and not org.is_default:
        return store_role(user.id, org.id, db) == StoreRole.OWNER
    return not staff_only(user, db)


def managed_tournaments(user: User, db: Session) -> ColumnElement[bool]:
    """Condizione per i tornei che si gestiscono: i propri e quelli dei propri negozi."""
    if not can_organize(user):
        return false()
    stores = store_ids(user, db)
    in_store = Tournament.organization_id.in_(stores) if stores else false()
    return or_(Tournament.organizer_id == user.id, in_store)


def known_players(user_ids: list[int], organization_id: int, user: User, db: Session) -> set[int]:
    """Fra questi, i giocatori del negozio: chi ha un'iscrizione a un suo torneo, o
    a uno che l'organizzatore gestisce. Tag e sospensioni per id valgono solo per
    loro: dei clienti degli altri un negozio non sa niente."""
    return set(db.scalars(
        select(Registration.player_id).join(Tournament).where(
            Registration.player_id.in_(user_ids),
            or_(
                Tournament.organization_id == organization_id,
                managed_tournaments(user, db),
                Tournament.event_id.in_(select(Event.id).where(Event.organizer_id == user.id)),
            ),
        )
    ))


def open_tournaments() -> ColumnElement[bool]:
    """In corso, o pubblicati e non ancora passati."""
    return or_(
        Tournament.status == TournamentStatus.RUNNING,
        and_(Tournament.status == TournamentStatus.PUBLISHED, Tournament.starts_on >= local_today()),
    )


def only_organizer_of_open_tournaments(user: User, db: Session) -> bool:
    """Vero se, togliendogli il permesso di organizzare, un torneo aperto
    resterebbe senza nessuno che lo gestisce."""
    other = and_(User.id != user.id, User.is_active.is_(True),
                 User.role.in_([UserRole.ORGANIZER, UserRole.ADMIN]))
    in_store = select(StoreMember.id).join(User, User.id == StoreMember.user_id).where(
        StoreMember.organization_id == Tournament.organization_id, other).correlate(Tournament).exists()
    creator = select(User.id).where(User.id == Tournament.organizer_id, other).correlate(Tournament).exists()
    return bool(db.scalar(
        select(func.count(Tournament.id)).where(
            managed_tournaments(user, db), open_tournaments(), ~in_store, ~creator)
    ))


def only_owner_of_staffed_store(user: User, db: Session) -> bool:
    """Vero se è l'unico titolare di un negozio con altro staff: senza di lui
    nessuno potrebbe più creare i tornei (`can_create_tournaments`)."""
    mate = aliased(StoreMember)
    other = select(mate.id).join(User, User.id == mate.user_id).where(
        mate.organization_id == StoreMember.organization_id, mate.user_id != user.id,
        User.is_active.is_(True)).correlate(StoreMember)
    return bool(db.scalar(select(StoreMember.id).where(
        StoreMember.user_id == user.id, StoreMember.role == StoreRole.OWNER,
        other.exists(), ~other.where(mate.role == StoreRole.OWNER).exists(),
    ).limit(1)))


def active_suspension(user_id: int, organization_id: int | None, db: Session) -> Suspension | None:
    """La sospensione che oggi tiene il giocatore fuori dagli eventi del negozio."""
    if organization_id is None:
        return None
    return db.scalar(
        select(Suspension).where(Suspension.user_id == user_id, _suspended_today(organization_id))
    )


def suspended_among(user_ids: list[int], organization_id: int | None, db: Session) -> set[int]:
    """Lo stesso per tanti insieme, in una query sola."""
    if organization_id is None:
        return set()
    return set(db.scalars(
        select(Suspension.user_id).where(Suspension.user_id.in_(user_ids), _suspended_today(organization_id))
    ))


def _suspended_today(organization_id: int) -> ColumnElement[bool]:
    return and_(
        Suspension.organization_id == organization_id,
        Suspension.lifted_at.is_(None),
        or_(Suspension.ends_on.is_(None), Suspension.ends_on >= local_today()),
    )


# ── Il negozio di chi organizza ──────────────────────────────


def store_slug(name: str, db: Session) -> str:
    return unique_slug(name, Organization.slug, db, "org", reserved=RESERVED_SLUGS)


def keep_place(tournament: Tournament) -> None:
    """Stacca il torneo dalla sede tenendo scritto dove si gioca."""
    location = tournament.location
    if not tournament.venue:
        tournament.venue = location.label[:180]
        if tournament.latitude is None:
            tournament.latitude, tournament.longitude = location.latitude, location.longitude
    tournament.location_id = None
    tournament.location = None


def open_store(user: User, name: str, db: Session, city: str = "") -> Organization:
    """Apre un negozio di cui `user` è titolare, e da adesso lavora per quello.
    Quello che aveva creato senza negozio — tornei, eventi, circuiti, modelli e
    tag — viene con lui. Non salva: lo fa chi chiama."""
    org = Organization(slug=store_slug(name, db), name=name.strip(), city=city.strip(), is_default=False)
    db.add(org)
    db.flush()
    db.add(StoreMember(organization_id=org.id, user_id=user.id, role=StoreRole.OWNER))
    homeless = {None, db.scalar(select(Organization.id).where(Organization.is_default.is_(True)))}
    for model, creator in _OWN_ROWS:
        for row in db.scalars(select(model).where(creator == user.id)).all():
            if row.organization_id in homeless:
                row.organization_id = org.id
                # La sede era del negozio di prima: resta scritta, non collegata.
                if model is Tournament and row.location:
                    keep_place(row)
    user.organization_id = org.id
    return org


CLOSED_STORE_NAME = "Negozio chiuso"


def close_store(org: Organization, db: Session) -> None:
    """Chiude un negozio rimasto senza nessuno. Il negozio nato da solo porta il
    nome dell'account, e lo slug lo ripete: vanno via tutti e due, con il
    profilo, le sedi e l'email PayPal, che possono essere l'indirizzo di casa di
    chi organizzava. I tornei restano, con il luogo scritto. Non esce più fra i
    negozi. Gli incassi restano collegati: servono ai rimborsi."""
    for tournament in db.scalars(
        select(Tournament).join(Location, Tournament.location_id == Location.id)
        .where(Location.organization_id == org.id)
    ).all():
        keep_place(tournament)
    db.execute(delete(Location).where(Location.organization_id == org.id))
    db.execute(delete(StoreFollow).where(StoreFollow.organization_id == org.id))
    org.name = CLOSED_STORE_NAME
    org.slug = f"negozio-chiuso-{org.id}"
    org.description = org.city = org.address = org.website = org.logo_url = ""
    org.paypal_email = org.discord_webhook = ""
    org.latitude = org.longitude = None
    org.is_premium = False
    org.closed_at = now_utc()


def leave_stores(user: User, db: Session) -> None:
    """Chi elimina l'account esce dai suoi negozi. Dove resta qualcuno dello
    staff il negozio va avanti, e se se ne va il titolare lo diventa chi ne fa
    parte da più tempo; dove non resta nessuno, il negozio si chiude. Non salva:
    lo fa chi chiama."""
    memberships = db.scalars(select(StoreMember).where(StoreMember.user_id == user.id)).all()
    for membership in memberships:
        org_id = membership.organization_id
        db.delete(membership)
        others = db.scalars(
            select(StoreMember).join(User, User.id == StoreMember.user_id)
            .where(StoreMember.organization_id == org_id, StoreMember.user_id != user.id,
                   User.is_active.is_(True))
            # L'id, non la data: cresce sempre, mentre un orologio si corregge indietro.
            .order_by(StoreMember.id)
        ).all()
        org = db.get(Organization, org_id)
        if not others and not org.is_default:
            close_store(org, db)
        elif not any(m.role == StoreRole.OWNER for m in others):
            others[0].role = StoreRole.OWNER
    db.flush()


def own_store(user: User, db: Session) -> int | None:
    """Il negozio per cui si lavora, se c'è: quello scelto sull'account se se ne
    fa parte (all'admin basta averlo scelto), altrimenti il primo di cui si fa
    parte. Il negozio di default non conta: non è di nessuno."""
    current = db.get(Organization, user.organization_id) if user.organization_id else None
    if current and not current.is_default and (
        user.role == UserRole.ADMIN or store_role(user.id, current.id, db)
    ):
        return current.id
    stores = store_ids(user, db)
    return stores[0] if stores else None


def working_store(user: User, db: Session) -> int:
    """Il negozio in cui nasce quello che un organizzatore crea. Chi non ne ha
    uno lo riceve adesso, col nome del suo account: lo cambia dal back-office.
    Non salva: lo fa chi chiama, insieme a quello che sta creando."""
    store_id = own_store(user, db) or open_store(user, user.display_name, db).id
    user.organization_id = store_id
    return store_id


def give_stores_to_organizers(db: Session) -> int:
    """Chi aveva creato qualcosa nel negozio di default senza far parte di
    nessun negozio riceve il suo, come se lo creasse oggi. Gira a ogni avvio:
    dopo la prima volta non trova nessuno. Restituisce quanti negozi ha aperto."""
    if db.bind.dialect.name == "postgresql":
        # Lo stesso lucchetto delle altre semine: due avvii insieme non aprono
        # due negozi alla stessa persona.
        db.execute(text("SELECT pg_advisory_xact_lock(727275)"))
    default_id = db.scalar(select(Organization.id).where(Organization.is_default.is_(True)))
    homeless = [
        select(creator).where(or_(model.organization_id.is_(None), model.organization_id == default_id))
        for model, creator in _OWN_ROWS[:3]
    ]
    people = db.scalars(
        select(User).where(
            User.role.in_([UserRole.ORGANIZER, UserRole.ADMIN]),
            # Un account eliminato non apre negozi: avrebbe nome e titolare di nessuno.
            User.is_active.is_(True),
            ~select(StoreMember.id).where(StoreMember.user_id == User.id).exists(),
            or_(*(User.id.in_(q) for q in homeless)),
        ).order_by(User.id)
    ).all()
    for person in people:
        open_store(person, person.display_name, db)
    db.commit()
    return len(people)

