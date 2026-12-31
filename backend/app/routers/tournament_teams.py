"""
tournament_teams.py — Squadre e pod di draft: come si dividono gli iscritti prima di giocare.
"""
import math

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from backend.app.core.cache import cache_invalidate
from backend.app.db import get_db
from backend.app.models import (
    Registration,
    Team,
    Tournament,
    TournamentStatus,
    User,
)
from backend.app.schemas import (
    PodOut,
    PodSeatOut,
    PodsIn,
    TeamIn,
    TeamMemberOut,
    TeamOut,
    TeamSeatIn,
    TeamStandingOut,
)
from backend.app.security import (
    get_optional_user,
    require_organizer,
)
from backend.app.services.audit import write_audit
from backend.app.services.pairings import (
    draw,
    eligible_registrations,
    team_matches,
)
from backend.app.services.standings import compute_team_standings
from backend.app.services.tournament_access import (
    load_owned_tournament,
    load_registration_for_tournament,
    owns_tournament,
    visible_tournament,
)

router = APIRouter(prefix="/tournaments", tags=["tournaments"])


def _pods_of(tournament: Tournament, db: Session) -> list[PodOut]:
    regs = db.scalars(
        select(Registration).where(Registration.tournament_id == tournament.id, Registration.pod.is_not(None))
        .options(selectinload(Registration.player))
    ).all()
    pods: dict[int, list[PodSeatOut]] = {}
    for reg in regs:
        pods.setdefault(reg.pod, []).append(PodSeatOut(registration_id=reg.id, name=reg.player.display_name,
                                                       seat=reg.pod_seat or 0))
    return [PodOut(pod=pod, players=sorted(seats, key=lambda s: s.seat)) for pod, seats in sorted(pods.items())]


def _team_editable(tournament_id: int, organizer: User, db: Session) -> Tournament:
    tournament = load_owned_tournament(tournament_id, organizer, db)
    if (tournament.team_size or 1) < 2:
        raise HTTPException(status_code=409, detail="Il torneo non è a squadre")
    if tournament.status not in {TournamentStatus.DRAFT, TournamentStatus.PUBLISHED}:
        raise HTTPException(status_code=409, detail="Le squadre si compongono prima dell'inizio del torneo")
    return tournament


def _teams_of(tournament: Tournament, db: Session) -> list[TeamOut]:
    members: dict[int, list[TeamMemberOut]] = {}
    for reg in db.scalars(
        select(Registration).where(Registration.tournament_id == tournament.id, Registration.team_id.is_not(None))
        .options(selectinload(Registration.player))
    ):
        members.setdefault(reg.team_id, []).append(
            TeamMemberOut(registration_id=reg.id, name=reg.player.display_name, seat=reg.team_seat or 0))
    return [
        TeamOut(id=team.id, name=team.name, members=sorted(members.get(team.id, []), key=lambda m: m.seat),
                complete=len(members.get(team.id, [])) == tournament.team_size)
        for team in db.scalars(select(Team).where(Team.tournament_id == tournament.id).order_by(Team.name))
    ]


@router.get("/{tournament_id}/teams", response_model=list[TeamOut])
def list_teams(
    tournament_id: int, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db),
) -> list[TeamOut]:
    tournament = visible_tournament(tournament_id, user, db)
    return _teams_of(tournament, db)


@router.post("/{tournament_id}/teams", response_model=list[TeamOut], status_code=201)
def create_team(
    tournament_id: int, payload: TeamIn,
    organizer: User = Depends(require_organizer), db: Session = Depends(get_db),
) -> list[TeamOut]:
    tournament = _team_editable(tournament_id, organizer, db)
    db.add(Team(tournament_id=tournament.id, name=payload.name.strip()))
    db.commit()
    return _teams_of(tournament, db)


@router.delete("/{tournament_id}/teams/{team_id}", response_model=list[TeamOut])
def delete_team(
    tournament_id: int, team_id: int,
    organizer: User = Depends(require_organizer), db: Session = Depends(get_db),
) -> list[TeamOut]:
    tournament = _team_editable(tournament_id, organizer, db)
    team = db.get(Team, team_id)
    if not team or team.tournament_id != tournament.id:
        raise HTTPException(status_code=404, detail="Squadra non trovata")
    for reg in db.scalars(select(Registration).where(Registration.team_id == team.id)):
        reg.team_id = reg.team_seat = None
    db.delete(team)
    db.commit()
    return _teams_of(tournament, db)


@router.put("/{tournament_id}/teams/{team_id}/seats/{seat}", response_model=list[TeamOut])
def set_team_seat(
    tournament_id: int, team_id: int, seat: int, payload: TeamSeatIn,
    organizer: User = Depends(require_organizer), db: Session = Depends(get_db),
) -> list[TeamOut]:
    """Mette un iscritto a un posto della squadra (o lo libera). Chi era a quel
    posto torna senza squadra; chi è già in un'altra squadra non si sposta da solo."""

    tournament = _team_editable(tournament_id, organizer, db)
    team = db.get(Team, team_id)
    if not team or team.tournament_id != tournament.id:
        raise HTTPException(status_code=404, detail="Squadra non trovata")
    if not 1 <= seat <= tournament.team_size:
        raise HTTPException(status_code=422, detail="Posto non valido")
    for reg in db.scalars(select(Registration).where(Registration.team_id == team.id, Registration.team_seat == seat)):
        reg.team_id = reg.team_seat = None
    if payload.registration_id:
        registration = load_registration_for_tournament(tournament.id, payload.registration_id, db)
        if registration.team_id and registration.team_id != team.id:
            raise HTTPException(status_code=409, detail="È già in un'altra squadra")
        registration.team_id, registration.team_seat = team.id, seat
    db.commit()
    cache_invalidate(f"registrations:{tournament.id}")
    return _teams_of(tournament, db)


@router.get("/{tournament_id}/team-standings", response_model=list[TeamStandingOut])
def team_standings(
    tournament_id: int, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db),
) -> list[dict]:

    tournament = visible_tournament(tournament_id, user, db)
    if not tournament.standings_public and not (user and owns_tournament(tournament, user, db)):
        return []
    teams = {t.id: t.name for t in db.scalars(select(Team).where(Team.tournament_id == tournament.id))}
    return compute_team_standings(teams, team_matches(tournament.id, db))


@router.get("/{tournament_id}/pods", response_model=list[PodOut])
def list_pods(
    tournament_id: int, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db),
) -> list[PodOut]:
    """I pod con i posti: pubblici, si leggono al tavolo del draft."""
    tournament = visible_tournament(tournament_id, user, db)
    return _pods_of(tournament, db)


@router.post("/{tournament_id}/pods", response_model=list[PodOut])
def create_pods(
    tournament_id: int,
    payload: PodsIn,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> list[PodOut]:
    """Divide chi gioca in pod di draft il più possibile uguali (18 giocatori in
    pod da 8 fanno tre pod da 6) e assegna i posti a caso. Si rifanno finché il
    torneo non è iniziato."""

    tournament = load_owned_tournament(tournament_id, organizer, db)
    if tournament.status not in {TournamentStatus.DRAFT, TournamentStatus.PUBLISHED}:
        raise HTTPException(status_code=409, detail="I pod si fanno prima dell'inizio del torneo")
    if tournament.table_size > 2:
        raise HTTPException(status_code=409, detail="In questo torneo si gioca in tre o in quattro per tavolo")
    players = eligible_registrations(tournament, db)
    if len(players) < 2:
        raise HTTPException(status_code=409, detail="Servono almeno due giocatori pronti a giocare")
    # Riproducibile: rifare i pod sullo stesso torneo dà lo stesso sorteggio.
    draw(tournament, len(players)).shuffle(players)
    count = math.ceil(len(players) / payload.pod_size)
    base, extra = divmod(len(players), count)
    for reg in db.scalars(select(Registration).where(Registration.tournament_id == tournament.id)):
        reg.pod = reg.pod_seat = None
    start = 0
    for pod in range(1, count + 1):
        size = base + (1 if pod <= extra else 0)
        for seat, reg in enumerate(players[start:start + size], start=1):
            reg.pod, reg.pod_seat = pod, seat
        start += size
    tournament.pod_size = payload.pod_size
    write_audit(db, tournament.id, organizer.id, "pods_created", f"{count} pod da {payload.pod_size} al massimo")
    db.commit()
    cache_invalidate(f"registrations:{tournament.id}")
    return _pods_of(tournament, db)


@router.delete("/{tournament_id}/pods", status_code=204)
def clear_pods(
    tournament_id: int,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> None:

    tournament = load_owned_tournament(tournament_id, organizer, db)
    if tournament.status not in {TournamentStatus.DRAFT, TournamentStatus.PUBLISHED}:
        raise HTTPException(status_code=409, detail="I pod si tolgono prima dell'inizio del torneo")
    for reg in db.scalars(select(Registration).where(Registration.tournament_id == tournament.id)):
        reg.pod = reg.pod_seat = None
    tournament.pod_size = 0
    db.commit()
    cache_invalidate(f"registrations:{tournament.id}")
