"""
tournament_penalties.py — Le penalità: darle, rileggerle, e la partita che un game loss chiude.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.cache import cache_invalidate
from backend.app.db import get_db
from backend.app.models import (
    Organization,
    Pairing,
    Penalty,
    Round,
    StaffRole,
    Tournament,
    User,
)
from backend.app.schemas import (
    PenaltyCreate,
    PenaltyHistoryOut,
    PenaltyOut,
)
from backend.app.security import (
    get_current_user,
)
from backend.app.services.audit import write_audit
from backend.app.services.pairings import (
    close_open_reports,
    lose_seat,
)
from backend.app.services.registrations import (
    prior_penalties,
    promote_from_waitlist,
)
from backend.app.services.tournament_access import (
    load_registration_for_tournament,
    load_tournament_for_staff,
    owns_tournament,
    staff_role,
)

router = APIRouter(prefix="/tournaments", tags=["tournaments"])


def _close_match_against(tournament: Tournament, registration_id: int, round_id: int | None,
                         db: Session) -> None:
    """Un match loss (o una squalifica) chiude il match 2-0 per l'avversario.

    Un game loss no: quello è una partita, e il match si gioca lo stesso.
    In tre o in quattro esce solo lui, e gli altri continuano.
    Si tocca solo un tavolo ancora senza risultato: se il referto c'è già, lo
    si corregge dal tavolo, dove resta scritto chi l'ha cambiato.
    """
    stmt = (
        select(Pairing)
        .join(Round, Round.id == Pairing.round_id)
        .where(
            Round.tournament_id == tournament.id,
            Pairing.has_seat(registration_id),
        )
        .order_by(Round.number.desc())
    )
    if round_id:
        stmt = stmt.where(Pairing.round_id == round_id)
    pairing = db.scalar(stmt.limit(1).with_for_update(of=Pairing))
    if not pairing or not pairing.player_b_registration_id or pairing.result:
        return
    if pairing.is_multiplayer:
        lose_seat(pairing, registration_id, db)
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
    """Registra una penalità: organizzatore o staff, la squalifica solo chi comanda la sala. La sconfitta a tavolino e la
    squalifica chiudono il tavolo; chi è squalificato esce anche dal torneo, o al
    turno dopo veniva abbinato e poteva entrare in Top cut (16/12/2026)."""
    tournament = load_tournament_for_staff(tournament_id, user, db)
    if payload.kind == "disqualification" and not (
        owns_tournament(tournament, user, db)
        or staff_role(tournament.id, user.id, db) == StaffRole.HEAD_JUDGE
    ):
        raise HTTPException(status_code=403, detail="La squalifica la decide il capojudge o chi organizza")
    registration = load_registration_for_tournament(tournament.id, payload.registration_id, db)
    # Un turno rifatto mentre il judge aveva la pagina aperta non c'è più.
    if payload.round_id is not None and payload.round_id not in {r.id for r in tournament.rounds}:
        raise HTTPException(status_code=404, detail="Turno non trovato")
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
