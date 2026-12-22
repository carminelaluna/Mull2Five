"""
audit.py — Il registro delle modifiche di un torneo.

Chi ha cambiato cosa: correzioni di risultati, impostazioni toccate a torneo
iniziato, iscritti tolti perché non hanno pagato. Lo leggono i router e la
scheda "Registro" del back-office.

Il dettaglio può contenere il nome di un giocatore ("Nome Cognome: 1 bye"): per
questo chi elimina l'account passa da `forget_names`.
"""
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import AuditLog, Registration, User


def write_audit(db: Session, tournament_id: int, editor_id: int, action: str, detail: str) -> None:
    db.add(AuditLog(tournament_id=tournament_id, editor_id=editor_id, action=action, detail=detail))


def forget_names(people: list[User], replacement: str, db: Session) -> None:
    """Toglie i nomi di queste persone dai registri dei tornei in cui sono iscritte.
    Da chiamare finché il nome c'è ancora."""
    names = sorted({person.display_name.strip() for person in people} - {""}, key=len, reverse=True)
    if not names:
        return
    # Il nome intero, mai un pezzo di un'altra parola: "Ada" non tocca "Adamo".
    written = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, names)) + r")(?!\w)")
    tournaments = select(Registration.tournament_id).where(Registration.player_id.in_([p.id for p in people]))
    for entry in db.scalars(select(AuditLog).where(AuditLog.tournament_id.in_(tournaments))):
        entry.detail = written.sub(replacement, entry.detail)
