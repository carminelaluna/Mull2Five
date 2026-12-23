"""
tournament_desk.py — Il banco: chi si iscrive sul posto, l'elenco importato da file, le quote incassate.
"""
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.cache import cache_invalidate
from backend.app.core.config import get_settings
from backend.app.core.limiter import INVITES_PER_HOUR, allow
from backend.app.core.problems import Problem
from backend.app.db import get_db
from backend.app.models import (
    Payment,
    PaymentStatus,
    Registration,
    Tournament,
    TournamentStatus,
    User,
    UserRole,
)
from backend.app.schemas import (
    ImportIn,
    ImportOut,
    ImportRowOut,
    OrganizerRegistrationOut,
    WalkInIn,
)
from backend.app.security import (
    create_reset_token,
    require_organizer,
)
from backend.app.services.audit import write_audit
from backend.app.services.email import Sender, send_email
from backend.app.services.notifications import notify_registration_confirmed
from backend.app.services.payments import (
    PAGE_STILL_OPEN,
    UNPAID,
    amount_due,
    close_open_page,
)
from backend.app.services.player_import import parse_players_csv
from backend.app.services.registrations import (
    lock_seats,
    taken_seats,
)
from backend.app.services.signup_checks import check_not_suspended, save_answers, validate_answers
from backend.app.services.stores import active_suspension
from backend.app.services.tournament_access import (
    JUDGES,
    ensure_not_judge,
    load_owned_tournament,
    load_registration_for_tournament,
    staff_role,
)
from backend.app.services.tournament_views import (
    organizer_registration_out,
)

router = APIRouter(prefix="/tournaments", tags=["tournaments"])


IMPORT_LIMIT = 500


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
