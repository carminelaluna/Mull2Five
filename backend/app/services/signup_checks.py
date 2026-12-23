"""
signup_checks.py — Quello che si controlla di chi si iscrive, da solo o al banco.

Le risposte alle domande dell'organizzatore, il nome in gioco, le sospensioni
e le penalità dei tornei di prima.
"""
import re

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.problems import Problem
from backend.app.games import online_platform
from backend.app.models import (
    RegistrationAnswer,
    Tournament,
    User,
)
from backend.app.services.registrations import (
    fields_of,
    prior_penalties,
)
from backend.app.services.stores import active_suspension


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
