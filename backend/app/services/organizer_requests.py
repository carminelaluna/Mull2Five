"""
organizer_requests.py — Da giocatore a organizzatore.

Alla registrazione si sceglie; chi è già giocatore lo chiede con un modulo dal
profilo, che arriva agli admin fra le segnalazioni. L'admin lo accetta da lì,
oppure abilita l'account con l'email dal back-office: il giro è lo stesso, e la
richiesta in sospeso si chiude in tutti e due i casi.
"""
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import (
    Ticket,
    TicketKind,
    TicketMessage,
    TicketScope,
    TicketStatus,
    User,
    UserRole,
)
from backend.app.schemas import OrganizerRequestIn
from backend.app.services.notifications import notify_organizer_enabled

WELCOME = ("Ora puoi organizzare tornei. Apri «Organizza» nel menu del sito: "
           "la prima volta scegli il nome del negozio.")


def ensure_can_become_organizer(user: User) -> None:
    if user.guardian_id or user.is_guest:
        raise HTTPException(status_code=409, detail="Un profilo gestito non può organizzare")
    if user.role != UserRole.PLAYER:
        raise HTTPException(status_code=409, detail="Questo account può già organizzare")


def pending_requests(user: User, db: Session) -> list[Ticket]:
    return list(db.scalars(select(Ticket).where(
        Ticket.opened_by_id == user.id, Ticket.kind == TicketKind.ORGANIZER,
        Ticket.status != TicketStatus.CLOSED).order_by(Ticket.id)))


def new_request(user: User, payload: OrganizerRequestIn, db: Session) -> Ticket:
    """La segnalazione che nasce dal modulo. Una alla volta."""
    ensure_can_become_organizer(user)
    if pending_requests(user, db):
        raise HTTPException(status_code=409, detail="Hai già una richiesta in attesa di risposta")
    body = f"Negozio o gruppo: {payload.store_name}\nCittà: {payload.city}"
    if payload.message:
        body += f"\n\n{payload.message}"
    ticket = Ticket(opened_by_id=user.id, scope=TicketScope.ADMIN, kind=TicketKind.ORGANIZER,
                    subject=f"Account organizzatore: {payload.store_name}")
    ticket.messages.append(TicketMessage(author_id=user.id, body=body))
    db.add(ticket)
    db.commit()
    return ticket


def enable_organizer(user: User, admin: User, db: Session) -> None:
    """Abilita l'account, risponde alle sue richieste in sospeso e glielo dice."""
    ensure_can_become_organizer(user)
    requests = pending_requests(user, db)
    user.role = UserRole.ORGANIZER
    for ticket in requests:
        ticket.messages.append(TicketMessage(author_id=admin.id, body=WELCOME))
        ticket.status = TicketStatus.CLOSED
        ticket.updated_at = datetime.now(UTC)
    db.commit()
    notify_organizer_enabled(user, requests[-1] if requests else None, WELCOME)
