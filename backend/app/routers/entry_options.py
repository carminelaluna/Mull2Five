"""
entry_options.py — I tipi di biglietto di un torneo: crearli, chiuderli, e cambiare quello di un iscritto.
"""
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.cache import cache_invalidate
from backend.app.core.problems import Problem
from backend.app.db import get_db
from backend.app.models import EntryOption, PaymentStatus, Registration, User
from backend.app.schemas import (
    EntryChoiceIn,
    EntryOptionIn,
    EntryOptionOut,
    EntryOptionSoldOut,
    OrganizerRegistrationOut,
)
from backend.app.security import get_optional_user, require_organizer
from backend.app.services.audit import write_audit
from backend.app.services.entry_options import choose_option, options_of, taken_by_option
from backend.app.services.payments import PAGE_STILL_OPEN, UNPAID, close_open_page
from backend.app.services.registrations import lock_seats
from backend.app.services.tournament_access import (
    ensure_tournament_live,
    load_owned_tournament,
    load_registration_for_tournament,
    visible_tournament,
)
from backend.app.services.tournament_views import organizer_registration_out

router = APIRouter(prefix="/tournaments", tags=["tournaments"])


def _sold_out(option: EntryOption, taken: dict[int, int]) -> bool:
    return bool(option.places and taken.get(option.id, 0) >= option.places)


def _for_the_desk(option: EntryOption, taken: dict[int, int]) -> EntryOptionSoldOut:
    return EntryOptionSoldOut(id=option.id, name=option.name, price_cents=option.price_cents, places=option.places,
                              closed=option.closed, taken=taken.get(option.id, 0), sold_out=_sold_out(option, taken))


@router.get("/{tournament_id}/entry-options", response_model=list[EntryOptionOut])
def list_entry_options(
    tournament_id: int, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db),
) -> list[EntryOptionOut]:
    """I biglietti in vendita oltre alla quota: pubblici, servono al modulo d'iscrizione."""
    visible_tournament(tournament_id, user, db)
    on_sale = [option for option in options_of(tournament_id, db) if not option.closed]
    taken = taken_by_option(tournament_id, db) if on_sale else {}
    return [EntryOptionOut(id=o.id, name=o.name, price_cents=o.price_cents, sold_out=_sold_out(o, taken))
            for o in on_sale]


@router.get("/{tournament_id}/entry-options/sold", response_model=list[EntryOptionSoldOut])
def list_sold_entry_options(
    tournament_id: int, organizer: User = Depends(require_organizer), db: Session = Depends(get_db),
) -> list[EntryOptionSoldOut]:
    """Tutti i biglietti, anche chiusi, con quanti ne sono stati presi. Solo per chi gestisce."""
    load_owned_tournament(tournament_id, organizer, db)
    taken = taken_by_option(tournament_id, db)
    return [_for_the_desk(option, taken) for option in options_of(tournament_id, db)]


@router.post("/{tournament_id}/entry-options", response_model=EntryOptionSoldOut, status_code=201)
def create_entry_option(
    tournament_id: int,
    payload: EntryOptionIn,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> EntryOptionSoldOut:
    tournament = load_owned_tournament(tournament_id, organizer, db)
    ensure_tournament_live(tournament)
    if not tournament.entry_fee_cents:
        raise HTTPException(status_code=409, detail="Il torneo è gratuito: per vendere dei biglietti serve una quota")
    # In vetrina c'è la quota: dev'essere il prezzo più basso.
    if payload.price_cents < tournament.entry_fee_cents:
        raise Problem(422, "Un biglietto costa almeno quanto la quota, {quota} €: per un prezzo più basso c'è il "
                           "codice sconto", quota=f"{tournament.entry_fee_cents / 100:.2f}".replace(".", ","))
    if db.scalar(select(EntryOption.id).where(EntryOption.tournament_id == tournament.id,
                                              func.lower(EntryOption.name) == payload.name.lower())):
        raise HTTPException(status_code=409, detail="C'è già un biglietto con questo nome")
    option = EntryOption(tournament_id=tournament.id, **payload.model_dump())
    db.add(option)
    write_audit(db, tournament.id, organizer.id, "entry_option_created", f"{option.name}: {option.price_cents / 100:.2f}")
    db.commit()
    return _for_the_desk(option, {})


@router.delete("/{tournament_id}/entry-options/{option_id}", status_code=204)
def delete_entry_option(
    tournament_id: int,
    option_id: int,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> Response:
    """Toglie un biglietto dalla vendita. Se non l'ha preso nessuno sparisce, sennò resta
    chiuso: cancellarlo cambierebbe il conto di chi si è già iscritto."""
    tournament = load_owned_tournament(tournament_id, organizer, db)
    lock_seats(tournament.id, db)   # nessuno lo prende mentre si guarda se è libero
    option = db.scalar(select(EntryOption).where(EntryOption.id == option_id,
                                                 EntryOption.tournament_id == tournament.id))
    if not option:
        raise HTTPException(status_code=404, detail="Biglietto non trovato")
    taken = db.scalar(select(Registration.id).where(Registration.entry_option_id == option.id).limit(1))
    write_audit(db, tournament.id, organizer.id, "entry_option_closed" if taken else "entry_option_deleted", option.name)
    if taken:
        option.closed = True
    else:
        db.delete(option)
    db.commit()
    return Response(status_code=204)


@router.put("/{tournament_id}/registrations/{registration_id}/entry-option", response_model=OrganizerRegistrationOut)
def change_entry_option(
    tournament_id: int,
    registration_id: int,
    payload: EntryChoiceIn,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> OrganizerRegistrationOut:
    """Cambia il biglietto di un iscritto, finché non ha pagato. Dopo serve un rimborso."""
    tournament = load_owned_tournament(tournament_id, organizer, db)
    ensure_tournament_live(tournament)
    registration = load_registration_for_tournament(tournament_id, registration_id, db)
    if payload.entry_option_id == registration.entry_option_id:
        return organizer_registration_out(registration)
    if registration.payment:
        # Una pagina di pagamento già aperta ha la cifra di prima: si chiude, e si riparte da capo.
        if registration.payment.status in UNPAID and not close_open_page(registration.payment, db):
            raise HTTPException(status_code=409, detail=PAGE_STILL_OPEN)
        db.expire_all()
    lock_seats(tournament_id, db)
    registration = load_registration_for_tournament(tournament_id, registration_id, db)
    payment = registration.payment
    # In corso vuol dire che i soldi stanno arrivando, con la cifra di prima.
    if payment and payment.status not in (PaymentStatus.PENDING, PaymentStatus.FAILED):
        raise HTTPException(status_code=409, detail="Ha già pagato: per cambiare biglietto rimborsa e iscrivilo di nuovo")
    option = choose_option(tournament_id, payload.entry_option_id, db)
    if payment:
        db.delete(payment)
    registration.entry_option_id = option.id if option else None
    write_audit(db, tournament.id, organizer.id, "entry_option_changed",
                f"{registration.player.display_name}: {option.name if option else 'quota'}")
    db.commit()
    db.expire_all()
    cache_invalidate(f"registrations:{tournament_id}")
    cache_invalidate(f"my-reg:{tournament_id}:{registration.player_id}")
    return organizer_registration_out(load_registration_for_tournament(tournament_id, registration_id, db))
