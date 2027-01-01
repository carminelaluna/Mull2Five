"""
tournament_registrations.py — Chi gioca: iscriversi, e l'elenco di chi organizza.

L'iscrizione, le domande, i codici sconto, e quello che chi organizza fa su un
iscritto: check-in, ritiro, tavolo fisso, bye, premi. Il resto sta accanto, sempre
sotto /tournaments: la propria iscrizione in my_registration.py, il banco e
l'importazione in tournament_desk.py, poi tournament_decklists.py,
tournament_teams.py e tournament_penalties.py. I controlli comuni a chi si iscrive
da solo e al banco stanno in services/signup_checks.py.
"""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, joinedload, selectinload

from backend.app.core.cache import cache_get, cache_invalidate, cache_set
from backend.app.core.clock import local_today
from backend.app.core.problems import Problem
from backend.app.db import get_db
from backend.app.models import (
    DeckCheck,
    DiscountCode,
    Pairing,
    PaymentStatus,
    Penalty,
    Registration,
    RegistrationAnswer,
    RegistrationField,
    RegistrationMode,
    Round,
    Tournament,
    TournamentStatus,
    TournamentStructure,
    User,
)
from backend.app.schemas import (
    BulkRegistrationsIn,
    BulkResultOut,
    ByesIn,
    DecklistOut,
    DiscountCodeIn,
    DiscountCodeOut,
    DropUnpaidOut,
    FixedTableIn,
    OrganizerRegistrationOut,
    PairingOut,
    PaymentOut,
    PenaltyOut,
    PlayerCardOut,
    PrizeIn,
    PublisherIdIn,
    RegistrationCreate,
    RegistrationFieldIn,
    RegistrationFieldOut,
    RegistrationOut,
)
from backend.app.security import (
    get_current_user,
    get_optional_user,
    require_organizer,
)
from backend.app.services import store_channels
from backend.app.services.audit import write_audit
from backend.app.services.entry_options import choose_option
from backend.app.services.notifications import notify_registration_confirmed, notify_removed
from backend.app.services.pairings import seats_out, with_players
from backend.app.services.payments import (
    PAYMENT_HOLD_MINUTES,
    amount_due,
    is_settled,
    payment_methods,
    start_checkout,
)
from backend.app.services.registrations import (
    delete_unpaid,
    fields_of,
    lock_seats,
    money_moved,
    promote_from_waitlist,
    release_hold,
    release_unpaid_holds,
    taken_seats,
)
from backend.app.services.signup_checks import (
    answers_for,
    check_game_handle,
    check_not_suspended,
    prior_penalty_counts,
    save_answers,
    validate_answers,
)
from backend.app.services.tournament_access import (
    ensure_not_judge,
    ensure_tournament_live,
    load_owned_tournament,
    load_registration_for_tournament,
    load_tournament_for_staff,
    owns_tournament,
    visible_tournament,
)
from backend.app.services.tournament_views import (
    organizer_registration_out,
    registration_out,
)

router = APIRouter(prefix="/tournaments", tags=["tournaments"])


def _field_out(field: RegistrationField) -> RegistrationFieldOut:
    return RegistrationFieldOut(id=field.id, label=field.label, kind=field.kind,
                                options=field.option_list, required=field.required, position=field.position)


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
    request: Request,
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
    if tournament.status == TournamentStatus.RUNNING and (
        not tournament.late_registration_enabled or tournament.structure == TournamentStructure.ROUND_ROBIN
    ):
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
    option = choose_option(tournament_id, payload.entry_option_id, db)
    # Torneo pieno → lista d'attesa invece di rifiuto
    registration = Registration(
        tournament_id=tournament_id,
        player_id=user.id,
        wizards_account=payload.wizards_account,
        game_handle=handle,
        waitlisted=is_full,
        discount_code=code,
        entry_option=option,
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
    if payload.channel and not store_channels.not_counted(request):
        # scorciatoia: chi paga online conta quando prende il posto, anche se poi non paga. Contarlo al
        # pagamento vorrebbe il canale scritto sull'iscrizione, cioè accanto a una persona.
        store_channels.count(tournament.organization_id, payload.channel, db, signups=1)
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
            Pairing.has_seat(registration.id),
        )
        .options(*with_players())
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
                **seats_out(pairing),
            )
            for pairing in pairings
        ],
        penalties=[PenaltyOut.model_validate(penalty) for penalty in penalties],
    )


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


@router.delete("/{tournament_id}/registrations/{registration_id}", status_code=204)
def remove_registration(
    tournament_id: int,
    registration_id: int,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> Response:
    """Toglie del tutto un iscritto: la riga sparisce e può iscriversi di nuovo.

    Serve a chi è finito in elenco per sbaglio. Se la riga porta un risultato, un
    atto dei judge o dei soldi resta, e chi organizza può solo ritirarlo.
    """
    tournament = load_owned_tournament(tournament_id, organizer, db)
    ensure_tournament_live(tournament)
    registration = load_registration_for_tournament(tournament_id, registration_id, db)
    if money_moved(registration.payment):
        raise HTTPException(status_code=409, detail="Ha pagato: la sua iscrizione serve ai conti. Puoi solo usare «Ritira».")
    has_history = (
        select(Pairing.id).where(Pairing.has_seat(registration_id)),
        select(Penalty.id).where(Penalty.registration_id == registration_id),
        select(DeckCheck.id).where(DeckCheck.registration_id == registration_id),
    )
    if any(db.scalar(query.limit(1)) for query in has_history):
        raise HTTPException(
            status_code=409,
            detail="Ha già un abbinamento, una penalità o un controllo lista. Puoi solo usare «Ritira».",
        )
    was_in = not registration.dropped
    # Dopo la cancellazione l'iscrizione non si legge più, e l'avviso serve ancora.
    left = SimpleNamespace(player_id=registration.player_id, player=registration.player, waitlisted=registration.waitlisted)
    if not delete_unpaid(registration, db):
        raise HTTPException(status_code=409, detail="Forse ha appena pagato online: riprova fra un minuto.")
    # Senza il nome: tolta l'iscrizione, `forget_names` qui non lo troverebbe più.
    write_audit(db, tournament.id, organizer.id, "registration_removed", f"iscrizione #{registration_id}")
    db.commit()
    if was_in:
        notify_removed(tournament, [left], erased=True)
    return Response(status_code=204)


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
        and not (registration.payment and registration.payment.status == PaymentStatus.PROCESSING)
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
    if tournament.structure == TournamentStructure.ROUND_ROBIN:
        raise HTTPException(status_code=409, detail="In un girone non ci sono bye assegnati: si gioca con tutti")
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
