"""
tickets.py — Quanto restano le segnalazioni.

Due anni dalla chiusura, come dice l'informativa (punto 8); quelle messe da parte
(`keep`) finché chi le ha ricevute non toglie il segno. Una segnalazione chiusa non si
tocca più, tranne riaprendola: `updated_at` è il giorno in cui è stata chiusa.
"""
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.app.models import Ticket, TicketMessage, TicketStatus

KEEP_AFTER_CLOSING = timedelta(days=731)   # due anni, anche con un bisestile in mezzo


def expires_on(ticket: Ticket) -> date | None:
    """Il giorno in cui si cancella da sola, se è chiusa e non è da parte."""
    if ticket.status != TicketStatus.CLOSED or ticket.keep:
        return None
    return (ticket.updated_at + KEEP_AFTER_CLOSING).date()


def prune(db: Session) -> int:
    """Cancella quelle scadute, coi messaggi. La chiama main.py ogni ora."""
    old = list(db.scalars(select(Ticket.id).where(
        Ticket.status == TicketStatus.CLOSED, Ticket.keep.is_(False),
        Ticket.updated_at < datetime.now(UTC) - KEEP_AFTER_CLOSING)))
    if old:
        db.execute(delete(TicketMessage).where(TicketMessage.ticket_id.in_(old)))
        db.execute(delete(Ticket).where(Ticket.id.in_(old)))
        db.commit()
    return len(old)
