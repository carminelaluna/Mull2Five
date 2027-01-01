"""
tournament_copies.py — Un torneo che nasce da un altro: copie, ripetizioni, modelli, calendario.

Va incluso prima di tournaments.py: `/templates` non deve finire in `/{tournament_id}`.
"""
import json
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from backend.app.core.cache import cache_invalidate
from backend.app.core.clock import local_today
from backend.app.core.problems import Problem
from backend.app.db import get_db
from backend.app.games import get_game
from backend.app.models import (
    EntryOption,
    Organization,
    RegistrationField,
    Season,
    Tournament,
    TournamentSeries,
    TournamentStatus,
    TournamentTemplate,
    User,
)
from backend.app.schemas import (
    RepeatIn,
    RepeatPreviewOut,
    ScheduleImportIn,
    ScheduleImportOut,
    ScheduleRowOut,
    TournamentCreate,
    TournamentOut,
    TournamentTemplateIn,
    TournamentTemplateOut,
)
from backend.app.security import require_organizer
from backend.app.services.entry_options import options_of
from backend.app.services.payments import (
    in_person_only,
)
from backend.app.services.registrations import (
    fields_of,
)
from backend.app.services.schedule_import import parse_schedule_csv
from backend.app.services.stores import (
    own_store,
    store_ids,
    working_store,
)
from backend.app.services.tournament_access import (
    check_can_create,
    check_location,
    load_owned_tournament,
)
from backend.app.services.tournament_views import (
    tournament_out,
)

router = APIRouter(prefix="/tournaments", tags=["tournaments"])


def _copy_tournament(src: Tournament, organizer: User, starts_on: date, series_id: int | None = None) -> Tournament:
    """Lo stesso torneo in un'altra data: impostazioni sì, iscritti e round no."""
    return Tournament(
        organizer_id=organizer.id,
        organization_id=src.organization_id,
        event_type=src.event_type,
        team_size=src.team_size,
        table_size=src.table_size,
        points_win=src.points_win,
        points_draw=src.points_draw,
        points_loss=src.points_loss,
        pod_size=src.pod_size,
        latitude=src.latitude,
        longitude=src.longitude,
        series_id=series_id,
        starts_on=starts_on,
        name=src.name,
        format=src.format,
        game=src.game,
        best_of=src.best_of,
        allow_intentional_draws=src.allow_intentional_draws,
        rules_enforcement_level=src.rules_enforcement_level,
        venue=src.venue,
        city=src.city,
        location_id=src.location_id,
        start_time=src.start_time,
        capacity=src.capacity,
        entry_fee_cents=src.entry_fee_cents,
        currency=src.currency,
        status=TournamentStatus.PUBLISHED,
        structure=src.structure,
        swiss_rounds=src.swiss_rounds,
        top_cut_size=src.top_cut_size,
        decklist_required=src.decklist_required,
        check_in_required=src.check_in_required,
        self_check_in_enabled=src.self_check_in_enabled,
        late_registration_enabled=src.late_registration_enabled,
        registration_mode=src.registration_mode,
        pairings_public=src.pairings_public,
        standings_public=src.standings_public,
        decklists_public=src.decklists_public,
        round_timer_minutes=src.round_timer_minutes,
        refund_policy=src.refund_policy,
        invite_code_required=src.invite_code_required,
        email_notifications_enabled=src.email_notifications_enabled,
        legal_validation_enabled=src.legal_validation_enabled,
        description=src.description,
        season_id=src.season_id,
        invites=src.invites,      # l'ID evento no: ogni data ha il suo
        is_online=src.is_online,
        online_platform=src.online_platform,
        online_link=src.online_link,
        **in_person_only({
            "pay_at_event": src.pay_at_event, "pay_stripe": src.pay_stripe, "pay_paypal": src.pay_paypal,
        }, src.store),
    )


def _add_copies(src: Tournament, copies: list[Tournament], db: Session) -> None:
    """Le copie con le domande dell'iscrizione e i biglietti in vendita: fanno parte del torneo come le
    altre impostazioni. Le risposte sono dei giocatori, e restano di là."""
    season = db.get(Season, src.season_id) if src.season_id else None
    for copy in copies:
        if season and not season.is_active:
            copy.season_id = None   # un circuito chiuso non prende tornei
    db.add_all(copies)
    db.flush()
    for field in fields_of(src.id, db):
        db.add_all(RegistrationField(
            tournament_id=copy.id, label=field.label, kind=field.kind, options=field.options,
            required=field.required, position=field.position,
        ) for copy in copies)
    for option in options_of(src.id, db):
        if not option.closed:
            db.add_all(EntryOption(tournament_id=copy.id, name=option.name, price_cents=option.price_cents,
                                   places=option.places) for copy in copies)


# Una serie si crea al massimo un anno avanti: oltre, è più facile ripeterla dopo.
SERIES_LIMIT = 52


def _nth_weekday(year: int, month: int, weekday: int, nth: int) -> date:
    """L'n-esimo giorno della settimana del mese; nth=-1 è l'ultimo."""
    if nth == -1:
        last = date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)
        return last - timedelta(days=(last.weekday() - weekday) % 7)
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (nth - 1))


def series_dates(start: date, frequency: str, count: int | None = None, until: date | None = None) -> list[date]:
    """Le date dopo `start`: ogni settimana, ogni due, o ogni mese nello stesso
    giorno della settimana. Il secondo venerdì resta il secondo venerdì; il
    quinto diventa l'ultimo, perché non tutti i mesi ce l'hanno."""
    limit = min(count or SERIES_LIMIT, SERIES_LIMIT)
    nth = (start.day - 1) // 7 + 1
    out: list[date] = []
    step = 1
    while len(out) < limit:
        if frequency == "monthly":
            month_index = start.month - 1 + step
            day = _nth_weekday(start.year + month_index // 12, month_index % 12 + 1,
                               start.weekday(), -1 if nth == 5 else nth)
        else:
            day = start + timedelta(weeks=step * (2 if frequency == "biweekly" else 1))
        if until and day > until:
            break
        out.append(day)
        step += 1
    return out


def _repeat_plan(src: Tournament, payload: RepeatIn, db: Session) -> tuple[list[date], list[date]]:
    """Le date da creare e quelle in cui la serie ha già un torneo."""
    dates = series_dates(src.starts_on, payload.frequency, payload.count, payload.until)
    taken: set[date] = set()
    if src.series_id:
        taken = set(db.scalars(select(Tournament.starts_on).where(
            Tournament.series_id == src.series_id, Tournament.status != TournamentStatus.CANCELLED,
        )).all())
    return [d for d in dates if d not in taken], [d for d in dates if d in taken]


@router.post("/{tournament_id}/repeat/preview", response_model=RepeatPreviewOut)
def preview_repeat(
    tournament_id: int,
    payload: RepeatIn,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> RepeatPreviewOut:
    """Le date che «Ripeti» creerebbe, per vederle prima di confermare."""
    src = load_owned_tournament(tournament_id, organizer, db)
    check_can_create(organizer, src.organization_id, db)
    new, taken = _repeat_plan(src, payload, db)
    return RepeatPreviewOut(dates=new, already_there=taken)


@router.post("/{tournament_id}/repeat", response_model=list[TournamentOut], status_code=201)
def repeat_tournament(
    tournament_id: int,
    payload: RepeatIn,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> list[TournamentOut]:
    """Ripete il torneo: ogni copia ha le stesse impostazioni, la sua data e
    nessun iscritto. Stanno tutte nella stessa serie, per modificarle insieme."""

    src = load_owned_tournament(tournament_id, organizer, db)
    check_can_create(organizer, src.organization_id, db)
    new_dates, _ = _repeat_plan(src, payload, db)
    if not new_dates:
        raise HTTPException(status_code=422, detail="Nessuna data nuova da creare")
    if src.series_id is None:
        series = TournamentSeries(name=src.name, frequency=payload.frequency,
                                  organizer_id=src.organizer_id, organization_id=src.organization_id)
        db.add(series)
        db.flush()
        src.series_id = series.id
    copies = [_copy_tournament(src, organizer, day, src.series_id) for day in new_dates]
    _add_copies(src, copies, db)
    db.commit()
    cache_invalidate("tournaments:")
    return [tournament_out(copy, 0, db) for copy in copies]


@router.post("/{tournament_id}/duplicate", response_model=TournamentOut, status_code=201)
def duplicate_tournament(
    tournament_id: int,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> TournamentOut:
    """Duplica un torneo (stesse impostazioni, data +7 giorni, senza iscritti né round).
    Utile per gli eventi ricorrenti (es. FNM ogni venerdì)."""
    src = load_owned_tournament(tournament_id, organizer, db)
    check_can_create(organizer, src.organization_id, db)
    copy = _copy_tournament(src, organizer, src.starts_on + timedelta(days=7))
    _add_copies(src, [copy], db)
    db.commit()
    db.refresh(copy)
    cache_invalidate("tournaments:")
    return tournament_out(copy, 0, db)


# ── Modelli di torneo ─────────────────────────────────────────
#
# "Duplica" copia il torneo della settimana scorsa; un modello serve a settembre,
# quando quello di giugno non si trova più e l'organizzatore ricompila a memoria
# venti campi. Dentro ci sono le impostazioni del modulo "Nuovo evento" meno la
# data — un modello non ne ha una — e meno tutto ciò che è di un torneo solo:
# iscritti, serie, identificativi esterni.
TEMPLATE_FIELDS = (
    "name", "format", "game", "event_type", "rules_enforcement_level", "best_of",
    "allow_intentional_draws", "team_size", "pod_size", "table_size", "points_win",
    "points_draw", "points_loss", "structure", "swiss_rounds",
    "top_cut_size", "start_time", "capacity", "entry_fee_cents", "currency",
    "location_id", "venue", "city", "is_online", "online_platform", "online_link",
    "decklist_required", "check_in_required", "self_check_in_enabled",
    "late_registration_enabled", "registration_mode", "invite_code_required",
    "pairings_public", "standings_public", "decklists_public", "round_timer_minutes",
    "pay_at_event", "pay_stripe", "pay_paypal", "email_notifications_enabled",
    "legal_validation_enabled", "sanction_id", "invites", "refund_policy", "description",
)


def _visible_templates(user: User, db: Session):
    """I modelli che un organizzatore può vedere: quelli dei negozi di cui fa
    parte, più i suoi — chi un negozio non ce l'ha ancora ha comunque i propri."""
    negozi = store_ids(user, db)
    condizione = TournamentTemplate.created_by_id == user.id
    if negozi:
        condizione = or_(condizione, TournamentTemplate.organization_id.in_(negozi))
    return select(TournamentTemplate).where(condizione).order_by(TournamentTemplate.name)


def _template_out(modello: TournamentTemplate) -> TournamentTemplateOut:
    try:
        impostazioni = json.loads(modello.payload or "{}")
    except ValueError:
        impostazioni = {}   # un modello illeggibile vale un modello vuoto, non un 500
    return TournamentTemplateOut(
        id=modello.id, name=modello.name, created_at=modello.created_at, payload=impostazioni
    )


@router.get("/templates", response_model=list[TournamentTemplateOut])
def list_tournament_templates(
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> list[TournamentTemplateOut]:
    """I modelli salvati, per riempire il modulo "Nuovo evento"."""
    return [_template_out(m) for m in db.scalars(_visible_templates(organizer, db)).all()]


@router.post("/templates", response_model=TournamentTemplateOut, status_code=201)
def save_tournament_template(
    payload: TournamentTemplateIn,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> TournamentTemplateOut:
    """Mette da parte le impostazioni di un torneo che esiste, col nome scelto."""
    src = load_owned_tournament(payload.from_tournament_id, organizer, db)
    impostazioni = {campo: getattr(src, campo) for campo in TEMPLATE_FIELDS}
    modello = TournamentTemplate(
        name=payload.name.strip(),
        payload=json.dumps(impostazioni, default=str),
        organization_id=src.organization_id,
        created_by_id=organizer.id,
    )
    db.add(modello)
    db.commit()
    db.refresh(modello)
    return _template_out(modello)


@router.delete("/templates/{template_id}", status_code=204)
def delete_tournament_template(
    template_id: int,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> Response:
    modello = db.scalar(_visible_templates(organizer, db).where(TournamentTemplate.id == template_id))
    if not modello:
        raise HTTPException(status_code=404, detail="Modello non trovato")
    db.delete(modello)
    db.commit()
    return Response(status_code=204)


SCHEDULE_LIMIT = 200


# Il campo di TournamentCreate che non va, detto come nel file.
SCHEDULE_FIELDS = {"name": "il nome (almeno 3 lettere)", "format": "il formato", "capacity": "i posti (almeno 2)",
                   "entry_fee_cents": "la quota", "start_time": "l'orario", "starts_on": "la data"}


@router.post("/import-schedule", response_model=ScheduleImportOut)
def import_schedule(
    payload: ScheduleImportIn,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> ScheduleImportOut:
    """Il calendario del negozio da un file, un torneo per riga: EventLink non lo
    esporta, così lo si porta qui da un foglio di calcolo. Ogni riga passa gli
    stessi controlli di «Nuovo evento». Una riga con lo stesso nome e la stessa
    data di un torneo del negozio non crea un doppione, quindi si può ricaricare
    lo stesso file. Con dry_run dice cosa creerebbe, senza toccare niente."""
    from pydantic import ValidationError

    check_can_create(organizer, own_store(organizer, db), db)
    check_location(payload.location_id, organizer, db)
    game = get_game("mtg")
    try:
        parsed = parse_schedule_csv(payload.csv_text, game.formats)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if len(parsed) > SCHEDULE_LIMIT:
        raise Problem(422, "Al massimo {n} righe per volta", n=SCHEDULE_LIMIT)

    # Senza negozio contano i propri: il negozio di default è di tutti.
    store_id = own_store(organizer, db)
    mine = Tournament.organization_id == store_id if store_id else Tournament.organizer_id == organizer.id
    existing = {(name.strip().lower(), day) for name, day in db.execute(
        select(Tournament.name, Tournament.starts_on).where(mine, Tournament.status != TournamentStatus.CANCELLED)
    ).all()}
    today = local_today()
    rows: list[ScheduleRowOut] = []
    planned: list[TournamentCreate] = []
    for item in parsed:
        row = ScheduleRowOut(
            line=item.line, name=item.name, starts_on=item.starts_on, start_time=item.start_time,
            format=item.format, entry_fee_cents=item.entry_fee_cents or 0,
            capacity=item.capacity or payload.capacity, outcome="new",
        )
        rows.append(row)
        if item.error:
            row.outcome, row.detail = "error", item.error
            continue
        if item.starts_on < today:
            row.outcome, row.detail = "error", "La data è già passata"
            continue
        key = (item.name.strip().lower(), item.starts_on)
        if key in existing:
            row.outcome, row.detail = "already", "Già in calendario"
            continue
        try:
            planned.append(TournamentCreate(
                name=item.name, format=item.format, game=game.code, event_type=item.event_type,
                rules_enforcement_level=item.rules_enforcement_level or "Regular",
                starts_on=item.starts_on, start_time=item.start_time, capacity=row.capacity,
                entry_fee_cents=row.entry_fee_cents, description=item.description,
                location_id=payload.location_id, venue="" if payload.location_id else payload.venue,
                city="" if payload.location_id else payload.city,
                status="published" if payload.publish else "draft",
                decklist_required=payload.decklist_required,
            ))
        except ValidationError as exc:
            field_name = str(exc.errors()[0]["loc"][0]) if exc.errors()[0]["loc"] else ""
            row.outcome, row.detail = "error", f"Controlla {SCHEDULE_FIELDS.get(field_name, field_name or 'la riga')}"
            continue
        existing.add(key)   # la stessa riga due volte nel file conta una

    if not payload.dry_run and planned:
        # Chi non ha ancora un negozio lo riceve qui, non con una prova.
        store_id = working_store(organizer, db)
        store = db.get(Organization, store_id) if store_id else None
        db.add_all([Tournament(**in_person_only(data.model_dump(), store), organizer_id=organizer.id,
                               organization_id=store_id) for data in planned])
        db.commit()
        cache_invalidate("tournaments:")
    return ScheduleImportOut(rows=rows, new=len(planned), skipped=len(rows) - len(planned))
