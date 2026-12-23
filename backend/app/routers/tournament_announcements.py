"""
tournament_announcements.py — Gli annunci di un torneo: a chi arrivano, scriverli, rileggerli.
"""
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.problems import Problem
from backend.app.db import get_db
from backend.app.models import (
    Announcement,
    AnnouncementRecipient,
    PlayerTag,
    PlayerTagAssignment,
    Registration,
    Tournament,
    User,
)
from backend.app.schemas import (
    AnnouncementAudienceOut,
    AnnouncementCreate,
    AnnouncementOut,
)
from backend.app.security import get_current_user, require_organizer
from backend.app.services.email import event_announcement_html, send_email
from backend.app.services.recipients import reachable_users
from backend.app.services.tournament_access import (
    is_tournament_staff,
    load_owned_tournament,
    owns_tournament,
)

router = APIRouter(prefix="/tournaments", tags=["tournaments"])


def resolve_audience(
    tournament_id: int, tag_ids: list[int], organizer: User, db: Session
) -> tuple[list[User], str]:
    """Gli iscritti a cui va un annuncio, piu l'etichetta da mostrare.

    Senza tag sono tutti: e il caso normale e non produce righe di destinatario.
    Con dei tag e chi ne porta almeno uno — un'unione, non un'intersezione: "Nuovi"
    e "Commander" insieme vogliono dire entrambi i gruppi, non chi sta in tutti e due.
    """
    from backend.app.routers.tags import tag_store_id

    base = (
        select(User)
        .join(Registration, Registration.player_id == User.id)
        # Chi non è più nel torneo non riceve quello che si scrive a chi c'è.
        .where(Registration.tournament_id == tournament_id, Registration.dropped.is_(False))
    )
    if not tag_ids:
        return list(db.scalars(base).all()), ""

    # I tag di un altro negozio non si possono usare: sono suoi clienti, non nostri.
    # Chi un negozio non ce l'ha non ne ha di suoi.
    store_id = tag_store_id(organizer, db)
    tags = db.scalars(
        select(PlayerTag).where(PlayerTag.id.in_(tag_ids), PlayerTag.organization_id == store_id)
    ).all() if store_id else []
    if len(tags) != len(set(tag_ids)):
        raise HTTPException(status_code=404, detail="Tag non trovato")

    recipients = db.scalars(
        base.join(PlayerTagAssignment, PlayerTagAssignment.user_id == User.id)
        .where(PlayerTagAssignment.tag_id.in_([tag.id for tag in tags]))
        .distinct()
    ).all()
    return list(recipients), ", ".join(sorted(tag.name for tag in tags))


# Bastano per un sabato con più tornei, e fermano chi scrive a raffica.
EMAIL_ANNOUNCEMENTS_PER_DAY = 10


def emailed_announcements(author: User, db: Session) -> int:
    """Quanti annunci per email ha mandato nelle ultime 24 ore, su tutti i suoi tornei."""
    return db.scalar(select(func.count(Announcement.id)).where(
        Announcement.author_id == author.id,
        Announcement.send_email.is_(True),
        Announcement.created_at > datetime.now(UTC) - timedelta(days=1),
    )) or 0


@router.get("/{tournament_id}/announcements/audience", response_model=AnnouncementAudienceOut)
def preview_audience(
    tournament_id: int,
    tag_ids: Annotated[list[int], Query()] = [],  # noqa: B006 — FastAPI vuole il default qui
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> AnnouncementAudienceOut:
    """Cosa succedera inviando: quanti lo leggono e se l'email parte davvero."""
    tournament = load_owned_tournament(tournament_id, organizer, db)
    recipients, label = resolve_audience(tournament_id, list(tag_ids), organizer, db)
    total = db.scalar(
        select(func.count(Registration.id))
        .where(Registration.tournament_id == tournament_id, Registration.dropped.is_(False))
    ) or 0
    if not get_settings().smtp_host:
        email_status = "no_smtp"
    elif not tournament.email_notifications_enabled:
        email_status = "tournament_off"
    elif emailed_announcements(organizer, db) >= EMAIL_ANNOUNCEMENTS_PER_DAY:
        email_status = "daily_limit"
    else:
        email_status = "ok"
    return AnnouncementAudienceOut(
        recipients=len(recipients), total=total, label=label,
        emails=len(reachable_users(recipients)), email_status=email_status,
    )


@router.post("/{tournament_id}/announcements", response_model=AnnouncementOut, status_code=201)
def create_announcement(
    tournament_id: int,
    payload: AnnouncementCreate,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> Announcement:
    tournament = load_owned_tournament(tournament_id, organizer, db)
    recipients, label = resolve_audience(tournament_id, payload.tag_ids, organizer, db)
    by_email = payload.send_email and tournament.email_notifications_enabled
    if by_email:
        # Un annuncio alla volta per chi scrive, o cento richieste insieme passano tutte.
        db.scalar(select(User.id).where(User.id == organizer.id).with_for_update())
        if emailed_announcements(organizer, db) >= EMAIL_ANNOUNCEMENTS_PER_DAY:
            raise Problem(429, "Hai già mandato {n} annunci per email nelle ultime 24 ore: togli la spunta "
                               "dell'email, e questo arriva in pagina e come notifica",
                          n=EMAIL_ANNOUNCEMENTS_PER_DAY)
    announcement = Announcement(
        tournament_id=tournament_id,
        author_id=organizer.id,
        title=payload.title,
        body=payload.body,
        send_email=by_email,
        targeted=bool(payload.tag_ids),
        audience=label,
    )
    db.add(announcement)
    db.flush()
    if payload.tag_ids:
        # Solo per gli annunci mirati: senza righe l'annuncio resta di tutti,
        # compreso chi si iscrive domani.
        db.add_all(
            AnnouncementRecipient(announcement_id=announcement.id, user_id=user.id)
            for user in recipients
        )
    db.commit()
    db.refresh(announcement)
    if by_email:
        for user in reachable_users(recipients):
            send_email(
                user.email,
                f"{tournament.name}: {payload.title}",
                payload.body,
                event_announcement_html(tournament.name, payload.title, payload.body),
            )
    # La campanella, i telefoni e i browser: anche con le email spente.
    from backend.app.services.inbox import event_url, notify

    notify(db, [user.id for user in recipients], "announcement", context=tournament.name,
           title=payload.title, body=payload.body, url=event_url(tournament_id))
    return announcement


@router.get("/{tournament_id}/announcements", response_model=list[AnnouncementOut])
def list_announcements(
    tournament_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Announcement]:
    tournament = db.get(Tournament, tournament_id)
    if not tournament:
        raise HTTPException(status_code=404, detail="Torneo non trovato")
    is_registered = db.scalar(
        select(func.count(Registration.id)).where(
            Registration.tournament_id == tournament_id,
            Registration.player_id == user.id,
        )
    )
    is_staff = owns_tournament(tournament, user, db) or is_tournament_staff(tournament_id, user.id, db)
    if not is_staff and not is_registered:
        raise HTTPException(status_code=403, detail="Serve l'accesso a questo torneo")
    stmt = select(Announcement).where(Announcement.tournament_id == tournament_id)
    if not is_staff:
        # Un annuncio mirato lo legge solo chi era fra i destinatari: filtrarlo
        # sull'invio e lasciarlo poi in pagina per tutti non lo renderebbe mirato.
        miei = select(AnnouncementRecipient.announcement_id).where(
            AnnouncementRecipient.user_id == user.id
        )
        stmt = stmt.where(Announcement.targeted.is_(False) | Announcement.id.in_(miei))
    return db.scalars(stmt.order_by(Announcement.created_at.desc())).all()
