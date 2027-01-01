"""
tournaments.py — Il torneo come oggetto: crearlo, cambiarlo, aprirlo, chiuderlo.

Qui c'è il torneo in sé: la ricerca pubblica, la creazione, le modifiche, l'avvio
e la chiusura, l'annullamento, i soldi (pagamento e rimborsi) e gli avvisi.

Il resto sta accanto, sempre sotto /tournaments: gli elenchi di una persona in
my_tournaments.py, copie, modelli e calendario in tournament_copies.py, poi
tournament_announcements.py, tournament_exports.py e tournament_staff.py. Chi si
iscrive sta in tournament_registrations.py, il torneo mentre si gioca in
tournament_rounds.py, e quello che si calcola senza rispondere a una richiesta
sotto backend/app/services/.
"""
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import JSONResponse
from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.orm import InstrumentedAttribute, Session, joinedload, selectinload

from backend.app.core.cache import cache_invalidate
from backend.app.core.clock import local_today
from backend.app.core.problems import Problem
from backend.app.core.tenant import requested_org
from backend.app.core.validation import LABELS
from backend.app.db import get_db
from backend.app.games import is_enabled, online_platform
from backend.app.models import (
    Location,
    Organization,
    Payment,
    PaymentStatus,
    Registration,
    Round,
    Tournament,
    TournamentStatus,
    TournamentStructure,
    User,
)
from backend.app.schemas import (
    CheckoutCreate,
    LeftOutOut,
    PaymentOut,
    RefundDecisionIn,
    RefundRequestIn,
    RoundOut,
    StartCheckOut,
    TournamentControlsIn,
    TournamentCreate,
    TournamentOut,
    TournamentRefOut,
    TournamentUpdate,
    WarningOut,
)
from backend.app.security import get_current_user, get_optional_user, require_organizer
from backend.app.services import round_robin
from backend.app.services.audit import write_audit
from backend.app.services.discord import announce_round
from backend.app.services.entry_options import options_of
from backend.app.services.notifications import (
    deletion_notice,
    notify_tournament_changed,
    notify_tournament_started,
)
from backend.app.services.pairings import (
    NO_ROUNDS,
    create_round_for_tournament,
    eligible_registrations,
    ensure_hand_pairings,
    missing_to_play,
    players_needed,
    why_not_eligible,
)
from backend.app.services.payments import (
    closed_methods,
    in_person_only,
    online_payments_enabled,
    payment_methods,
    refund_at_provider,
    start_checkout,
)
from backend.app.services.registrations import (
    promote_from_waitlist,
    registered_count,
    taken_seats,
)
from backend.app.services.search import each_word
from backend.app.services.stores import (
    own_store,
    working_store,
)
from backend.app.services.tournament_access import (
    check_can_create,
    check_location,
    load_owned_tournament,
    owns_tournament,
    tournament_by_ref,
    visible_tournament,
)
from backend.app.services.tournament_closing import (
    cancel_with_refunds,
    erase_tournament,
    money_moved,
)
from backend.app.services.tournament_views import (
    bounding_box,
    filter_by_distance,
    tournament_out,
    tournament_with_counts,
)
from backend.app.services.warnings import build_context, tournament_warnings

router = APIRouter(prefix="/tournaments", tags=["tournaments"])


def _played_at(text: str) -> ColumnElement[bool]:
    """Dove si gioca, scritto sul torneo o preso dalla sede."""
    at_location = select(Location.id).where(or_(*(
        column.icontains(text, autoescape=True) for column in (Location.name, Location.address, Location.city)
    )))
    return or_(Tournament.venue.icontains(text, autoescape=True), Tournament.location_id.in_(at_location))


def _mentions(word: str) -> ColumnElement[bool]:
    """La parola è nel nome, nel luogo, nella città o nel negozio. La città del negozio vale
    solo per chi non dice dove si gioca: un torneo in trasferta non è nella città di casa."""
    def store_with(column: InstrumentedAttribute[str]) -> ColumnElement[bool]:
        return Tournament.organization_id.in_(
            select(Organization.id).where(column.icontains(word, autoescape=True)))
    nowhere = and_(Tournament.venue == "", Tournament.city == "",
                   Tournament.location_id.is_(None), Tournament.is_online.is_(False))
    return or_(
        Tournament.name.icontains(word, autoescape=True),
        Tournament.city.icontains(word, autoescape=True),
        _played_at(word),
        store_with(Organization.name),
        and_(nowhere, store_with(Organization.city)),
    )


@router.get("", response_model=list[TournamentOut])
def list_tournaments(
    org: Organization | None = Depends(requested_org),
    name: str | None = None,
    format: str | None = None,
    formats: str | None = None,
    event_types: str | None = None,
    games: str | None = None,
    rel: str | None = None,
    venue: str | None = None,
    stores: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    days: int | None = Query(default=None, ge=1, le=730),
    near_lat: float | None = Query(default=None, ge=-90, le=90),
    near_lng: float | None = Query(default=None, ge=-180, le=180),
    radius_km: float | None = Query(default=None, gt=0, le=20000),
    status: str | None = None,
    online: bool | None = None,
    limit: int = Query(default=500, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[TournamentOut]:
    """Elenco pubblico dei tornei di tutti i negozi, o di uno solo se la
    richiesta lo chiede (header del tenant o ?org=), con filtri di ricerca.

    I parametri a valori multipli (`status`, `formats`, `event_types`, `games`, `rel`,
    `stores`) accettano una lista separata da virgola. `name` cerca anche luogo, città
    e negozio (`_mentions`). `days` è una finestra
    temporale a partire da oggi; `near_lat`/`near_lng`/`radius_km` filtrano per
    distanza usando le coordinate del torneo o, se assenti, quelle del negozio.
    """
    stmt = select(Tournament).where(
        Tournament.status.not_in([TournamentStatus.CANCELLED, TournamentStatus.DRAFT]))
    if org:
        stmt = stmt.where(
            (Tournament.organization_id == org.id) | (Tournament.organization_id.is_(None))
        )
    if status:
        wanted = [s.strip() for s in status.split(",") if s.strip()]
        if wanted:
            stmt = stmt.where(Tournament.status.in_(wanted))
    if name:
        stmt = stmt.where(*each_word(name, _mentions))
    if format:
        stmt = stmt.where(Tournament.format == format)
    if formats:
        wanted = [f.strip() for f in formats.split(",") if f.strip()]
        if wanted:
            stmt = stmt.where(Tournament.format.in_(wanted))
    if games:
        wanted_games = [g.strip() for g in games.split(",") if g.strip()]
        if wanted_games:
            stmt = stmt.where(Tournament.game.in_(wanted_games))
    if event_types:
        wanted = [e.strip() for e in event_types.split(",") if e.strip()]
        if wanted:
            stmt = stmt.where(Tournament.event_type.in_(wanted))
    if rel:
        wanted = [r.strip() for r in rel.split(",") if r.strip()]
        if wanted:
            stmt = stmt.where(Tournament.rules_enforcement_level.in_(wanted))
    if stores:
        slugs = [s_.strip() for s_ in stores.split(",") if s_.strip()]
        if slugs:
            store_ids = db.scalars(select(Organization.id).where(Organization.slug.in_(slugs))).all()
            stmt = stmt.where(Tournament.organization_id.in_(store_ids or [0]))
    if days:
        today = local_today()
        stmt = stmt.where(Tournament.starts_on >= today, Tournament.starts_on <= today + timedelta(days=days))
    if venue:
        stmt = stmt.where(_played_at(venue))
    if online is not None:
        stmt = stmt.where(Tournament.is_online.is_(online))
    if date_from:
        stmt = stmt.where(Tournament.starts_on >= date_from)
    if date_to:
        stmt = stmt.where(Tournament.starts_on <= date_to)
    # Cerca vicino: prima si scartano in SQL quelli fuori dal riquadro, poi si
    # calcola la distanza vera solo sui rimasti (i tornei senza coordinate
    # proprie le ereditano dal negozio, quindi restano in gioco).
    if near_lat is not None and near_lng is not None and radius_km is not None:
        south, north, west, east = bounding_box(near_lat, near_lng, radius_km)
        stmt = stmt.where(or_(
            Tournament.latitude.is_(None),
            and_(Tournament.latitude.between(south, north), Tournament.longitude.between(west, east)),
        ))
    stmt = stmt.order_by(Tournament.starts_on.asc()).limit(limit).offset(offset)
    results = tournament_with_counts(stmt, db)
    if near_lat is not None and near_lng is not None:
        results = filter_by_distance(results, near_lat, near_lng, radius_km, db)
    return results


@router.post("", response_model=TournamentOut, status_code=201)
def create_tournament(
    payload: TournamentCreate,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> TournamentOut:
    check_can_create(organizer, own_store(organizer, db), db)
    # Prima il negozio, poi la sede: chi lo riceve adesso ci lavora già.
    store_id = working_store(organizer, db)
    check_location(payload.location_id, organizer, db)
    tournament = Tournament(
        **in_person_only(payload.model_dump(), db.get(Organization, store_id) if store_id else None),
        organizer_id=organizer.id,
        organization_id=store_id,
    )
    db.add(tournament)
    db.commit()
    db.refresh(tournament)
    cache_invalidate("tournaments:")
    return tournament_out(tournament, 0, db)


@router.get("/by-ref/{ref}", response_model=TournamentRefOut)
def tournament_of_link(ref: str, db: Session = Depends(get_db)) -> Tournament:
    """Dal codice di un link al numero con cui l'API chiama il torneo — pubblico."""
    tournament = tournament_by_ref(ref, db)
    if not tournament:
        raise HTTPException(status_code=404, detail="Torneo non trovato")
    return tournament


@router.get("/by-ref/{ref}/detail", response_model=TournamentOut)
def get_tournament_of_link(
    ref: str,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> TournamentOut:
    """Il torneo di un link, intero: la sua pagina lo chiede in una volta sola."""
    tournament = tournament_by_ref(ref, db)
    if not tournament:
        raise HTTPException(status_code=404, detail="Torneo non trovato")
    return get_tournament(tournament.id, user, db)


@router.get("/{tournament_id}", response_model=TournamentOut)
def get_tournament(
    tournament_id: int,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> TournamentOut:
    tournament = visible_tournament(tournament_id, user, db)
    return tournament_out(tournament, registered_count(tournament.id, db), db)


@router.get("/{tournament_id}/start-check", response_model=StartCheckOut)
def start_check(
    tournament_id: int,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> StartCheckOut:
    """Chi giocherebbe avviando adesso, e chi resterebbe fuori e perché. "Avvia"
    lasciava a casa chi non era a posto senza dirlo: la pagina lo chiede prima."""
    tournament = load_owned_tournament(tournament_id, organizer, db)
    missing = missing_to_play(tournament, db)
    missing.pop("in lista d'attesa", None)   # chi aspetta un posto sa già di non averlo
    return StartCheckOut(
        playing=len(eligible_registrations(tournament, db)),
        left_out=[LeftOutOut(reason=reason, names=names) for reason, names in missing.items()],
    )


@router.post("/{tournament_id}/start", response_model=RoundOut | None)
def start_tournament(
    tournament_id: int,
    by_hand: bool = False,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> RoundOut | None:
    """Avvia il torneo e abbina il primo turno. Con `by_hand` il turno non si
    crea: lo scrive l'organizzatore dalla Regia, e fino ad allora nessuno lo vede."""
    tournament = load_owned_tournament(tournament_id, organizer, db)
    if tournament.structure == TournamentStructure.REGISTRATION_ONLY:
        raise HTTPException(status_code=409, detail=NO_ROUNDS)
    if tournament.status not in {TournamentStatus.PUBLISHED, TournamentStatus.DRAFT}:
        raise HTTPException(status_code=409, detail="Il torneo è già iniziato o chiuso")
    if len(eligible_registrations(tournament, db)) < players_needed(tournament):
        raise HTTPException(status_code=409, detail=why_not_eligible(tournament, db))
    if by_hand:
        ensure_hand_pairings(tournament)
    tournament.status = TournamentStatus.RUNNING
    db.add(tournament)
    if by_hand:
        db.commit()
        result = None
    else:
        result = create_round_for_tournament(tournament, db)
    notify_tournament_started(tournament, eligible_registrations(tournament, db))
    if result:
        announce_round(tournament, result.number)
    return result


@router.post("/{tournament_id}/close", response_model=TournamentOut)
def close_tournament(
    tournament_id: int,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> TournamentOut:
    tournament = load_owned_tournament(tournament_id, organizer, db)
    if tournament.status == TournamentStatus.CANCELLED:
        raise HTTPException(status_code=409, detail="Un torneo annullato non si può chiudere")
    tournament.status = TournamentStatus.COMPLETED
    db.add(tournament)
    # Ferma i timer di tutti i round alla chiusura del torneo.
    for rnd in db.scalars(select(Round).where(Round.tournament_id == tournament_id)).all():
        rnd.ends_at = None
        db.add(rnd)
    write_audit(db, tournament.id, organizer.id, "tournament_closed", "Torneo chiuso")
    db.commit()
    db.refresh(tournament)
    cache_invalidate("tournaments:")
    cache_invalidate(f"standings:{tournament_id}")
    cache_invalidate(f"public-display:{tournament_id}")
    return tournament_out(tournament, registered_count(tournament.id, db), db)


@router.post("/{tournament_id}/reopen", response_model=TournamentOut)
def reopen_tournament(
    tournament_id: int,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> TournamentOut:
    """Riapre un torneo chiuso per sbaglio: torna in corso, con turni e risultati
    com'erano, e le liste tornano private finché non si richiude. Se non si è
    giocato nemmeno un turno torna in programma; a data passata torna in corso
    anche lui, o il giro dei tornei mai avviati (services/never_started.py) lo
    cancellerebbe subito. Da lì si gioca, oppure si elimina e le quote tornano."""
    tournament = load_owned_tournament(tournament_id, organizer, db)
    if tournament.status != TournamentStatus.COMPLETED:
        raise HTTPException(status_code=409, detail="Si riapre solo un torneo chiuso")
    past = tournament.starts_on < local_today()
    if past and tournament.structure == TournamentStructure.REGISTRATION_ONLY:
        raise HTTPException(status_code=409, detail="La data è passata e non ci sono turni da giocare: non c'è niente da riaprire")
    tournament.status = TournamentStatus.RUNNING if tournament.rounds or past else TournamentStatus.PUBLISHED
    write_audit(db, tournament.id, organizer.id, "tournament_reopened", "Torneo riaperto")
    db.commit()
    db.refresh(tournament)
    cache_invalidate("tournaments:")
    cache_invalidate(f"standings:{tournament_id}")
    cache_invalidate(f"public-display:{tournament_id}")
    return tournament_out(tournament, registered_count(tournament.id, db), db)


# Una volta avviato il torneo questi non cambiano più: rifarebbero abbinamenti,
# spareggi o pagamenti già fatti. Nome, descrizione, luogo e timer restano liberi.
LOCKED_AFTER_START = frozenset({
    "game", "format", "best_of", "starts_on", "start_time", "capacity", "entry_fee_cents",
    "pay_at_event", "pay_stripe", "pay_paypal", "structure", "swiss_rounds", "top_cut_size",
    "decklist_required", "check_in_required", "team_size", "is_online",
    "table_size", "points_win", "points_draw", "points_loss",
})


SERIES_OWN_FIELDS = frozenset({"starts_on"})   # ogni torneo della serie ha la sua data


def _apply_settings(tournament: Tournament, requested: dict, organizer: User, db: Session) -> dict:
    """Valida e applica le modifiche; ritorna quelle vere, già scritte nel
    registro. Ogni controllo viene prima di toccare il torneo: se uno fallisce,
    il torneo resta com'era."""
    from backend.app.games import GAMES, POINT_FIELDS, TABLE_POINTS, tables_problem

    changes = {
        key: value for key, value in requested.items()
        # null vuol dire "non toccare", tranne per l'orario, che si può togliere
        if (value is not None or key == "start_time") and getattr(tournament, key) != value
    }
    if not changes:
        return changes

    if tournament.status not in {TournamentStatus.DRAFT, TournamentStatus.PUBLISHED}:
        locked = sorted(set(changes) & LOCKED_AFTER_START)
        if locked:
            raise Problem(409, "A torneo avviato non si cambiano: {campi}",
                          campi=", ".join(dict.fromkeys(LABELS.get(key, key) for key in locked)))

    if "location_id" in changes:
        if changes["location_id"] == 0:
            changes["location_id"] = None
            if tournament.location_id is None:
                changes.pop("location_id")
        else:
            check_location(changes["location_id"], organizer, db)

    if "game" in changes:
        if not is_enabled(changes["game"]):
            raise Problem(422, "Gioco non disponibile: {gioco}", gioco=changes["game"])
        # Cambiando gioco si riparte dal suo formato dei match, se non se ne sceglie un altro.
        changes.setdefault("best_of", GAMES[changes["game"]].default_best_of)

    if {"is_online", "online_platform", "game"} & set(changes):
        if changes.get("is_online", tournament.is_online):
            game = changes.get("game", tournament.game)
            if not online_platform(game, changes.get("online_platform", tournament.online_platform)):
                raise HTTPException(status_code=422, detail="Scegli dove si gioca il torneo online")
        else:
            # Tornato al negozio: piattaforma e link non servono più.
            changes.update({key: "" for key in ("online_platform", "online_link") if getattr(tournament, key)})

    if changes.get("team_size", tournament.team_size) > 1 and changes.get("structure", tournament.structure) != "swiss":
        raise HTTPException(status_code=422, detail="I tornei a squadre si giocano in svizzera")
    problem = round_robin.settings_problem(
        *(changes.get(key, getattr(tournament, key)) for key in ("structure", "capacity", "team_size")))
    if problem:
        raise HTTPException(status_code=422, detail=problem)

    table_size = changes.get("table_size", tournament.table_size)
    if "table_size" in changes:
        # Cambia il modo di giocare: punti e partite ripartono dai suoi, se non se ne scelgono altri.
        for key, points in zip(POINT_FIELDS, TABLE_POINTS[table_size], strict=True):
            changes[key] = points if requested.get(key) is None else requested[key]
        changes.setdefault("best_of", GAMES[changes.get("game", tournament.game)].default_best_of)
    if table_size == 4:
        changes["best_of"] = 1
        fields = ("team_size", "structure", "top_cut_size", *POINT_FIELDS)
        problem = tables_problem(SimpleNamespace(**{key: changes.get(key, getattr(tournament, key)) for key in fields}))
        if problem:
            raise HTTPException(status_code=422, detail=problem)
    else:
        changes.update(zip(POINT_FIELDS, TABLE_POINTS[2], strict=True))
    changes = {key: value for key, value in changes.items() if getattr(tournament, key) != value}

    payments = {key: changes.get(key, getattr(tournament, key)) for key in ("pay_at_event", "pay_stripe", "pay_paypal")}
    if not any(payments.values()):
        raise HTTPException(status_code=422, detail="Serve almeno un metodo di pagamento (al banco, Stripe o PayPal)")

    if "capacity" in changes:
        active = taken_seats(tournament.id, db)
        if changes["capacity"] < active:
            raise Problem(409, "Ci sono già {n} iscritti: la capienza non può scendere sotto", n=active)

    if "entry_fee_cents" in changes:
        already_paid = db.scalar(
            select(func.count(Payment.id))
            .join(Registration, Registration.id == Payment.registration_id)
            .where(Registration.tournament_id == tournament.id, Payment.status == PaymentStatus.PAID,
                   Payment.amount_cents > 0)
        ) or 0
        if already_paid:
            raise HTTPException(status_code=409, detail="Qualcuno ha già pagato: la quota non si cambia più")
        options = options_of(tournament.id, db)
        if options and not changes["entry_fee_cents"]:
            raise HTTPException(status_code=409, detail="Il torneo ha dei biglietti: la quota non può diventare zero")
        cheaper = next((o for o in options if not o.closed and o.price_cents < changes["entry_fee_cents"]), None)
        if cheaper:
            raise Problem(409, "Il biglietto «{biglietto}» costerebbe meno della quota: toglilo prima", biglietto=cheaper.name)

    if not changes:
        return changes
    detail = "; ".join(f"{key}: {getattr(tournament, key)!s} → {value!s}" for key, value in changes.items())
    for key, value in changes.items():
        setattr(tournament, key, value)
    write_audit(db, tournament.id, organizer.id, "tournament_updated", detail[:1000])
    return changes


# Chi è iscritto si è organizzato su questi: se cambiano, glielo si dice.
WHEN_AND_WHERE = frozenset({"starts_on", "start_time", "venue", "city", "location_id", "is_online",
                            "online_platform"})


def _expecting_players(tournament: Tournament, db: Session) -> list[Registration]:
    """Iscritti e in lista d'attesa: chi conta di esserci."""
    return list(db.scalars(
        select(Registration)
        .where(Registration.tournament_id == tournament.id, Registration.dropped.is_(False))
        .options(joinedload(Registration.player))
    ).all())


def _following_in_series(tournament: Tournament, db: Session) -> list[Tournament]:
    """I tornei della serie dopo questo, finché non sono iniziati."""
    return list(db.scalars(
        select(Tournament).where(
            Tournament.series_id == tournament.series_id,
            Tournament.id != tournament.id,
            Tournament.starts_on > tournament.starts_on,
            Tournament.status.in_([TournamentStatus.DRAFT, TournamentStatus.PUBLISHED]),
        ).order_by(Tournament.starts_on)
    ).all())


@router.patch("/{tournament_id}", response_model=TournamentOut)
def update_tournament(
    tournament_id: int,
    payload: TournamentUpdate,
    series: bool = False,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> TournamentOut:
    """Modifica le impostazioni del torneo. Ogni cambio finisce nel registro.

    Con ?series=true le stesse modifiche vanno anche ai tornei successivi della
    serie non ancora iniziati. La data resta la loro; chi non può prenderle
    (capienza sotto gli iscritti, quota già pagata) resta com'era e viene elencato."""

    tournament = load_owned_tournament(tournament_id, organizer, db)
    requested = in_person_only(payload.model_dump(exclude_unset=True), tournament.store)
    # Chiusi, non si toccano: il modulo li manda falsi perché le pagine li
    # mostrano falsi, e a torneo avviato sembrerebbe un cambio vietato.
    for key in closed_methods(tournament.store):
        requested.pop(key, None)
    changes = _apply_settings(tournament, requested, organizer, db)
    touched = [tournament] if changes else []
    updated: int | None = None
    skipped: list[str] = []
    if series and tournament.series_id and changes:
        # Solo quello che è cambiato qui: il form manda tutti i campi, e gli
        # altri tornei della serie possono avere le loro differenze.
        wanted = {key: (0 if key == "location_id" and value is None else value)
                  for key, value in changes.items() if key not in SERIES_OWN_FIELDS}
        updated = 0
        for other in _following_in_series(tournament, db):
            if not owns_tournament(other, organizer, db):
                continue
            try:
                if _apply_settings(other, wanted, organizer, db):
                    updated += 1
                    touched.append(other)
            except HTTPException as exc:
                skipped.append(f"{other.starts_on:%d/%m}: {exc.detail}")
    if touched:
        db.commit()
        for changed in touched:
            if "capacity" in changes:
                promote_from_waitlist(changed, db)   # più posti: chi aspettava entra
            moved = WHEN_AND_WHERE & set(changes) - (SERIES_OWN_FIELDS if changed is not tournament else set())
            if moved and changed.status in {TournamentStatus.PUBLISHED, TournamentStatus.RUNNING}:
                notify_tournament_changed(changed, _expecting_players(changed, db))
            cache_invalidate(f"public-display:{changed.id}")
            cache_invalidate(f"registrations:{changed.id}")
        cache_invalidate("tournaments")
        db.refresh(tournament)
    return tournament_out(tournament, registered_count(tournament.id, db), db).model_copy(
        update={"series_updated": updated, "series_skipped": skipped}
    )


@router.delete("/{tournament_id}", status_code=204)
def delete_tournament(
    tournament_id: int,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> Response:
    """Elimina il torneo, o lo annulla se ci sono passati dei soldi.

    Con pagamenti incassati, rimborsati o da rimborsare il torneo non sparisce:
    diventa "Annullato", esce dal calendario, e iscrizioni e pagamenti restano,
    perché le ricevute si tengono per il tempo che chiede la legge fiscale
    (privacy.html). Prima si cancellavano con il torneo (24/11/2026). La
    risposta lo dice: 200 con `{"status": "cancelled", ...}` invece di 204.

    Annullare restituisce le quote incassate, con la regola di quando annulla il
    giocatore (`cancel_registration`): ogni pagamento diventa "Rimborso
    richiesto", e se il torneo non è iniziato si prova subito a restituirlo dal
    fornitore. Al banco, sul PayPal del negozio, se il fornitore rifiuta o a
    torneo iniziato resta da decidere all'organizzatore (Rimborsa / Rifiuta).
    Vale anche per chi si era ritirato tenendo la quota: il torneo non si gioca.
    Poi un'email a ognuno, iscritto, in lista d'attesa o con una quota di mezzo.
    L'avviso parte anche quando il torneo sparisce perché soldi non ne sono passati.
    La risposta conta i rimborsi partiti (`refunded`) e quelli da decidere
    (`refund_requested`). Un torneo già annullato non rimanda niente.
    """
    tournament = load_owned_tournament(tournament_id, organizer, db)
    # Un torneo concluso è parte dello storico: non può essere eliminato.
    if tournament.status == TournamentStatus.COMPLETED:
        raise HTTPException(status_code=409, detail="I tornei conclusi non possono essere eliminati (storico)")
    if money_moved(tournament, db):
        return JSONResponse(cancel_with_refunds(tournament, db))
    # Sparisce, ma chi ci contava deve saperlo: i testi si preparano adesso, perché
    # dopo il torneo non c'è più, e partono solo a cancellazione riuscita.
    awaited = tournament.status in {TournamentStatus.PUBLISHED, TournamentStatus.RUNNING}
    tell_players = deletion_notice(tournament, _expecting_players(tournament, db) if awaited else [])
    erase_tournament(tournament, db)
    db.commit()
    cache_invalidate("tournaments:")
    tell_players(db)
    return Response(status_code=204)


@router.patch("/{tournament_id}/controls", response_model=TournamentOut)
def update_tournament_controls(
    tournament_id: int,
    payload: TournamentControlsIn,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> TournamentOut:
    tournament = load_owned_tournament(tournament_id, organizer, db)
    for key, value in payload.model_dump(exclude_unset=True).items():
        # Solo il termine delle liste si può svuotare: per gli altri "niente" vuol dire com'è.
        if value is not None or key == "decklist_deadline":
            setattr(tournament, key, value)
    db.add(tournament)
    db.commit()
    db.refresh(tournament)
    # Tolti gli abbinamenti pubblici, i nomi spariscono subito dagli schermi.
    cache_invalidate(f"public-display:{tournament_id}")
    return tournament_out(tournament, registered_count(tournament.id, db), db)


@router.post("/{tournament_id}/checkout", response_model=PaymentOut)
def checkout(
    tournament_id: int,
    payload: CheckoutCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Payment:
    registration = db.scalar(
        select(Registration)
        .where(Registration.tournament_id == tournament_id, Registration.player_id == user.id)
        .options(selectinload(Registration.tournament), selectinload(Registration.payment))
    )
    if not registration:
        raise HTTPException(status_code=404, detail="Iscrizione non trovata")
    tournament = registration.tournament
    # Un torneo annullato non incassa: prima il pagamento partiva lo stesso.
    if tournament.status not in {TournamentStatus.PUBLISHED, TournamentStatus.RUNNING}:
        raise HTTPException(status_code=409, detail="Il torneo è stato annullato: non c'è niente da pagare")
    if not online_payments_enabled():
        raise HTTPException(status_code=409, detail="Su questo sito si paga al banco, il giorno del torneo")
    # Lo deve aver scelto l'organizzatore, e il negozio deve poterlo incassare.
    if payload.provider not in payment_methods(tournament):
        raise HTTPException(status_code=409, detail="Pagamento con Stripe non disponibile per questo torneo"
                            if payload.provider == "stripe" else
                            "Pagamento con PayPal non disponibile per questo torneo")
    payment = start_checkout(registration, payload.provider, db)
    db.refresh(payment)
    return payment


@router.post("/{tournament_id}/refund-request", response_model=PaymentOut)
def request_refund(
    tournament_id: int,
    payload: RefundRequestIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Payment:
    registration = db.scalar(
        select(Registration)
        .where(Registration.tournament_id == tournament_id, Registration.player_id == user.id)
        .options(selectinload(Registration.payment), selectinload(Registration.tournament))
    )
    if not registration or not registration.payment:
        raise HTTPException(status_code=404, detail="Pagamento non trovato")
    if registration.payment.status != PaymentStatus.PAID:
        raise HTTPException(status_code=409, detail="Il rimborso si chiede solo per un'iscrizione pagata")
    registration.payment.status = PaymentStatus.REFUND_REQUESTED
    registration.payment.refund_reason = payload.reason
    registration.payment.refund_requested_at = datetime.now(UTC)
    db.commit()
    db.refresh(registration.payment)
    cache_invalidate(f"registrations:{tournament_id}")
    cache_invalidate(f"my-reg:{tournament_id}:{user.id}")
    return registration.payment


@router.post("/{tournament_id}/payments/{payment_id}/refund", response_model=PaymentOut)
def decide_refund(
    tournament_id: int,
    payment_id: int,
    payload: RefundDecisionIn,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> Payment:
    load_owned_tournament(tournament_id, organizer, db)
    payment = db.scalar(
        select(Payment)
        .join(Registration)
        .where(Payment.id == payment_id, Registration.tournament_id == tournament_id)
    )
    if not payment:
        raise HTTPException(status_code=404, detail="Pagamento non trovato")
    if payment.status not in {PaymentStatus.PAID, PaymentStatus.REFUND_REQUESTED}:
        raise HTTPException(status_code=409, detail="Questo pagamento non si può rimborsare")
    if not payload.approve:
        payment.status = PaymentStatus.PAID
        payment.refund_reason = ""
        payment.refund_requested_at = None
        db.commit()
        db.refresh(payment)
        return payment

    # Al banco o sul PayPal del negozio i soldi li restituisce il negozio da sé:
    # qui l'organizzatore dice che l'ha fatto, e si registra.
    refund_at_provider(payment, db)
    payment.status = PaymentStatus.REFUNDED
    db.commit()
    db.refresh(payment)
    return payment


@router.get("/{tournament_id}/warnings", response_model=list[WarningOut])
def warnings_for_tournament(
    tournament_id: int,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> list[WarningOut]:
    tournament = load_owned_tournament(tournament_id, organizer, db)
    return tournament_warnings(tournament, build_context([tournament], db))
