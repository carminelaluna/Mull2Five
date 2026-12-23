"""
my_registration.py — La propria iscrizione: check-in, ritiro, annullamento, pagamento lasciato a metà.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from backend.app.core.cache import cache_get, cache_invalidate, cache_set
from backend.app.db import get_db
from backend.app.models import (
    Pairing,
    Registration,
    Round,
    TournamentStatus,
    User,
)
from backend.app.schemas import (
    GameHandleIn,
    PublisherIdIn,
    RegistrationOut,
)
from backend.app.security import (
    get_current_user,
)
from backend.app.services.registrations import (
    cancel_before_start,
    delete_unpaid,
    promote_from_waitlist,
)
from backend.app.services.signup_checks import check_game_handle
from backend.app.services.tournament_views import (
    registration_out,
)

router = APIRouter(prefix="/tournaments", tags=["tournaments"])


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
