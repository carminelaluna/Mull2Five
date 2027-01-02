import logging
from datetime import datetime
from uuid import uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.problems import Problem
from backend.app.db import get_db
from backend.app.models import Organization, Payment, Registration, Tournament, User, UserRole
from backend.app.schemas import (
    AdminAccountDeleteIn,
    AdminOrganizerIn,
    AdminOrganizerOut,
    AdminProfileIn,
    LocatorImportIn,
    LocatorImportOut,
    LocatorStatusOut,
    PaymentOut,
    ProfileOut,
    TournamentOut,
    UserOut,
)
from backend.app.security import require_admin
from backend.app.services import wizards_locator
from backend.app.services.organizer_requests import enable_organizer as make_organizer
from backend.app.services.registrations import counts_as_registered
from backend.app.services.stores import (
    only_organizer_of_open_tournaments,
    only_owner_of_staffed_store,
    open_tournaments,
)

router = APIRouter(prefix="/admin", tags=["admin"])
logger = logging.getLogger(__name__)



@router.get("/wizards-locator", response_model=LocatorStatusOut)
def locator_status(admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> LocatorStatusOut:
    def imported(model) -> int:
        return db.scalar(select(func.count(model.id)).where(model.source == wizards_locator.SOURCE)) or 0

    return LocatorStatusOut(enabled=get_settings().wizards_locator_enabled,
                            imported_tournaments=imported(Tournament), imported_stores=imported(Organization))


@router.post("/wizards-locator/import", response_model=LocatorImportOut)
def locator_import(payload: LocatorImportIn, admin: User = Depends(require_admin),
                   db: Session = Depends(get_db)) -> LocatorImportOut:
    """I tornei di Magic intorno a una città, dal Wizards Event Locator.
    Spenta finché non si imposta WIZARDS_LOCATOR_ENABLED: vedi services/wizards_locator.py."""
    city = payload.city.strip()
    try:
        events = wizards_locator.fetch_events(city, payload.distance_km, payload.max_pages)
    except wizards_locator.LocatorDisabled as exc:
        raise HTTPException(status_code=409, detail="Importazione dal Wizards Locator spenta sul server (WIZARDS_LOCATOR_ENABLED)") from exc
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="Il Wizards Locator non ha risposto come previsto") from exc
    report = wizards_locator.import_events(events, db, city)
    return LocatorImportOut(fetched=report.fetched, created=report.created, updated=report.updated,
                            cancelled=report.cancelled, skipped=report.skipped, stores_created=report.stores_created)


@router.get("/users", response_model=list[UserOut])
def list_users(
    limit: int = Query(default=500, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[User]:
    return db.scalars(select(User).order_by(User.created_at.desc()).limit(limit).offset(offset)).all()


@router.get("/tournaments", response_model=list[TournamentOut])
def list_all_tournaments(
    limit: int = Query(default=500, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[TournamentOut]:
    tournaments = db.scalars(
        select(Tournament).order_by(Tournament.created_at.desc()).limit(limit).offset(offset)
    ).all()
    counts = dict(db.execute(
        select(Registration.tournament_id, func.count(Registration.id))
        .where(Registration.tournament_id.in_([t.id for t in tournaments]), counts_as_registered())
        .group_by(Registration.tournament_id)
    ).all()) if tournaments else {}
    return [
        TournamentOut.model_validate(tournament).model_copy(
            update={"registered_players": counts.get(tournament.id, 0)}
        )
        for tournament in tournaments
    ]


@router.get("/payments", response_model=list[PaymentOut])
def list_payments(
    limit: int = Query(default=500, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[Payment]:
    return db.scalars(select(Payment).order_by(Payment.created_at.desc()).limit(limit).offset(offset)).all()



@router.get("/alerting")
def alerting_status(admin: User = Depends(require_admin)) -> dict:
    """Stato dei canali di alerting configurati."""
    from backend.app.core.alerting import alerting_enabled
    from backend.app.core.config import get_settings

    s = get_settings()
    return {
        "enabled": alerting_enabled(),
        "email": bool(s.alert_email),
        "telegram": bool(s.telegram_bot_token and s.telegram_chat_id),
        "watchdog_interval_secs": s.watchdog_interval_secs,
    }


@router.post("/alerting/test", status_code=200)
def test_alert(admin: User = Depends(require_admin)) -> dict:
    """Invia un alert di prova sui canali configurati (bypassa il throttle)."""
    from backend.app.core.alerting import alerting_enabled, send_alert

    if not alerting_enabled():
        raise HTTPException(status_code=400, detail="Nessun canale di alerting configurato")
    sent = send_alert(
        f"test:{datetime.utcnow().isoformat()}",  # chiave unica → mai throttled
        "Alert di prova",
        f"Test richiesto da {admin.email}. Se lo ricevi, l'alerting funziona.",
        level="info",
    )
    return {"status": "sent" if sent else "suppressed"}


@router.post("/organizers", response_model=UserOut)
def enable_organizer(
    payload: AdminOrganizerIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> User:
    """Abilita un account a organizzare. Se l'aveva chiesto dal suo profilo, la
    richiesta si chiude."""
    user = db.scalar(select(User).where(User.email == payload.email.lower(), User.is_active.is_(True)))
    if not user:
        raise HTTPException(status_code=404, detail="Nessun account con questa email: deve prima registrarsi")
    make_organizer(user, admin, db)
    db.refresh(user)
    return user


@router.get("/organizers", response_model=list[AdminOrganizerOut])
def list_organizers(
    limit: int = Query(default=500, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[AdminOrganizerOut]:
    """Chi può organizzare, con quanti tornei ha creato. Serve anche a ritrovare chi
    si era scelto il ruolo da solo, quando la registrazione lo permetteva."""
    people = db.scalars(
        select(User)
        .where(User.role == UserRole.ORGANIZER, User.is_active.is_(True),
               User.email != wizards_locator.IMPORT_USER_EMAIL)
        .order_by(func.lower(User.display_name), User.id).limit(limit).offset(offset)
    ).all()
    counts = {
        organizer_id: (created, still_open or 0)
        for organizer_id, created, still_open in db.execute(
            select(Tournament.organizer_id, func.count(Tournament.id),
                   func.sum(case((open_tournaments(), 1), else_=0)))
            .where(Tournament.organizer_id.in_([p.id for p in people]))
            .group_by(Tournament.organizer_id)
        )
    } if people else {}
    return [
        AdminOrganizerOut(id=p.id, email=p.email, display_name=p.display_name,
                          tournaments=counts.get(p.id, (0, 0))[0],
                          open_tournaments=counts.get(p.id, (0, 0))[1])
        for p in people
    ]


@router.delete("/organizers/{user_id}", response_model=UserOut)
def disable_organizer(
    user_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> User:
    """Riporta un organizzatore a giocatore. I tornei e il negozio restano; se
    torna organizzatore li ritrova. Le sue sessioni si chiudono, perché la pagina
    aperta crede ancora al ruolo di prima."""
    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=404, detail="Account non trovato")
    if user.role != UserRole.ORGANIZER:
        raise HTTPException(status_code=409, detail="Questo account non è un organizzatore")
    if only_organizer_of_open_tournaments(user, db):
        raise HTTPException(
            status_code=409,
            detail="Ha tornei aperti che nessun altro gestisce: prima vanno conclusi, annullati o affidati a un altro organizzatore",
        )
    if only_owner_of_staffed_store(user, db):
        raise HTTPException(
            status_code=409,
            detail="È l'unico titolare di un negozio con altro staff: prima nominane un altro",
        )
    user.role = UserRole.PLAYER
    user.token_version = (user.token_version or 0) + 1
    db.commit()
    db.refresh(user)
    return user


@router.post("/accounts/delete", status_code=204)
def delete_account_on_request(
    payload: AdminAccountDeleteIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    """Elimina l'account di chi l'ha chiesto per email perché non riesce più ad
    accedere (elimina-account.html). Fa quello che farebbe da sé, rimborsi compresi.
    L'email sta nel corpo: negli indirizzi finirebbe nei registri."""
    from backend.app.routers.auth import delete_account

    user = db.scalar(select(User).where(User.email == payload.email.lower(), User.is_active.is_(True)))
    if not user:
        raise HTTPException(status_code=404, detail="Account non trovato")
    if user.role == UserRole.ADMIN:
        raise HTTPException(status_code=409, detail="L'account di un admin si elimina solo dal suo profilo")
    user_id, admin_id = user.id, admin.id
    delete_account(user, db)
    logger.info("Account %s eliminato su richiesta dall'admin %s", user_id, admin_id)


@router.post("/profiles", response_model=ProfileOut, status_code=201)
def create_managed_profile(
    payload: AdminProfileIn,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ProfileOut:
    """Crea il profilo di un minore per chi lo gestirà.

    Non si crea più da soli dal proprio profilo: il genitore apre una
    segnalazione al sito e arriva qui, così qualcuno guarda chi sta chiedendo
    cosa prima che nasca un account per un minore.
    """
    from backend.app.routers.auth import MAX_PROFILES, _profile_out

    guardian = db.scalar(select(User).where(User.email == payload.guardian_email.lower()))
    if not guardian:
        raise HTTPException(status_code=404, detail="Account non trovato")
    if guardian.guardian_id or guardian.is_guest:
        raise HTTPException(status_code=409, detail="Un profilo gestito non ne gestisce altri")
    quanti = db.scalar(
        select(func.count(User.id)).where(User.guardian_id == guardian.id, User.is_active.is_(True))
    ) or 0
    if quanti >= MAX_PROFILES:
        raise Problem(409, "Al massimo {n} profili per account", n=MAX_PROFILES)

    profile = User(
        email=f"profile-{uuid4().hex}@profiles.mull2five.invalid",
        display_name=payload.display_name.strip(),
        role=UserRole.PLAYER,
        password_hash=None,
        guardian_id=guardian.id,
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return _profile_out(profile, db)
