"""
tournament_staff.py — Chi lavora a un torneo: judge, capojudge, scorekeeper, e il ruolo di chi guarda.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.app.db import get_db
from backend.app.models import (
    StaffRole,
    TournamentStaff,
    User,
)
from backend.app.schemas import (
    StaffIn,
    StaffOut,
    StaffRoleIn,
    TournamentRoleOut,
)
from backend.app.security import get_current_user, require_organizer
from backend.app.services.tournament_access import (
    ensure_head_judge_seat_free,
    ensure_not_player,
    is_tournament_staff,
    load_owned_tournament,
    load_tournament_for_head_judge,
    load_tournament_for_staff,
    staff_out,
    tournament_role,
    visible_tournament,
)

router = APIRouter(prefix="/tournaments", tags=["tournaments"])


@router.get("/{tournament_id}/my-role", response_model=TournamentRoleOut)
def my_tournament_role(
    tournament_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TournamentRoleOut:
    """Che cosa può fare chi chiama su questo torneo — la UI ci costruisce sopra i
    controlli da mostrare."""
    tournament = visible_tournament(tournament_id, user, db)
    role = tournament_role(tournament, user, db)
    return TournamentRoleOut(
        role=role,
        can_manage_judges=role in {"organizer", StaffRole.HEAD_JUDGE},
    )


@router.post("/{tournament_id}/staff", response_model=StaffOut, status_code=201)
def add_staff(
    tournament_id: int,
    payload: StaffIn,
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StaffOut:
    """Nomina un membro dello staff giudicante, per email.

    L'organizzatore nomina il capojudge (e, se vuole, anche dei judge); il capojudge
    nomina solo judge — non può scegliersi un pari grado né un successore.
    """
    tournament, is_owner = load_tournament_for_head_judge(tournament_id, actor, db)
    if payload.role == StaffRole.HEAD_JUDGE and not is_owner:
        raise HTTPException(status_code=403, detail="Solo l'organizzatore nomina il capojudge")
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not user or not user.is_active:
        raise HTTPException(status_code=404, detail="Nessun utente registrato con questa email")
    if user.id == tournament.organizer_id:
        raise HTTPException(status_code=409, detail="È già l'organizzatore del torneo")
    if is_tournament_staff(tournament_id, user.id, db):
        raise HTTPException(status_code=409, detail="Utente già nello staff")
    ensure_not_player(tournament_id, user.id, payload.role, db)
    if payload.role == StaffRole.HEAD_JUDGE:
        ensure_head_judge_seat_free(tournament_id, db)
    staff = TournamentStaff(tournament_id=tournament_id, user_id=user.id, role=payload.role)
    db.add(staff)
    db.commit()
    db.refresh(staff)
    return staff_out(staff, user)


@router.get("/{tournament_id}/staff", response_model=list[StaffOut])
def list_staff(
    tournament_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[StaffOut]:
    """Lo staff al completo, capojudge in testa. Lo vede anche il judge: deve sapere
    a chi escalare un ruling."""
    load_tournament_for_staff(tournament_id, user, db)
    members = db.scalars(
        select(TournamentStaff)
        .where(TournamentStaff.tournament_id == tournament_id)
        .options(joinedload(TournamentStaff.user))
    ).all()
    members = sorted(members, key=lambda m: (m.role != StaffRole.HEAD_JUDGE, m.id))
    return [staff_out(m, m.user) for m in members]


@router.patch("/{tournament_id}/staff/{staff_id}", response_model=StaffOut)
def update_staff_role(
    tournament_id: int,
    staff_id: int,
    payload: StaffRoleIn,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> StaffOut:
    """Promuove un judge a capojudge o lo degrada. Solo l'organizzatore: il capojudge
    non si nomina un successore da sé."""
    load_owned_tournament(tournament_id, organizer, db)
    staff = db.get(TournamentStaff, staff_id)
    if not staff or staff.tournament_id != tournament_id:
        raise HTTPException(status_code=404, detail="Membro dello staff non trovato")
    if payload.role == StaffRole.HEAD_JUDGE:
        ensure_head_judge_seat_free(tournament_id, db, exclude_staff_id=staff_id)
    ensure_not_player(tournament_id, staff.user_id, payload.role, db)
    staff.role = payload.role
    db.commit()
    db.refresh(staff)
    return staff_out(staff, staff.user)


@router.delete("/{tournament_id}/staff/{staff_id}", status_code=204)
def remove_staff(
    tournament_id: int,
    staff_id: int,
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    _, is_owner = load_tournament_for_head_judge(tournament_id, actor, db)
    staff = db.get(TournamentStaff, staff_id)
    if not staff or staff.tournament_id != tournament_id:
        raise HTTPException(status_code=404, detail="Membro dello staff non trovato")
    if not is_owner and staff.role == StaffRole.HEAD_JUDGE:
        # Il capojudge rimuove i judge, non sé stesso: a revocare l'incarico è chi
        # l'ha conferito.
        raise HTTPException(status_code=403, detail="Solo l'organizzatore rimuove il capojudge")
    db.delete(staff)
    db.commit()
