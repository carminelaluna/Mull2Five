"""
entry_options.py — I tipi di biglietto di un torneo: quanti ne restano, e quale si può prendere.

Il prezzo che ne viene fuori lo decide `amount_due` in services/payments.py.
"""
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models import EntryOption, Registration


def options_of(tournament_id: int, db: Session) -> list[EntryOption]:
    return list(db.scalars(select(EntryOption).where(EntryOption.tournament_id == tournament_id)
                           .order_by(EntryOption.price_cents, EntryOption.id)))


def taken_by_option(tournament_id: int, db: Session) -> dict[int, int]:
    """Quanti hanno ogni biglietto. Conta anche chi aspetta in lista e chi sta pagando: se
    il posto arriva, il biglietto promesso c'è. Chi si è ritirato lo lascia."""
    return dict(db.execute(
        select(Registration.entry_option_id, func.count(Registration.id))
        .where(Registration.tournament_id == tournament_id, Registration.entry_option_id.is_not(None),
               Registration.dropped.is_(False))
        .group_by(Registration.entry_option_id)
    ).all())


def choose_option(tournament_id: int, option_id: int | None, db: Session) -> EntryOption | None:
    """Il biglietto scelto, se è di questo torneo e ce n'è ancora. Va chiamata dopo
    `lock_seats`: due richieste insieme prenderebbero tutte e due l'ultimo."""
    if option_id is None:
        return None
    option = db.scalar(select(EntryOption).where(EntryOption.id == option_id,
                                                 EntryOption.tournament_id == tournament_id))
    if not option or option.closed:
        raise HTTPException(status_code=422, detail="Questo biglietto non è più in vendita: ricarica la pagina")
    if option.places and taken_by_option(tournament_id, db).get(option.id, 0) >= option.places:
        raise HTTPException(status_code=409, detail="Questo biglietto è esaurito")
    return option
