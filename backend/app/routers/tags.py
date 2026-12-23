"""
Router tag giocatore — etichette che il negozio applica ai propri clienti.

Servono a tre cose: filtrare gli iscritti in back-office ("chi sono i nuovi?"),
mandare annunci mirati a un sottoinsieme invece che a tutti, e iscrivere al banco
un gruppo di clienti in una volta. Il tag vive dentro
il negozio che l'ha creato e lo vede solo il suo staff: lo stesso utente può essere
"Habitué" da un negozio e sconosciuto da un altro. Chi non fa parte di un negozio
non ne ha: il negozio di default è di tutti, e i suoi tag lo sarebbero pure.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from backend.app.db import get_db
from backend.app.models import Organization, PlayerTag, PlayerTagAssignment, User
from backend.app.schemas import PlayerTagIn, PlayerTagOut, TagAssignIn, TaggedPlayerOut
from backend.app.security import require_organizer
from backend.app.services.stores import can_manage_store, known_players

router = APIRouter(prefix="/tags", tags=["tags"])


def org_id_for(user: User, db: Session) -> int:
    """L'organizzazione per cui l'utente sta lavorando."""
    if user.organization_id:
        return user.organization_id
    default = db.scalar(select(Organization.id).where(Organization.is_default.is_(True)))
    if not default:
        raise HTTPException(status_code=409, detail="Nessuna organizzazione configurata")
    return default


def tag_store_id(user: User, db: Session) -> int | None:
    """Il negozio di cui si usano i tag: quello per cui si lavora, se se ne fa parte."""
    org_id = user.organization_id
    return org_id if org_id and can_manage_store(user, org_id, db) else None


def _store_id(user: User, db: Session) -> int:
    org_id = tag_store_id(user, db)
    if org_id is None:
        raise HTTPException(
            status_code=403,
            detail="I tag sono del negozio: apri il tuo dalla sezione Negozio per usarli",
        )
    return org_id


def _tag_out(tag: PlayerTag, db: Session) -> PlayerTagOut:
    count = db.scalar(
        select(func.count(PlayerTagAssignment.id)).where(PlayerTagAssignment.tag_id == tag.id)
    ) or 0
    return PlayerTagOut.model_validate(tag).model_copy(update={"player_count": count})


def _load_tag(tag_id: int, organizer: User, db: Session) -> PlayerTag:
    store_id = _store_id(organizer, db)
    tag = db.get(PlayerTag, tag_id)
    if not tag or tag.organization_id != store_id:
        raise HTTPException(status_code=404, detail="Tag non trovato")
    return tag


def own_tags(tag_ids: list[int], organizer: User, db: Session) -> list[PlayerTag]:
    """I tag scelti, se sono tutti del proprio negozio: quelli di un altro sono suoi
    clienti, non nostri. Chi un negozio non ce l'ha non ne ha di suoi."""
    store_id = tag_store_id(organizer, db)
    tags = list(db.scalars(
        select(PlayerTag).where(PlayerTag.id.in_(tag_ids), PlayerTag.organization_id == store_id)
    )) if store_id else []
    if len(tags) != len(set(tag_ids)):
        raise HTTPException(status_code=404, detail="Tag non trovato")
    return tags


def _check_name_free(org_id: int, name: str, db: Session, except_id: int | None = None) -> None:
    """Maiuscole e minuscole non fanno due tag: "Habitué" e "habitué" sono lo
    stesso. Il confronto è qui perché `lower` di SQLite salta gli accenti."""
    taken = db.execute(select(PlayerTag.id, PlayerTag.name).where(PlayerTag.organization_id == org_id)).all()
    if any(tag_id != except_id and other.casefold() == name.casefold() for tag_id, other in taken):
        raise HTTPException(status_code=409, detail="Esiste già un tag con questo nome")


@router.get("", response_model=list[PlayerTagOut])
def list_tags(
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> list[PlayerTagOut]:
    tags = db.scalars(
        select(PlayerTag)
        .where(PlayerTag.organization_id == _store_id(organizer, db))
        .order_by(PlayerTag.name)
    ).all()
    return [_tag_out(t, db) for t in tags]


@router.post("", response_model=PlayerTagOut, status_code=201)
def create_tag(
    payload: PlayerTagIn,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> PlayerTagOut:
    org_id = _store_id(organizer, db)
    name = payload.name.strip()
    _check_name_free(org_id, name, db)
    tag = PlayerTag(
        organization_id=org_id, name=name, color=payload.color, description=payload.description,
        created_by_id=organizer.id,
    )
    db.add(tag)
    db.commit()
    db.refresh(tag)
    return _tag_out(tag, db)


@router.patch("/{tag_id}", response_model=PlayerTagOut)
def update_tag(
    tag_id: int,
    payload: PlayerTagIn,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> PlayerTagOut:
    tag = _load_tag(tag_id, organizer, db)
    name = payload.name.strip()
    _check_name_free(tag.organization_id, name, db, except_id=tag.id)
    tag.name, tag.color, tag.description = name, payload.color, payload.description
    db.commit()
    db.refresh(tag)
    return _tag_out(tag, db)


@router.delete("/{tag_id}", status_code=204)
def delete_tag(
    tag_id: int,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> None:
    # Le assegnazioni cadono col tag: l'etichetta sparisce, i giocatori restano.
    db.delete(_load_tag(tag_id, organizer, db))
    db.commit()


@router.get("/{tag_id}/players", response_model=list[TaggedPlayerOut])
def list_tagged_players(
    tag_id: int,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> list[User]:
    _load_tag(tag_id, organizer, db)
    assignments = db.scalars(
        select(PlayerTagAssignment)
        .where(PlayerTagAssignment.tag_id == tag_id)
        .options(joinedload(PlayerTagAssignment.user))
    ).all()
    return [a.user for a in assignments if a.user]


@router.post("/{tag_id}/players", response_model=PlayerTagOut)
def assign_tag(
    tag_id: int,
    payload: TagAssignIn,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> PlayerTagOut:
    """Assegna il tag a uno o più giocatori. Chi ce l'ha già viene ignorato, così
    la stessa chiamata si può ripetere senza effetti collaterali. Chi non si è mai
    iscritto a un torneo del negozio non è un suo giocatore, e viene ignorato."""
    tag = _load_tag(tag_id, organizer, db)
    existing = set(db.scalars(
        select(PlayerTagAssignment.user_id).where(PlayerTagAssignment.tag_id == tag.id)
    ).all())
    valid = known_players(payload.user_ids, tag.organization_id, organizer, db)
    for user_id in valid - existing:
        db.add(PlayerTagAssignment(tag_id=tag.id, user_id=user_id, assigned_by_id=organizer.id))
    db.commit()
    return _tag_out(tag, db)


@router.delete("/{tag_id}/players/{user_id}", status_code=204)
def unassign_tag(
    tag_id: int,
    user_id: int,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> None:
    tag = _load_tag(tag_id, organizer, db)
    assignment = db.scalar(
        select(PlayerTagAssignment).where(
            PlayerTagAssignment.tag_id == tag.id, PlayerTagAssignment.user_id == user_id
        )
    )
    if not assignment:
        raise HTTPException(status_code=404, detail="Il giocatore non ha questo tag")
    db.delete(assignment)
    db.commit()


def tags_for_users(
    user_ids: list[int], org_id: int | None, db: Session
) -> dict[int, list[PlayerTagOut]]:
    """Tag per utente, in una query sola: serve a decorare la lista iscritti
    senza una query per riga. Senza negozio non ce ne sono."""
    if not user_ids or org_id is None:
        return {}
    rows = db.execute(
        select(PlayerTagAssignment.user_id, PlayerTag)
        .join(PlayerTag, PlayerTag.id == PlayerTagAssignment.tag_id)
        .where(PlayerTagAssignment.user_id.in_(user_ids), PlayerTag.organization_id == org_id)
    ).all()
    out: dict[int, list[PlayerTagOut]] = {}
    for user_id, tag in rows:
        out.setdefault(user_id, []).append(PlayerTagOut.model_validate(tag))
    return out
