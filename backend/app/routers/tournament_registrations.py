"""
tournament_registrations.py — Chi gioca: iscrizioni, liste, squadre e pod.

Iscriversi e disiscriversi, il check-in, i pagamenti segnati a mano, il
walk-in, l'import da file, le domande all'iscrizione, le penalita, i codici
invito, le liste dei mazzi, le squadre e i pod di draft. Le rotte stanno
sotto /tournaments come le altre: qui cambia solo il file.
"""
import math
import re
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session, joinedload, selectinload

from backend.app.core.cache import cache_get, cache_invalidate, cache_set
from backend.app.core.clock import local_today
from backend.app.core.config import get_settings
from backend.app.core.limiter import INVITES_PER_HOUR, allow
from backend.app.core.problems import Problem
from backend.app.db import get_db
from backend.app.games import online_platform
from backend.app.models import (
    Decklist,
    DecklistRevision,
    DiscountCode,
    Organization,
    Pairing,
    Payment,
    PaymentStatus,
    Penalty,
    Registration,
    RegistrationAnswer,
    RegistrationField,
    RegistrationMode,
    Round,
    Team,
    Tournament,
    TournamentStatus,
    User,
    UserRole,
)
from backend.app.schemas import (
    BulkRegistrationsIn,
    BulkResultOut,
    ByesIn,
    DecklistCreate,
    DecklistOut,
    DiscountCodeIn,
    DiscountCodeOut,
    DropUnpaidOut,
    FixedTableIn,
    GameHandleIn,
    ImportIn,
    ImportOut,
    ImportRowOut,
    OrganizerRegistrationOut,
    PairingOut,
    PaymentOut,
    PenaltyCreate,
    PenaltyHistoryOut,
    PenaltyOut,
    PlayerCardOut,
    PodOut,
    PodSeatOut,
    PodsIn,
    PrizeIn,
    PublisherIdIn,
    RegistrationCreate,
    RegistrationFieldIn,
    RegistrationFieldOut,
    RegistrationOut,
    RenamedCardOut,
    TeamIn,
    TeamMemberOut,
    TeamOut,
    TeamSeatIn,
    TeamStandingOut,
    WalkInIn,
)
from backend.app.security import (
    create_reset_token,
    get_current_user,
    get_optional_user,
    require_organizer,
)
from backend.app.services.audit import write_audit
from backend.app.services.deck_check import finish_decklist, finish_later, read_deck
from backend.app.services.email import Sender, send_email
from backend.app.services.notifications import notify_registration_confirmed, notify_removed
from backend.app.services.pairings import (
    close_open_reports,
    decklists_locked,
    draw,
    eligible_registrations,
    team_matches,
)
from backend.app.services.payments import (
    PAGE_STILL_OPEN,
    PAYMENT_HOLD_MINUTES,
    UNPAID,
    amount_due,
    close_open_page,
    is_settled,
    payment_methods,
    start_checkout,
)
from backend.app.services.player_import import parse_players_csv
from backend.app.services.registrations import (
    cancel_before_start,
    delete_unpaid,
    fields_of,
    lock_seats,
    prior_penalties,
    promote_from_waitlist,
    release_hold,
    release_unpaid_holds,
    taken_seats,
)
from backend.app.services.standings import compute_team_standings
from backend.app.services.stores import active_suspension
from backend.app.services.tournament_access import (
    JUDGES,
    ensure_not_judge,
    ensure_tournament_live,
    load_owned_tournament,
    load_registration_for_tournament,
    load_tournament_for_staff,
    owns_tournament,
    staff_role,
    visible_tournament,
)
from backend.app.services.tournament_views import (
    organizer_registration_out,
    registration_out,
)

router = APIRouter(prefix="/tournaments", tags=["tournaments"])


IMPORT_LIMIT = 500


def _field_out(field: RegistrationField) -> RegistrationFieldOut:
    return RegistrationFieldOut(id=field.id, label=field.label, kind=field.kind,
                                options=field.option_list, required=field.required, position=field.position)


def _pods_of(tournament: Tournament, db: Session) -> list[PodOut]:
    regs = db.scalars(
        select(Registration).where(Registration.tournament_id == tournament.id, Registration.pod.is_not(None))
        .options(selectinload(Registration.player))
    ).all()
    pods: dict[int, list[PodSeatOut]] = {}
    for reg in regs:
        pods.setdefault(reg.pod, []).append(PodSeatOut(registration_id=reg.id, name=reg.player.display_name,
                                                       seat=reg.pod_seat or 0))
    return [PodOut(pod=pod, players=sorted(seats, key=lambda s: s.seat)) for pod, seats in sorted(pods.items())]


def _team_editable(tournament_id: int, organizer: User, db: Session) -> Tournament:
    tournament = load_owned_tournament(tournament_id, organizer, db)
    if (tournament.team_size or 1) < 2:
        raise HTTPException(status_code=409, detail="Il torneo non è a squadre")
    if tournament.status not in {TournamentStatus.DRAFT, TournamentStatus.PUBLISHED}:
        raise HTTPException(status_code=409, detail="Le squadre si compongono prima dell'inizio del torneo")
    return tournament


def _teams_of(tournament: Tournament, db: Session) -> list[TeamOut]:
    members: dict[int, list[TeamMemberOut]] = {}
    for reg in db.scalars(
        select(Registration).where(Registration.tournament_id == tournament.id, Registration.team_id.is_not(None))
        .options(selectinload(Registration.player))
    ):
        members.setdefault(reg.team_id, []).append(
            TeamMemberOut(registration_id=reg.id, name=reg.player.display_name, seat=reg.team_seat or 0))
    return [
        TeamOut(id=team.id, name=team.name, members=sorted(members.get(team.id, []), key=lambda m: m.seat),
                complete=len(members.get(team.id, [])) == tournament.team_size)
        for team in db.scalars(select(Team).where(Team.tournament_id == tournament.id).order_by(Team.name))
    ]


def answers_for(registration_ids: list[int], db: Session) -> dict[int, dict[int, str]]:
    out: dict[int, dict[int, str]] = {}
    if not registration_ids:
        return out
    for answer in db.scalars(
        select(RegistrationAnswer).where(RegistrationAnswer.registration_id.in_(registration_ids))
    ):
        out.setdefault(answer.registration_id, {})[answer.field_id] = answer.value
    return out


def check_game_handle(tournament: Tournament, handle: str) -> str:
    """Il nome in gioco, come lo vuole la piattaforma del torneo online."""
    platform = online_platform(tournament.game, tournament.online_platform)
    handle = handle.strip()
    if not platform:
        return handle
    if not handle:
        raise Problem(422, "Per giocare online serve il tuo {nome}.", nome=platform.handle_label)
    if platform.handle_pattern and not re.fullmatch(platform.handle_pattern, handle):
        raise Problem(422, "{nome} non valido: si scrive come {esempio}.",
                      nome=platform.handle_label, esempio=platform.handle_hint)
    return handle


def check_not_suspended(player: User, tournament: Tournament, db: Session, at_desk: bool = False) -> None:
    """Un giocatore sospeso dal negozio non si iscrive ai suoi eventi. Al banco
    l'organizzatore vede anche il motivo; il giocatore solo fino a quando."""
    suspension = active_suspension(player.id, tournament.organization_id, db)
    if not suspension:
        return
    until = {"data": f"{suspension.ends_on:%d/%m/%Y}"} if suspension.ends_on else {}
    if at_desk:
        raise Problem(
            409,
            "{nome} è sospeso dagli eventi del negozio fino al {data}: {motivo}" if until
            else "{nome} è sospeso dagli eventi del negozio: {motivo}",
            nome=player.display_name, motivo=suspension.reason, **until,
        )
    raise Problem(
        403,
        "Sei sospeso dagli eventi di questo negozio fino al {data}. Per chiarimenti rivolgiti al negozio." if until
        else "Sei sospeso dagli eventi di questo negozio. Per chiarimenti rivolgiti al negozio.",
        **until,
    )


def prior_penalty_counts(tournament_id: int, player_ids: list[int], db: Session) -> dict[int, int]:
    if not player_ids:
        return {}
    counts: dict[int, int] = {}
    for _, player_id in db.execute(prior_penalties(player_ids, tournament_id)).all():
        counts[player_id] = counts.get(player_id, 0) + 1
    return counts


def save_answers(registration_id: int, answers: dict[int, str], db: Session) -> None:
    for field_id, value in answers.items():
        db.add(RegistrationAnswer(registration_id=registration_id, field_id=field_id, value=value))


def validate_answers(
    tournament_id: int, raw: dict[int, str | bool], db: Session, enforce_required: bool = True
) -> dict[int, str]:
    """Controlla le risposte contro le domande del torneo e le rende testo.
    Al banco le obbligatorie si possono lasciare vuote: decide chi iscrive."""
    fields = {f.id: f for f in fields_of(tournament_id, db)}
    if set(raw) - set(fields):
        raise HTTPException(status_code=422, detail="Risposta a una domanda che il torneo non ha")
    answers: dict[int, str] = {}
    for field in fields.values():
        value = raw.get(field.id)
        if field.kind == "checkbox":
            text = "sì" if value is True or str(value).lower() in {"true", "sì", "si", "1"} else ""
        else:
            text = str(value).strip() if value not in (None, False) else ""
        if field.kind == "choice" and text and text not in field.option_list:
            raise Problem(422, "«{domanda}»: scegli una delle opzioni", domanda=field.label)
        if enforce_required and field.required and not text:
            raise Problem(422, "Rispondi a «{domanda}»", domanda=field.label)
        if text:
            answers[field.id] = text[:1000]
    return answers


@router.get("/{tournament_id}/fields", response_model=list[RegistrationFieldOut])
def list_fields(
    tournament_id: int, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db),
) -> list[RegistrationFieldOut]:
    """Le domande del torneo: pubbliche, servono al modulo d'iscrizione."""
    visible_tournament(tournament_id, user, db)
    return [_field_out(f) for f in fields_of(tournament_id, db)]


@router.put("/{tournament_id}/fields", response_model=list[RegistrationFieldOut])
def replace_fields(
    tournament_id: int,
    payload: list[RegistrationFieldIn],
    removed: list[int] = Query(default=[]),
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> list[RegistrationFieldOut]:
    """Le domande, tutte insieme e nell'ordine voluto. Quelle che mantengono il
    loro id tengono le risposte già date; quelle che mancano spariscono, con le
    loro risposte. Se delle risposte ci sono, la domanda va detta in `removed`:
    una pagina caricata a metà, o aperta prima che un collega ne aggiungesse una,
    le cancellava senza che nessuno le avesse tolte (17/12/2026)."""
    tournament = load_owned_tournament(tournament_id, organizer, db)
    existing = {f.id: f for f in fields_of(tournament.id, db)}
    kept: set[int] = set()
    for position, item in enumerate(payload):
        field = existing.get(item.id) if item.id else None
        if item.id and not field:
            raise Problem(404, "Domanda {n} non trovata", n=item.id)
        if field is None:
            field = RegistrationField(tournament_id=tournament.id)
            db.add(field)
        field.label, field.kind, field.required = item.label.strip(), item.kind, item.required
        field.options = "\n".join(item.options)
        field.position = position
        if item.id:
            kept.add(item.id)
    gone = existing.keys() - kept
    if db.scalar(select(RegistrationAnswer.id).where(
            RegistrationAnswer.field_id.in_(gone - set(removed)), RegistrationAnswer.value != "").limit(1)):
        db.rollback()
        raise HTTPException(status_code=409, detail=(
            "Le domande sono state cambiate da un'altra parte, e salvando così si perderebbero delle risposte "
            "già date: ricarica la pagina"))
    for field_id in gone:
        db.execute(delete(RegistrationAnswer).where(RegistrationAnswer.field_id == field_id))
        db.delete(existing[field_id])
    db.commit()
    cache_invalidate(f"registrations:{tournament.id}")
    return [_field_out(f) for f in fields_of(tournament.id, db)]


@router.put("/{tournament_id}/my-publisher-id", response_model=RegistrationOut)
def update_my_publisher_id(
    tournament_id: int,
    payload: PublisherIdIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RegistrationOut:
    """Il giocatore aggiunge o corregge il suo ID presso l'editore: anche a torneo
    concluso, perché è lì che arriva l'invito."""
    registration = db.scalar(select(Registration).where(
        Registration.tournament_id == tournament_id, Registration.player_id == user.id))
    if not registration or registration.tournament.status == TournamentStatus.CANCELLED:
        raise HTTPException(status_code=404, detail="Iscrizione non trovata")
    registration.wizards_account = payload.publisher_id.strip()
    db.commit()
    db.refresh(registration)
    cache_invalidate(f"registrations:{tournament_id}")
    return registration_out(registration)


@router.put("/{tournament_id}/my-handle", response_model=RegistrationOut)
def update_my_handle(
    tournament_id: int,
    payload: GameHandleIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RegistrationOut:
    """Il giocatore corregge il suo nome in gioco finché il torneo non è concluso."""
    registration = db.scalar(select(Registration).where(
        Registration.tournament_id == tournament_id, Registration.player_id == user.id))
    if not registration or not registration.tournament.is_online:
        raise HTTPException(status_code=404, detail="Iscrizione non trovata")
    if registration.tournament.status in {TournamentStatus.COMPLETED, TournamentStatus.CANCELLED}:
        raise HTTPException(status_code=409, detail="Il torneo è concluso")
    registration.game_handle = check_game_handle(registration.tournament, payload.game_handle)
    db.commit()
    db.refresh(registration)
    cache_invalidate(f"registrations:{tournament_id}")
    return registration_out(registration)


# ── Codici sconto ─────────────────────────────────────────────


def usable_discount_code(tournament: Tournament, codice: str, db: Session) -> DiscountCode | None:
    """Il codice scritto all'iscrizione, se è di questo torneo ed è ancora buono.

    Vuoto: nessuno sconto, e va bene così. Sbagliato: 422 e l'iscrizione non si
    fa — meglio dirlo subito che lasciar credere a uno sconto che non c'è.
    """
    codice = (codice or "").strip().upper()
    if not codice:
        return None
    code = db.scalar(
        select(DiscountCode).where(
            DiscountCode.tournament_id == tournament.id, DiscountCode.code == codice
        )
    )
    if not code:
        raise HTTPException(status_code=422, detail="Codice sconto non valido per questo torneo")
    if code.valid_until and code.valid_until < local_today():
        raise HTTPException(status_code=422, detail="Codice sconto scaduto")
    if code.max_uses and code.uses >= code.max_uses:
        raise HTTPException(status_code=422, detail="Codice sconto esaurito")
    return code


@router.get("/{tournament_id}/discount-codes", response_model=list[DiscountCodeOut])
def list_discount_codes(
    tournament_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DiscountCode]:
    """I codici del torneo, con quante volte sono stati usati. Solo staff: un
    elenco pubblico di codici sconto è uno sconto per tutti."""
    tournament = load_tournament_for_staff(tournament_id, user, db)
    return list(db.scalars(
        select(DiscountCode)
        .where(DiscountCode.tournament_id == tournament.id)
        .order_by(DiscountCode.code)
    ).all())


@router.post("/{tournament_id}/discount-codes", response_model=DiscountCodeOut, status_code=201)
def create_discount_code(
    tournament_id: int,
    payload: DiscountCodeIn,
    user: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> DiscountCode:
    tournament = load_owned_tournament(tournament_id, user, db)
    gia = db.scalar(
        select(DiscountCode).where(
            DiscountCode.tournament_id == tournament.id, DiscountCode.code == payload.code
        )
    )
    if gia:
        raise HTTPException(status_code=409, detail="Questo codice esiste già per il torneo")
    if payload.valid_until and payload.valid_until < local_today():
        raise HTTPException(status_code=422, detail="La scadenza del codice è già passata")
    code = DiscountCode(
        tournament_id=tournament.id, code=payload.code, percent_off=payload.percent_off,
        cents_off=payload.cents_off, max_uses=payload.max_uses, valid_until=payload.valid_until,
    )
    db.add(code)
    db.commit()
    db.refresh(code)
    write_audit(db, tournament.id, user.id, "discount_code_created", payload.code)
    db.commit()
    return code


@router.delete("/{tournament_id}/discount-codes/{code_id}", status_code=204)
def delete_discount_code(
    tournament_id: int,
    code_id: int,
    user: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> Response:
    """Toglie un codice dalla circolazione.

    Se non l'ha usato nessuno sparisce. Se qualcuno l'ha usato **resta**, chiuso:
    cancellarlo cambierebbe il conto di chi si è già iscritto con quello sconto,
    e quel conto è stato promesso. Chiuso vuol dire che non ne entrano altri.
    """
    tournament = load_owned_tournament(tournament_id, user, db)
    code = db.scalar(
        select(DiscountCode).where(
            DiscountCode.id == code_id, DiscountCode.tournament_id == tournament.id
        )
    )
    if not code:
        raise HTTPException(status_code=404, detail="Codice non trovato")
    if code.uses:
        code.max_uses = code.uses
        db.add(code)
        write_audit(db, tournament.id, user.id, "discount_code_closed", code.code)
    else:
        db.delete(code)
        write_audit(db, tournament.id, user.id, "discount_code_deleted", code.code)
    db.commit()
    return Response(status_code=204)


@router.post("/{tournament_id}/registrations", response_model=RegistrationOut, status_code=201)
def register_for_tournament(
    tournament_id: int,
    payload: RegistrationCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RegistrationOut:
    """Iscrive, se chi si iscrive paga o sceglie di pagare al banco.

    Al banco (o torneo gratuito, o lista d'attesa): iscritto subito. Online: il
    posto è tenuto per PAYMENT_HOLD_MINUTES e la risposta porta `checkout_url`;
    l'iscrizione vale quando il pagamento arriva, altrimenti sparisce. Prima,
    23/11/2026, si era iscritti comunque e il pagamento restava da fare altrove.

    È `def` e non `async def`, come l'annullamento qui sotto: le query e Stripe
    sono sincroni, e dentro una funzione async avrebbero fermato il server
    intero per tutta la loro durata — proprio quando un torneo atteso apre le
    iscrizioni e arrivano tutti insieme. Così gira su un thread suo.
    """
    tournament = db.get(Tournament, tournament_id)
    if not tournament or tournament.status not in {
        TournamentStatus.PUBLISHED,
        TournamentStatus.RUNNING,
    }:
        raise HTTPException(status_code=404, detail="Torneo non disponibile")
    if tournament.registration_mode != RegistrationMode.OPEN:
        raise HTTPException(status_code=409, detail="Le iscrizioni sono chiuse")
    if tournament.status == TournamentStatus.RUNNING and not tournament.late_registration_enabled:
        raise HTTPException(status_code=409, detail="Le iscrizioni a torneo iniziato sono chiuse")
    ensure_not_judge(tournament_id, user.id, db)
    # I posti tenuti a chi non ha pagato in tempo tornano liberi prima di contarli.
    release_unpaid_holds(db, tournament_id)
    # Dopo, perché quella fa commit e scioglierebbe il lock.
    lock_seats(tournament_id, db)
    is_full = taken_seats(tournament_id, db) >= tournament.capacity
    existing = db.scalar(
        select(Registration).where(
            Registration.tournament_id == tournament_id,
            Registration.player_id == user.id,
        )
    )
    if existing and existing.dropped and tournament.status == TournamentStatus.PUBLISHED:
        # Aveva annullato prima dell'inizio e ci ripensa: si può.
        reopened = _reopen_cancelled(existing, is_full, db)
        if reopened:
            return reopened
        existing = None
    if existing:
        raise HTTPException(status_code=409, detail="Sei già iscritto")
    check_not_suspended(user, tournament, db)
    answers = validate_answers(tournament.id, payload.answers, db)
    handle = check_game_handle(tournament, payload.game_handle) if tournament.is_online else ""
    # Il codice si controlla adesso: scaduto o esaurito deve far fallire
    # l'iscrizione, non comparire come sorpresa al momento di pagare.
    code = usable_discount_code(tournament, payload.discount_code, db)
    # Torneo pieno → lista d'attesa invece di rifiuto
    registration = Registration(
        tournament_id=tournament_id,
        player_id=user.id,
        wizards_account=payload.wizards_account,
        game_handle=handle,
        waitlisted=is_full,
        discount_code=code,
    )
    online = _chooses_online(tournament, registration, payload.payment_method, is_full)
    if online:
        registration.payment_due_by = datetime.now(UTC) + timedelta(minutes=PAYMENT_HOLD_MINUTES)
    db.add(registration)
    db.flush()
    if code:
        # Il conto lo fa il database: vedi release_hold.
        db.execute(update(DiscountCode).where(DiscountCode.id == code.id)
                   .values(uses=DiscountCode.uses + 1))
    save_answers(registration.id, answers, db)
    checkout_url = ""
    if online:
        # `start_checkout` scrive l'iscrizione prima di chiamare Stripe o PayPal: così,
        # mentre rispondono, gli altri si iscrivono. Se rifiutano, l'iscrizione si toglie.
        registration_id = registration.id
        try:
            checkout_url = start_checkout(registration, online, db).checkout_url
        except Exception:
            db.rollback()
            held = db.get(Registration, registration_id)
            if held:
                delete_unpaid(held, db)
            raise
    db.commit()
    db.refresh(registration)
    cache_invalidate("tournaments:")               # il count cambia
    cache_invalidate(f"registrations:{tournament_id}")  # lista iscritti cambia
    if not online:
        # Chi paga online riceve la conferma quando il pagamento arriva.
        notify_registration_confirmed(registration)
    out = registration_out(registration)
    out.checkout_url = checkout_url
    return out


def _reopen_cancelled(registration: Registration, is_full: bool, db: Session) -> RegistrationOut | None:
    """Chi aveva annullato prima dell'inizio si iscrive di nuovo.

    Niente pagato: la vecchia riga si toglie e l'iscrizione riparte da capo,
    con il modulo di adesso (None). Pagato e non rimborsato: torna iscritto
    così com'era, la quota l'ha già data. Rimborsato o in rimborso: quella riga
    è l'unica traccia dei soldi, e la decide l'organizzatore.
    """
    payment = registration.payment
    if not payment or payment.status in (PaymentStatus.PENDING, PaymentStatus.FAILED):
        release_hold(registration, db)
        db.flush()
        return None
    if payment.status != PaymentStatus.PAID:
        raise HTTPException(
            status_code=409,
            detail="Hai annullato un'iscrizione pagata e il rimborso è registrato: "
                   "per iscriverti di nuovo chiedi all'organizzatore",
        )
    registration.dropped = False
    registration.waitlisted = is_full
    db.commit()
    db.refresh(registration)
    cache_invalidate("tournaments:")
    cache_invalidate(f"registrations:{registration.tournament_id}")
    cache_invalidate(f"my-reg:{registration.tournament_id}:{registration.player_id}")
    return registration_out(registration)


def _chooses_online(tournament: Tournament, registration: Registration, method: str | None, waitlisted: bool) -> str:
    """Il fornitore online scelto ("stripe"/"paypal"), o "" se è iscritto subito.

    Si paga solo una quota vera e solo da iscritti: gratis, tutto scontato o in
    lista d'attesa non c'è niente da scegliere. Senza scelta vale il banco, dove
    il torneo lo accetta; un torneo solo online vuole la scelta.
    """
    if waitlisted or amount_due(registration, tournament) <= 0:
        return ""
    available = payment_methods(tournament)
    if method is None and "at_event" in available:
        method = "at_event"
    if method not in available:
        raise HTTPException(
            status_code=422,
            detail="Scegli come pagare la quota" if available
            else "Questo torneo non ha un modo per pagare la quota: contatta l'organizzatore",
        )
    return "" if method == "at_event" else method


@router.get("/{tournament_id}/registrations", response_model=list[OrganizerRegistrationOut])
def list_registrations(
    tournament_id: int,
    page: int = 1,
    page_size: int = 100,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> list[OrganizerRegistrationOut]:
    """Lista iscritti con paginazione (default 100/pagina).
    Usa ?page=2 per la pagina successiva, ?page_size=50 per ridurre il carico.
    """
    tournament = db.get(Tournament, tournament_id)
    if not tournament or not owns_tournament(tournament, organizer, db):
        raise HTTPException(status_code=404, detail="Torneo non trovato")

    page = max(1, page)
    page_size = max(1, min(page_size, 200))   # max 200/pagina
    offset = (page - 1) * page_size

    cache_key = f"registrations:{tournament_id}:p{page}:s{page_size}"
    cached = cache_get(cache_key)
    if cached is not None:
        return cached

    registrations = db.scalars(
        select(Registration)
        .where(Registration.tournament_id == tournament_id)
        .order_by(Registration.id)
        .offset(offset)
        .limit(page_size)
        .options(
            selectinload(Registration.player),
            selectinload(Registration.decklists),
            selectinload(Registration.payment),
            selectinload(Registration.decklist_revisions),  # conta revisioni senza N+1
        )
    ).all()
    from backend.app.routers.tags import tag_store_id, tags_for_users

    player_tags = tags_for_users(
        [r.player_id for r in registrations], tag_store_id(organizer, db), db
    )
    answers = answers_for([item.id for item in registrations], db)
    prior = prior_penalty_counts(tournament_id, [item.player_id for item in registrations], db)
    result = [organizer_registration_out(item, player_tags, answers, prior) for item in registrations]
    cache_set(cache_key, result, ttl=8.0)
    return result


@router.get("/{tournament_id}/my-registration", response_model=RegistrationOut)
def my_registration(
    tournament_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RegistrationOut:
    cache_key = f"my-reg:{tournament_id}:{user.id}"
    cached = cache_get(cache_key)
    if cached is not None:
        return cached
    # joinedload per query singola: 1 query con JOIN invece di 3+1 selectinload
    registration = db.scalar(
        select(Registration)
        .where(Registration.tournament_id == tournament_id, Registration.player_id == user.id)
        .options(
            joinedload(Registration.player),
            joinedload(Registration.decklists),
            joinedload(Registration.payment),
        )
    )
    if not registration:
        raise HTTPException(status_code=404, detail="Iscrizione non trovata")
    result = registration_out(registration)
    cache_set(cache_key, result, ttl=10.0)
    return result


@router.patch("/{tournament_id}/self-check-in", response_model=RegistrationOut)
def self_check_in(
    tournament_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RegistrationOut:
    registration = db.scalar(
        select(Registration)
        .where(Registration.tournament_id == tournament_id, Registration.player_id == user.id)
        .options(
            joinedload(Registration.player),
            joinedload(Registration.decklists),
            joinedload(Registration.payment),
            joinedload(Registration.tournament),
        )
    )
    if not registration:
        raise HTTPException(status_code=404, detail="Iscrizione non trovata")
    if not registration.tournament.self_check_in_enabled:
        raise HTTPException(status_code=409, detail="Il check-in da soli è spento")
    if registration.tournament.status not in {TournamentStatus.PUBLISHED, TournamentStatus.RUNNING}:
        raise HTTPException(status_code=409, detail="Il check-in è chiuso")
    registration.checked_in = True
    db.commit()
    db.refresh(registration)
    return registration_out(registration)


@router.post("/{tournament_id}/my-registration/drop", response_model=RegistrationOut)
def self_drop(
    tournament_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RegistrationOut:
    """Il giocatore si ritira da solo dal torneo (tra un round e l'altro)."""
    registration = db.scalar(
        select(Registration)
        .where(Registration.tournament_id == tournament_id, Registration.player_id == user.id)
        .options(
            joinedload(Registration.player),
            joinedload(Registration.decklists),
            joinedload(Registration.payment),
            joinedload(Registration.tournament),
        )
    )
    if not registration:
        raise HTTPException(status_code=404, detail="Iscrizione non trovata")
    if registration.dropped:
        raise HTTPException(status_code=409, detail="Ti sei già ritirato")
    tournament = registration.tournament
    if tournament.status in {TournamentStatus.COMPLETED, TournamentStatus.CANCELLED}:
        raise HTTPException(status_code=409, detail="Il torneo è chiuso")
    # Drop consentito solo tra i round: blocca se ha una partita in corso senza risultato
    open_pairing = db.scalar(
        select(Pairing)
        .join(Round)
        .where(
            Round.tournament_id == tournament_id,
            Round.number == select(func.max(Round.number))
                .where(Round.tournament_id == tournament_id)
                .scalar_subquery(),
            Pairing.result == "",
            (Pairing.player_a_registration_id == registration.id)
            | (Pairing.player_b_registration_id == registration.id),
        )
    )
    if open_pairing:
        raise HTTPException(
            status_code=409,
            detail="Completa o fai refertare la partita in corso prima di ritirarti",
        )
    was_waitlisted = registration.waitlisted
    registration.dropped = True
    db.commit()
    db.refresh(registration)
    cache_invalidate(f"registrations:{tournament_id}")
    cache_invalidate(f"my-reg:{tournament_id}:{user.id}")
    # Il drop di un iscritto attivo libera un posto per la waitlist
    if not was_waitlisted:
        promote_from_waitlist(tournament, db)
    return registration_out(registration)


@router.post("/{tournament_id}/my-registration/cancel")
def cancel_registration(
    tournament_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Il giocatore annulla l'iscrizione PRIMA dell'inizio.

    Se aveva pagato e mancano più di 24 ore all'inizio, il rimborso lo chiede:
    online lo fa partire subito da Stripe o PayPal (`refunded`); al banco, sul
    PayPal del negozio o se il fornitore rifiuta resta "Rimborso richiesto" e lo
    decide l'organizzatore (`refund_requested`). Prima si segnava "rimborsato"
    senza chiamare nessuno, e i soldi non tornavano (24/11/2026).
    """
    registration = db.scalar(
        select(Registration)
        .where(Registration.tournament_id == tournament_id, Registration.player_id == user.id)
        .options(joinedload(Registration.tournament), joinedload(Registration.payment))
    )
    if not registration:
        raise HTTPException(status_code=404, detail="Iscrizione non trovata")
    tournament = registration.tournament
    if tournament.status != TournamentStatus.PUBLISHED:
        raise HTTPException(status_code=409, detail="Annullabile solo prima dell'inizio del torneo")
    return cancel_before_start(registration, db)


@router.post("/{tournament_id}/my-registration/abandon-payment")
def abandon_payment(
    tournament_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    """Il giocatore ha annullato il pagamento online scelto all'iscrizione:
    non è iscritto, e il posto torna libero subito invece che fra mezz'ora.

    Non tocca chi paga al banco né chi ha già pagato. La pagina Stripe si
    chiude prima di togliere l'iscrizione: se Stripe dice di no (già pagata,
    per esempio), l'iscrizione resta e la decide la notifica del pagamento.
    """
    registration = db.scalar(
        select(Registration)
        .where(Registration.tournament_id == tournament_id, Registration.player_id == user.id)
        .options(joinedload(Registration.payment), joinedload(Registration.tournament))
    )
    if not registration or registration.payment_due_by is None:
        return {"released": False}   # paga al banco: il ritorno da un pagamento non lo tocca
    return {"released": delete_unpaid(registration, db)}


@router.get("/{tournament_id}/player-card/{registration_id}", response_model=PlayerCardOut)
def player_card(
    tournament_id: int,
    registration_id: int,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> PlayerCardOut:
    tournament = load_owned_tournament(tournament_id, organizer, db)
    registration = load_registration_for_tournament(tournament.id, registration_id, db)
    pairings = db.scalars(
        select(Pairing)
        .join(Round)
        .where(
            Round.tournament_id == tournament.id,
            (Pairing.player_a_registration_id == registration.id)
            | (Pairing.player_b_registration_id == registration.id),
        )
        .options(
            selectinload(Pairing.player_a).selectinload(Registration.player),
            selectinload(Pairing.player_b).selectinload(Registration.player),
        )
    ).all()
    penalties = db.scalars(
        select(Penalty).where(Penalty.tournament_id == tournament.id, Penalty.registration_id == registration.id)
    ).all()
    return PlayerCardOut(
        registration=registration_out(registration),
        payment=PaymentOut.model_validate(registration.payment) if registration.payment else None,
        decklist=DecklistOut.model_validate(registration.decklist) if registration.decklist else None,
        pairings=[
            PairingOut(
                id=pairing.id,
                table_number=pairing.table_number,
                player_a=pairing.player_a.player.display_name,
                player_a_registration_id=pairing.player_a_registration_id,
                player_b=pairing.player_b.player.display_name if pairing.player_b else None,
                player_b_registration_id=pairing.player_b_registration_id,
                result=pairing.result,
                match_wins_a=pairing.match_wins_a,
                match_wins_b=pairing.match_wins_b,
                draws=pairing.draws,
            )
            for pairing in pairings
        ],
        penalties=[PenaltyOut.model_validate(penalty) for penalty in penalties],
    )


def _close_match_against(tournament: Tournament, registration_id: int, round_id: int | None,
                         db: Session) -> None:
    """Un match loss (o una squalifica) chiude il match 2-0 per l'avversario.

    Un game loss no: quello è una partita, e il match si gioca lo stesso.
    Si tocca solo un tavolo ancora senza risultato: se il referto c'è già, lo
    si corregge dal tavolo, dove resta scritto chi l'ha cambiato.
    """
    stmt = (
        select(Pairing)
        .join(Round, Round.id == Pairing.round_id)
        .where(
            Round.tournament_id == tournament.id,
            or_(
                Pairing.player_a_registration_id == registration_id,
                Pairing.player_b_registration_id == registration_id,
            ),
        )
        .order_by(Round.number.desc())
    )
    if round_id:
        stmt = stmt.where(Pairing.round_id == round_id)
    pairing = db.scalars(stmt).first()
    if not pairing or not pairing.player_b_registration_id or pairing.result:
        return
    perde_a = pairing.player_a_registration_id == registration_id
    pairing.match_wins_a = 0 if perde_a else 2
    pairing.match_wins_b = 2 if perde_a else 0
    pairing.draws = 0
    pairing.result = "B" if perde_a else "A"
    close_open_reports(pairing.id, db)
    db.add(pairing)


@router.post("/{tournament_id}/penalties", response_model=PenaltyOut, status_code=201)
def create_penalty(
    tournament_id: int,
    payload: PenaltyCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Penalty:
    """Registra una penalità: organizzatore o staff. La sconfitta a tavolino e la
    squalifica chiudono il tavolo; chi è squalificato esce anche dal torneo, o al
    turno dopo veniva abbinato e poteva entrare in Top cut (16/12/2026)."""
    tournament = load_tournament_for_staff(tournament_id, user, db)
    registration = load_registration_for_tournament(tournament.id, payload.registration_id, db)
    # Un turno rifatto mentre il judge aveva la pagina aperta non c'è più.
    if payload.round_id is not None and payload.round_id not in {r.id for r in tournament.rounds}:
        raise HTTPException(status_code=404, detail="Round non trovato")
    penalty = Penalty(
        tournament_id=tournament.id,
        registration_id=payload.registration_id,
        judge_id=user.id,
        round_id=payload.round_id,
        kind=payload.kind,
        note=payload.note,
        is_private=payload.is_private,
    )
    db.add(penalty)
    if payload.kind in {"match_loss", "disqualification"}:
        _close_match_against(tournament, payload.registration_id, payload.round_id, db)
    disqualified = payload.kind == "disqualification" and not registration.dropped
    if disqualified:
        registration.dropped = True
        write_audit(db, tournament.id, user.id, "disqualification", registration.player.display_name)
    db.commit()
    if disqualified and not registration.waitlisted:
        promote_from_waitlist(tournament, db)   # prima dell'inizio il posto va a chi aspetta
    db.refresh(penalty)
    cache_invalidate("registrations:")   # "precedenti" nelle liste degli altri tornei
    for key in ("rounds", "standings", "my-pairings", "public-display", "my-reg"):
        cache_invalidate(f"{key}:{tournament.id}")
    return penalty


@router.get("/{tournament_id}/registrations/{registration_id}/penalty-history", response_model=list[PenaltyHistoryOut])
def penalty_history(
    tournament_id: int,
    registration_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[PenaltyHistoryOut]:
    """Le penalità del giocatore negli altri tornei, dalla più recente: le vede
    lo staff del torneo in cui gioca ora, per capire se è recidivo."""
    tournament = load_tournament_for_staff(tournament_id, user, db)
    registration = load_registration_for_tournament(tournament.id, registration_id, db)
    rows = db.execute(prior_penalties([registration.player_id], tournament.id)).all()
    out = []
    for penalty, _ in rows:
        other = db.get(Tournament, penalty.tournament_id)
        store = db.get(Organization, other.organization_id) if other and other.organization_id else None
        out.append(PenaltyHistoryOut(
            tournament_id=penalty.tournament_id, tournament_name=other.name if other else "—",
            starts_on=other.starts_on if other else penalty.created_at.date(),
            store_name=store.name if store else None,
            round_number=penalty.round.number if penalty.round else None,
            kind=penalty.kind, note=penalty.note or "",
            judge_name=penalty.judge.display_name if penalty.judge else None,
            created_at=penalty.created_at,
        ))
    return sorted(out, key=lambda p: p.created_at, reverse=True)


@router.get("/{tournament_id}/penalties", response_model=list[PenaltyOut])
def list_penalties(
    tournament_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Penalty]:
    # Un judge deve poter rileggere i warning che ha dato lui e quelli dei colleghi,
    # altrimenti non sa se il giocatore è recidivo.
    tournament = load_tournament_for_staff(tournament_id, user, db)
    return db.scalars(select(Penalty).where(Penalty.tournament_id == tournament.id)).all()


@router.patch("/{tournament_id}/registrations/{registration_id}/check-in", response_model=OrganizerRegistrationOut)
def set_check_in(
    tournament_id: int,
    registration_id: int,
    checked_in: bool,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> OrganizerRegistrationOut:
    tournament = load_owned_tournament(tournament_id, organizer, db)
    ensure_tournament_live(tournament)
    registration = load_registration_for_tournament(tournament_id, registration_id, db)
    registration.checked_in = checked_in
    db.commit()
    db.refresh(registration)
    return organizer_registration_out(registration)


@router.patch("/{tournament_id}/registrations/{registration_id}/drop", response_model=OrganizerRegistrationOut)
def set_drop(
    tournament_id: int,
    registration_id: int,
    dropped: bool,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> OrganizerRegistrationOut:
    tournament = load_owned_tournament(tournament_id, organizer, db)
    ensure_tournament_live(tournament)
    registration = load_registration_for_tournament(tournament_id, registration_id, db)
    changed = registration.dropped != dropped
    if changed and not dropped:
        ensure_not_judge(tournament_id, registration.player_id, db)
    registration.dropped = dropped
    db.commit()
    db.refresh(registration)
    cache_invalidate("tournaments:")
    cache_invalidate(f"registrations:{tournament_id}")
    cache_invalidate(f"my-reg:{tournament_id}:{registration.player_id}")
    if dropped and changed:
        notify_removed(tournament, [registration])
        if not registration.waitlisted:
            promote_from_waitlist(tournament, db)
    return organizer_registration_out(registration)


def _selected(tournament_id: int, ids: list[int], db: Session) -> list[Registration]:
    """Le iscrizioni scelte, solo quelle di questo torneo."""
    return list(db.scalars(
        select(Registration)
        .where(Registration.tournament_id == tournament_id, Registration.id.in_(ids))
        .options(joinedload(Registration.player), joinedload(Registration.payment))
    ).unique().all())


def _nome(registration: Registration) -> str:
    return registration.player.display_name if registration.player else f"#{registration.id}"


@router.post("/{tournament_id}/registrations/bulk-check-in", response_model=BulkResultOut)
def bulk_check_in(
    tournament_id: int,
    payload: BulkRegistrationsIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BulkResultOut:
    """Check-in di tutti quelli spuntati: al banco la fila non aspetta un clic
    per volta. Chi si è ritirato resta fuori."""
    tournament = load_tournament_for_staff(tournament_id, user, db)
    ensure_tournament_live(tournament)
    fatti, saltati = 0, []
    for registration in _selected(tournament.id, payload.registration_ids, db):
        if registration.dropped:
            saltati.append(f"{_nome(registration)} (ritirato)")
            continue
        if not registration.checked_in:
            registration.checked_in = True
            db.add(registration)
            fatti += 1
    db.commit()
    cache_invalidate(f"registrations:{tournament_id}")
    return BulkResultOut(done=fatti, skipped=saltati)


@router.post("/{tournament_id}/registrations/bulk-drop", response_model=BulkResultOut)
def bulk_drop(
    tournament_id: int,
    payload: BulkRegistrationsIn,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> BulkResultOut:
    """Toglie dal torneo quelli spuntati, ma solo se non hanno pagato.

    Chi ha pagato no: prima si rimborsa, altrimenti si toglie dal tabellone
    qualcuno che ha dei soldi dentro. L'iscrizione resta nello storico segnata
    come ritirata, come fa già l'annullamento del giocatore.
    """
    tournament = load_owned_tournament(tournament_id, organizer, db)
    ensure_tournament_live(tournament)
    removed, saltati = [], []
    for registration in _selected(tournament.id, payload.registration_ids, db):
        if registration.payment and registration.payment.status == PaymentStatus.PAID:
            saltati.append(f"{_nome(registration)} (ha pagato)")
            continue
        if not registration.dropped:
            registration.dropped = True
            db.add(registration)
            removed.append(registration)
    db.commit()
    cache_invalidate(f"registrations:{tournament_id}")
    cache_invalidate(f"my-reg:{tournament_id}:")
    cache_invalidate("tournaments:")
    if removed:
        notify_removed(tournament, removed)
        promote_from_waitlist(tournament, db)   # i posti liberati vanno a chi aspetta
    return BulkResultOut(done=len(removed), skipped=saltati)


@router.post("/{tournament_id}/drop-unpaid", response_model=DropUnpaidOut)
def drop_unpaid(
    tournament_id: int,
    dry_run: bool = True,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> DropUnpaidOut:
    """Prima dell'inizio, toglie chi occupa un posto senza aver pagato: i posti
    tornano liberi e salgono quelli in lista d'attesa. Con dry_run dice solo chi."""

    tournament = load_owned_tournament(tournament_id, organizer, db)
    if tournament.status not in {TournamentStatus.DRAFT, TournamentStatus.PUBLISHED}:
        raise HTTPException(status_code=409, detail="Solo prima dell'inizio del torneo")
    if not tournament.entry_fee_cents:
        raise HTTPException(status_code=409, detail="Il torneo è gratuito: non c'è niente da pagare")
    unpaid = [
        registration for registration in db.scalars(
            select(Registration).where(
                Registration.tournament_id == tournament.id,
                Registration.waitlisted.is_(False),
                Registration.dropped.is_(False),
            ).options(joinedload(Registration.player), joinedload(Registration.payment))
        ).unique().all()
        if not is_settled(registration, tournament)
    ]
    names = sorted(r.player.display_name for r in unpaid)
    if dry_run or not unpaid:
        return DropUnpaidOut(dropped=names)
    for registration in unpaid:
        registration.dropped = True
    write_audit(db, tournament.id, organizer.id, "unpaid_dropped", ", ".join(names)[:1000])
    db.commit()

    notify_removed(tournament, unpaid)
    promoted = promote_from_waitlist(tournament, db)
    cache_invalidate(f"registrations:{tournament.id}")
    cache_invalidate("tournaments:")
    return DropUnpaidOut(dropped=names, promoted=promoted)


@router.put("/{tournament_id}/registrations/{registration_id}/fixed-table", response_model=OrganizerRegistrationOut)
def set_fixed_table(
    tournament_id: int,
    registration_id: int,
    payload: FixedTableIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrganizerRegistrationOut:
    """Un tavolo fisso per chi ne ha bisogno (una sedia a rotelle, un tavolo
    vicino all'uscita): dal turno dopo i suoi match si giocano lì."""

    tournament = load_tournament_for_staff(tournament_id, user, db)
    ensure_tournament_live(tournament)
    registration = load_registration_for_tournament(tournament_id, registration_id, db)
    registration.fixed_table = payload.table
    write_audit(db, tournament.id, user.id, "fixed_table",
                 f"{registration.player.display_name}: " + (f"tavolo {payload.table}" if payload.table else "nessun tavolo fisso"))
    db.commit()
    cache_invalidate(f"registrations:{tournament.id}")
    return organizer_registration_out(load_registration_for_tournament(tournament_id, registration_id, db))


@router.get("/{tournament_id}/teams", response_model=list[TeamOut])
def list_teams(
    tournament_id: int, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db),
) -> list[TeamOut]:
    tournament = visible_tournament(tournament_id, user, db)
    return _teams_of(tournament, db)


@router.post("/{tournament_id}/teams", response_model=list[TeamOut], status_code=201)
def create_team(
    tournament_id: int, payload: TeamIn,
    organizer: User = Depends(require_organizer), db: Session = Depends(get_db),
) -> list[TeamOut]:
    tournament = _team_editable(tournament_id, organizer, db)
    db.add(Team(tournament_id=tournament.id, name=payload.name.strip()))
    db.commit()
    return _teams_of(tournament, db)


@router.delete("/{tournament_id}/teams/{team_id}", response_model=list[TeamOut])
def delete_team(
    tournament_id: int, team_id: int,
    organizer: User = Depends(require_organizer), db: Session = Depends(get_db),
) -> list[TeamOut]:
    tournament = _team_editable(tournament_id, organizer, db)
    team = db.get(Team, team_id)
    if not team or team.tournament_id != tournament.id:
        raise HTTPException(status_code=404, detail="Squadra non trovata")
    for reg in db.scalars(select(Registration).where(Registration.team_id == team.id)):
        reg.team_id = reg.team_seat = None
    db.delete(team)
    db.commit()
    return _teams_of(tournament, db)


@router.put("/{tournament_id}/teams/{team_id}/seats/{seat}", response_model=list[TeamOut])
def set_team_seat(
    tournament_id: int, team_id: int, seat: int, payload: TeamSeatIn,
    organizer: User = Depends(require_organizer), db: Session = Depends(get_db),
) -> list[TeamOut]:
    """Mette un iscritto a un posto della squadra (o lo libera). Chi era a quel
    posto torna senza squadra; chi è già in un'altra squadra non si sposta da solo."""

    tournament = _team_editable(tournament_id, organizer, db)
    team = db.get(Team, team_id)
    if not team or team.tournament_id != tournament.id:
        raise HTTPException(status_code=404, detail="Squadra non trovata")
    if not 1 <= seat <= tournament.team_size:
        raise HTTPException(status_code=422, detail="Posto non valido")
    for reg in db.scalars(select(Registration).where(Registration.team_id == team.id, Registration.team_seat == seat)):
        reg.team_id = reg.team_seat = None
    if payload.registration_id:
        registration = load_registration_for_tournament(tournament.id, payload.registration_id, db)
        if registration.team_id and registration.team_id != team.id:
            raise HTTPException(status_code=409, detail="È già in un'altra squadra")
        registration.team_id, registration.team_seat = team.id, seat
    db.commit()
    cache_invalidate(f"registrations:{tournament.id}")
    return _teams_of(tournament, db)


@router.get("/{tournament_id}/team-standings", response_model=list[TeamStandingOut])
def team_standings(
    tournament_id: int, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db),
) -> list[dict]:

    tournament = visible_tournament(tournament_id, user, db)
    if not tournament.standings_public and not (user and owns_tournament(tournament, user, db)):
        return []
    teams = {t.id: t.name for t in db.scalars(select(Team).where(Team.tournament_id == tournament.id))}
    return compute_team_standings(teams, team_matches(tournament.id, db))


@router.get("/{tournament_id}/pods", response_model=list[PodOut])
def list_pods(
    tournament_id: int, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db),
) -> list[PodOut]:
    """I pod con i posti: pubblici, si leggono al tavolo del draft."""
    tournament = visible_tournament(tournament_id, user, db)
    return _pods_of(tournament, db)


@router.post("/{tournament_id}/pods", response_model=list[PodOut])
def create_pods(
    tournament_id: int,
    payload: PodsIn,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> list[PodOut]:
    """Divide chi gioca in pod di draft il più possibile uguali (18 giocatori in
    pod da 8 fanno tre pod da 6) e assegna i posti a caso. Si rifanno finché il
    torneo non è iniziato."""

    tournament = load_owned_tournament(tournament_id, organizer, db)
    if tournament.status not in {TournamentStatus.DRAFT, TournamentStatus.PUBLISHED}:
        raise HTTPException(status_code=409, detail="I pod si fanno prima dell'inizio del torneo")
    players = eligible_registrations(tournament, db)
    if len(players) < 2:
        raise HTTPException(status_code=409, detail="Servono almeno due giocatori pronti a giocare")
    # Riproducibile: rifare i pod sullo stesso torneo dà lo stesso sorteggio.
    draw(tournament, len(players)).shuffle(players)
    count = math.ceil(len(players) / payload.pod_size)
    base, extra = divmod(len(players), count)
    for reg in db.scalars(select(Registration).where(Registration.tournament_id == tournament.id)):
        reg.pod = reg.pod_seat = None
    start = 0
    for pod in range(1, count + 1):
        size = base + (1 if pod <= extra else 0)
        for seat, reg in enumerate(players[start:start + size], start=1):
            reg.pod, reg.pod_seat = pod, seat
        start += size
    tournament.pod_size = payload.pod_size
    write_audit(db, tournament.id, organizer.id, "pods_created", f"{count} pod da {payload.pod_size} al massimo")
    db.commit()
    cache_invalidate(f"registrations:{tournament.id}")
    return _pods_of(tournament, db)


@router.delete("/{tournament_id}/pods", status_code=204)
def clear_pods(
    tournament_id: int,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> None:

    tournament = load_owned_tournament(tournament_id, organizer, db)
    if tournament.status not in {TournamentStatus.DRAFT, TournamentStatus.PUBLISHED}:
        raise HTTPException(status_code=409, detail="I pod si tolgono prima dell'inizio del torneo")
    for reg in db.scalars(select(Registration).where(Registration.tournament_id == tournament.id)):
        reg.pod = reg.pod_seat = None
    tournament.pod_size = 0
    db.commit()
    cache_invalidate(f"registrations:{tournament.id}")


@router.put("/{tournament_id}/registrations/{registration_id}/byes", response_model=OrganizerRegistrationOut)
def set_byes(
    tournament_id: int,
    registration_id: int,
    payload: ByesIn,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> OrganizerRegistrationOut:
    """Bye assegnati: si decidono prima dell'inizio, poi i turni sono già fatti."""

    tournament = load_owned_tournament(tournament_id, organizer, db)
    if tournament.status not in {TournamentStatus.DRAFT, TournamentStatus.PUBLISHED}:
        raise HTTPException(status_code=409, detail="I bye si assegnano prima dell'inizio del torneo")
    registration = load_registration_for_tournament(tournament_id, registration_id, db)
    if registration.byes != payload.byes:
        registration.byes = payload.byes
        write_audit(db, tournament.id, organizer.id, "byes_assigned",
                     f"{registration.player.display_name}: {payload.byes} bye")
        db.commit()
        cache_invalidate(f"registrations:{tournament.id}")
    return organizer_registration_out(load_registration_for_tournament(tournament_id, registration_id, db))


@router.put("/{tournament_id}/registrations/{registration_id}/prize", response_model=OrganizerRegistrationOut)
def set_prize(
    tournament_id: int,
    registration_id: int,
    payload: PrizeIn,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> OrganizerRegistrationOut:
    """Segna il premio consegnato, o lo annulla. Resta scritto nel registro chi
    l'ha dato e quando: a fine serata si ritrova se qualcuno è rimasto senza."""

    tournament = load_owned_tournament(tournament_id, organizer, db)
    registration = load_registration_for_tournament(tournament_id, registration_id, db)
    name = registration.player.display_name
    if payload.given:
        registration.prize_note = payload.note.strip()
        registration.prize_given_at = datetime.now(UTC)
        registration.prize_given_by_id = organizer.id
        write_audit(db, tournament.id, organizer.id, "prize_given",
                     f"{name}: {registration.prize_note or 'premio'}")
    elif registration.prize_given_at:
        write_audit(db, tournament.id, organizer.id, "prize_revoked",
                     f"{name}: {registration.prize_note or 'premio'}")
        registration.prize_note = ""
        registration.prize_given_at = None
        registration.prize_given_by_id = None
    db.commit()
    cache_invalidate(f"registrations:{tournament.id}")
    return organizer_registration_out(load_registration_for_tournament(tournament_id, registration_id, db))


@router.post("/{tournament_id}/registrations/{registration_id}/mark-paid", response_model=OrganizerRegistrationOut)
def mark_registration_paid(
    tournament_id: int,
    registration_id: int,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> OrganizerRegistrationOut:
    """Segna pagata un'iscrizione (contanti/al banco). Solo chi gestisce il
    torneo: judge e scorekeeper i pagamenti non li vedono."""
    tournament = load_owned_tournament(tournament_id, organizer, db)
    registration = load_registration_for_tournament(tournament_id, registration_id, db)
    payment = registration.payment or Payment(
        registration_id=registration.id,
        provider="cash",
        amount_cents=amount_due(registration, tournament),
        currency=tournament.currency,
    )
    if payment.status == PaymentStatus.REFUND_REQUESTED:
        raise HTTPException(status_code=409, detail="C'è un rimborso da decidere: prima rimborsa o rifiuta")
    if payment.status == PaymentStatus.REFUNDED:
        write_audit(
            db, tournament.id, organizer.id, "paid_after_refund",
            f"{registration.player.display_name}: {payment.amount_cents / 100:.2f} {payment.currency} rimborsati "
            f"({payment.provider} {payment.provider_payment_id}".rstrip() + "), poi pagato al banco",
        )
        _collect_at_the_desk(payment, registration, tournament)
    elif payment.status != PaymentStatus.PAID and payment.provider != "cash":
        # Aveva cominciato a pagare online: la pagina si chiude, o pagherebbe due volte.
        if not close_open_page(payment, db):
            raise HTTPException(status_code=409, detail=PAGE_STILL_OPEN)
        db.refresh(payment)
        if payment.status in UNPAID:
            _collect_at_the_desk(payment, registration, tournament)
    payment.status = PaymentStatus.PAID
    payment.paid_at = datetime.now(UTC)
    db.add(payment)
    db.commit()
    cache_invalidate(f"registrations:{tournament_id}")
    cache_invalidate(f"my-reg:{tournament_id}:{registration.player_id}")
    return organizer_registration_out(
        load_registration_for_tournament(tournament_id, registration_id, db)
    )


def _collect_at_the_desk(payment: Payment, registration: Registration, tournament: Tournament) -> None:
    """I soldi li prende il banco, e dell'incasso online non resta niente. La riga
    del pagamento è una sola per iscrizione: con i riferimenti di prima, il
    prossimo rimborso partirebbe verso un incasso già restituito, o mai avvenuto."""
    payment.provider = "cash"
    payment.amount_cents = amount_due(registration, tournament)
    payment.currency = tournament.currency
    payment.provider_checkout_id = payment.provider_payment_id = payment.checkout_url = ""
    payment.payee = payment.refund_reason = ""
    payment.refund_requested_at = None


def _invite_to_set_a_password(player: User, tournament: Tournament) -> None:
    """Il conto è nato al banco, senza che il giocatore lo sapesse.

    Finora restava senza password e quindi inaccessibile: chi si era iscritto
    di persona non riusciva più a entrare, e non capiva perché. Si manda lo
    stesso link del reset, che vale mezz'ora, e da lì si sceglie la password.
    """
    settings = get_settings()
    link = f"{str(settings.frontend_url).rstrip('/')}/reset-password.html?token={create_reset_token(player)}"
    send_email(
        player.email,
        f"Mull2Five — Il tuo account per {tournament.name}",
        f"Ciao {player.display_name},\n\n"
        f'ti abbiamo iscritto a "{tournament.name}" e ti abbiamo aperto un account.\n'
        f"Scegli la tua password da qui (il link vale 30 minuti):\n{link}\n\n"
        'Se il link è scaduto, usa "Password dimenticata" dalla pagina di accesso.',
        sender=Sender.ACCOUNT,
    )


@router.post("/{tournament_id}/walk-in", response_model=OrganizerRegistrationOut, status_code=201)
def add_walk_in(
    tournament_id: int,
    payload: WalkInIn,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> OrganizerRegistrationOut:
    """Iscrive al banco un giocatore presente. Crea l'account se non esiste
    (il giocatore potrà poi impostare la password via 'password dimenticata')."""
    tournament = load_owned_tournament(tournament_id, organizer, db)
    if tournament.status in {TournamentStatus.COMPLETED, TournamentStatus.CANCELLED}:
        raise HTTPException(status_code=409, detail="Un torneo chiuso non accetta iscrizioni")
    email = payload.email.lower() if payload.email else None
    player = db.scalar(select(User).where(User.email == email)) if email else None
    if not player:
        if email and get_settings().smtp_host and not organizer.email_confirmed:
            raise HTTPException(status_code=409, detail="Per invitare per email conferma prima la tua, dal tuo "
                                                        "account: intanto iscrivi senza email")
        if email and not allow(f"{INVITES_PER_HOUR}/hour", "invites", str(organizer.id)):
            raise Problem(429, "Hai già invitato {n} persone nell'ultima ora: iscrivi le altre senza email, "
                               "o riprova più tardi", n=INVITES_PER_HOUR)
        # Senza email è un ospite: un indirizzo finto (.invalid) che nessuno usa
        # per entrare e a cui non parte nessuna email.
        from uuid import uuid4

        player = User(
            email=email or f"guest-{uuid4().hex}@guests.mull2five.invalid",
            display_name=payload.display_name,
            role=UserRole.PLAYER,
            password_hash=None,
            is_active=True,
            is_guest=not email,
        )
        db.add(player)
        db.flush()
        if email:
            _invite_to_set_a_password(player, tournament)
    existing = db.scalar(
        select(Registration).where(
            Registration.tournament_id == tournament_id,
            Registration.player_id == player.id,
        )
    )
    if existing:
        raise HTTPException(
            status_code=409,
            detail="Il giocatore aveva annullato: nell'elenco degli iscritti premi «Reintegra»"
            if existing.dropped else "Il giocatore è già iscritto",
        )
    ensure_not_judge(tournament_id, player.id, db)
    check_not_suspended(player, tournament, db, at_desk=True)
    answers = validate_answers(tournament.id, payload.answers, db, enforce_required=False)
    lock_seats(tournament_id, db)
    is_full = taken_seats(tournament_id, db) >= tournament.capacity
    registration = Registration(
        tournament_id=tournament_id,
        player_id=player.id,
        wizards_account=payload.wizards_account,
        waitlisted=is_full,
    )
    db.add(registration)
    db.flush()
    save_answers(registration.id, answers, db)
    if payload.mark_paid and not is_full:
        db.add(Payment(
            registration_id=registration.id,
            provider="cash",
            status=PaymentStatus.PAID,
            amount_cents=amount_due(registration, tournament),
            currency=tournament.currency,
            paid_at=datetime.now(UTC),
        ))
    db.commit()
    cache_invalidate(f"registrations:{tournament_id}")
    cache_invalidate("tournaments:")
    if not player.is_guest:
        notify_registration_confirmed(registration)   # iscritto da altri: deve saperlo
    return organizer_registration_out(
        load_registration_for_tournament(tournament_id, registration.id, db)
    )


@router.post("/{tournament_id}/import", response_model=ImportOut)
def import_registrations(
    tournament_id: int,
    payload: ImportIn,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> ImportOut:
    """Iscrive una lista di giocatori da un file: preiscrizioni raccolte altrove,
    un torneo spostato da un'altra piattaforma. Valgono le regole del banco: chi
    non ha un account lo riceve, chi è sospeso resta fuori, oltre la capienza si
    va in lista d'attesa. Con dry_run dice cosa succederebbe, riga per riga,
    senza toccare niente."""
    from email_validator import EmailNotValidError, validate_email

    tournament = load_owned_tournament(tournament_id, organizer, db)
    if tournament.status in {TournamentStatus.COMPLETED, TournamentStatus.CANCELLED}:
        raise HTTPException(status_code=409, detail="Un torneo chiuso non accetta iscrizioni")
    try:
        players = parse_players_csv(payload.csv_text)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if len(players) > IMPORT_LIMIT:
        raise Problem(422, "Al massimo {n} righe per volta", n=IMPORT_LIMIT)

    lock_seats(tournament.id, db)
    active = taken_seats(tournament.id, db)
    already = set(db.scalars(
        select(User.email).join(Registration, Registration.player_id == User.id)
        .where(Registration.tournament_id == tournament.id)
    ).all())
    rows: list[ImportRowOut] = []
    for item in players:
        email = item.email.strip().lower()
        row = ImportRowOut(line=item.line, email=email, name=(item.name or email.split("@")[0])[:160],
                           outcome="added")
        rows.append(row)
        if not email:
            row.outcome, row.detail = "error", "Manca l'email"
            continue
        try:
            validate_email(email, check_deliverability=False)
        except EmailNotValidError:
            row.outcome, row.detail = "error", "Email non valida"
            continue
        if email in already:
            row.outcome, row.detail = "already", "Già iscritto"
            continue
        already.add(email)   # la stessa email due volte nel file conta una
        player = db.scalar(select(User).where(User.email == email))
        if player and active_suspension(player.id, tournament.organization_id, db):
            row.outcome, row.detail = "error", "Sospeso dagli eventi del negozio"
            continue
        if player and staff_role(tournament.id, player.id, db) in JUDGES:
            row.outcome, row.detail = "error", "Arbitra questo torneo"
            continue
        waitlisted = active >= tournament.capacity
        if waitlisted:
            row.outcome = "waitlisted"
        else:
            active += 1
        if payload.dry_run:
            continue
        if not player:
            player = User(email=email, display_name=row.name, role=UserRole.PLAYER,
                          password_hash=None, is_active=True)
            db.add(player)
            db.flush()
        registration = Registration(tournament_id=tournament.id, player_id=player.id,
                                    wizards_account=item.publisher_id[:80], waitlisted=waitlisted)
        db.add(registration)
        db.flush()
        if (payload.mark_paid or item.paid) and not waitlisted:
            db.add(Payment(registration_id=registration.id, provider="cash", status=PaymentStatus.PAID,
                           amount_cents=amount_due(registration, tournament), currency=tournament.currency,
                           paid_at=datetime.now(UTC)))

    added = sum(r.outcome == "added" for r in rows)
    waiting = sum(r.outcome == "waitlisted" for r in rows)
    if not payload.dry_run and (added or waiting):
        write_audit(db, tournament.id, organizer.id, "registrations_imported",
                     f"{added} iscritti, {waiting} in lista d'attesa, {len(rows) - added - waiting} saltati")
        db.commit()
        cache_invalidate(f"registrations:{tournament.id}")
        cache_invalidate("tournaments:")
    return ImportOut(rows=rows, added=added, waitlisted=waiting, skipped=len(rows) - added - waiting)


@router.get("/{tournament_id}/decklist", response_model=DecklistOut)
def my_decklist(
    tournament_id: int,
    format: str = "",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Decklist:
    """La lista che il giocatore ha inviato per questo torneo. Senza questa non
    poteva né rileggerla né correggerla: il client aveva solo lo stato."""
    registration = db.scalar(
        select(Registration)
        .where(Registration.tournament_id == tournament_id, Registration.player_id == user.id)
        .options(selectinload(Registration.decklists))
    )
    if not registration:
        raise HTTPException(status_code=404, detail="Iscrizione non trovata")
    decklist = registration.decklist_for(format)
    if not decklist:
        raise HTTPException(status_code=404, detail="Nessuna lista inviata")
    return decklist


def _store_decklist(
    registration: Registration, tournament: Tournament, payload: DecklistCreate, editor: User, db: Session,
) -> DecklistOut:
    """Salva una lista, mandata dal giocatore o caricata dallo staff. Le carte
    prendono il nome inglese; nello storico resta la lista com'era scritta."""
    registration_id, editor_id = registration.id, editor.id
    deck_format, game = payload.format or tournament.format, tournament.game
    legality = tournament.legal_validation_enabled
    db.commit()      # la connessione non aspetta Scryfall: vedi services/deck_check.py
    check = read_deck(payload.raw_text, deck_format, game, legality)
    registration = db.scalar(select(Registration).where(Registration.id == registration_id))
    if not registration:     # tolta mentre si controllavano le carte
        raise HTTPException(status_code=404, detail="Iscrizione non trovata")
    # Senza nome (l'app di prima) resta quello che c'era.
    registration.archetype = payload.archetype.strip() or registration.archetype
    fmt = (payload.format or "").strip()
    decklist = registration.decklist_for(fmt) or Decklist(
        registration_id=registration.id, format=fmt, raw_text=""
    )
    decklist.raw_text = check.raw_text
    decklist.main_count = check.main_count
    decklist.side_count = check.side_count
    decklist.status = check.status
    decklist.validation_errors = "\n".join(check.errors)
    decklist.names_pending = check.pending
    db.add(registration)
    db.add(decklist)
    db.add(DecklistRevision(
        registration_id=registration.id, edited_by_id=editor_id, raw_text=payload.raw_text,
        main_count=check.main_count, side_count=check.side_count,
        status=check.status, validation_errors="\n".join(check.errors),
    ))
    db.commit()
    db.refresh(decklist)
    # Chi ha appena mandato la lista e ricarica la pagina del torneo la deve
    # vedere; l'organizzatore pure, negli iscritti.
    cache_invalidate(f"my-reg:{tournament.id}:{registration.player_id}")
    cache_invalidate(f"registrations:{tournament.id}")
    saved = DecklistOut.model_validate(decklist)
    saved.renamed = [RenamedCardOut.model_validate(card) for card in check.renamed]
    if not check.finished:
        finish_later(finish_decklist, decklist.id, decklist.raw_text)
    return saved


@router.post("/{tournament_id}/decklist", response_model=DecklistOut)
def submit_decklist(
    tournament_id: int,
    payload: DecklistCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DecklistOut:
    registration = db.scalar(
        select(Registration)
        .where(Registration.tournament_id == tournament_id, Registration.player_id == user.id)
        .options(selectinload(Registration.tournament), selectinload(Registration.decklists))
    )
    if not registration:
        raise HTTPException(status_code=404, detail="Iscrizione non trovata")
    if decklists_locked(registration.tournament):
        raise HTTPException(status_code=409, detail="Le liste sono chiuse: chiedi all'organizzatore di riaprirle")
    return _store_decklist(registration, registration.tournament, payload, user, db)


@router.post("/{tournament_id}/registrations/{registration_id}/decklist", response_model=DecklistOut)
def submit_decklist_for_registration(
    tournament_id: int,
    registration_id: int,
    payload: DecklistCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DecklistOut:
    """L'organizzatore/staff carica la decklist per conto di un iscritto (deck check
    al banco). Non soggetto al lock delle liste, a differenza dell'invio del giocatore.

    A torneo chiuso si aggiunge solo una lista che manca, per l'archivio: quelle
    consegnate sono il verbale, e per cambiarle si riapre il torneo."""
    tournament = load_tournament_for_staff(tournament_id, user, db)
    registration = load_registration_for_tournament(tournament_id, registration_id, db)
    if registration.decklist_for((payload.format or "").strip()):
        ensure_tournament_live(tournament)
    return _store_decklist(registration, tournament, payload, user, db)


@router.put("/{tournament_id}/registrations/{registration_id}/publisher-id", response_model=RegistrationOut)
def set_publisher_id(
    tournament_id: int,
    registration_id: int,
    payload: PublisherIdIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RegistrationOut:
    """Lo staff completa l'ID di chi l'ha dato a voce al banco."""
    tournament = load_tournament_for_staff(tournament_id, user, db)
    registration = load_registration_for_tournament(tournament.id, registration_id, db)
    registration.wizards_account = payload.publisher_id.strip()
    db.commit()
    db.refresh(registration)
    cache_invalidate(f"registrations:{tournament_id}")
    return registration_out(registration)
