import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, joinedload, selectinload

from backend.app.core.cache import cache_invalidate
from backend.app.core.config import get_settings
from backend.app.core.limiter import (
    ACCESS_LIMIT,
    CONFIRMATIONS_PER_DAY,
    EMAIL_LINK_LIMIT,
    SIGNUP_LIMIT,
    allow,
    limiter,
)
from backend.app.core.lockout import is_locked, minutes_left, record_failed
from backend.app.core.lockout import reset as lockout_reset
from backend.app.core.problems import Problem
from backend.app.db import get_db
from backend.app.models import (
    DeviceToken,
    Notification,
    Organization,
    PlayerTag,
    PlayerTagAssignment,
    PushSubscription,
    Registration,
    RegistrationAnswer,
    RegistrationField,
    SavedDeck,
    StoreFollow,
    Suspension,
    Ticket,
    Tournament,
    User,
    UserIdentity,
)
from backend.app.schemas import (
    ChangeEmailIn,
    ChangePasswordIn,
    ConfirmEmailIn,
    ForgotPasswordIn,
    LanguageIn,
    LoginIn,
    ProfileOut,
    ResetPasswordIn,
    TokenOut,
    UserCreate,
    UserOut,
)
from backend.app.security import (
    account_or_ip,
    create_access_token,
    create_email_change_token,
    create_reset_token,
    get_current_user,
    hash_password,
    password_needs_rehash,
    signup_role,
    verify_email_change_token,
    verify_email_confirm_token,
    verify_password,
    verify_reset_token,
)
from backend.app.services import google_login
from backend.app.services.audit import forget_names
from backend.app.services.elo import my_elo
from backend.app.services.email import Sender, send_email
from backend.app.services.email_confirmation import greeting, mark_confirmed, send_confirmation
from backend.app.services.email_texts import speak, speak_to
from backend.app.services.registrations import leave_tournaments
from backend.app.services.stores import leave_stores

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger(__name__)


@router.post("/register", response_model=TokenOut, status_code=201)
@limiter.limit(SIGNUP_LIMIT)
def register(request: Request, payload: UserCreate, db: Session = Depends(get_db)) -> TokenOut:
    existing = db.scalar(select(User).where(User.email == payload.email.lower()))
    if existing:
        raise HTTPException(status_code=409, detail="Questa email ha già un account")
    if payload.age_confirmed is False:
        raise Problem(
            422,
            "Per aprire un account servono almeno {n} anni: un genitore può aggiungerti come profilo dal suo account.",
            n=get_settings().min_account_age,
        )
    if payload.terms_accepted is False:
        raise HTTPException(status_code=422, detail="Per aprire un account accetta i termini e l'informativa privacy")
    from backend.app.models import Organization
    default_org = db.scalar(select(Organization).where(Organization.is_default == True))  # noqa: E712
    user = User(
        email=payload.email.lower(),
        display_name=payload.display_name,
        role=signup_role(payload.role),
        password_hash=hash_password(payload.password),
        organization_id=default_org.id if default_org else None,
        terms_accepted_at=datetime.now(UTC) if payload.terms_accepted else None,
        language=payload.language,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    send_confirmation(db, user)
    return TokenOut(access_token=create_access_token(user))


@router.post("/login", response_model=TokenOut)
@limiter.limit(ACCESS_LIMIT)
def login(request: Request, payload: LoginIn, db: Session = Depends(get_db)) -> TokenOut:
    email = payload.email.lower()

    if is_locked(email):
        raise Problem(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Troppe password sbagliate. Riprova tra {n} minuti, "
            "oppure entra con Google o scegli una password nuova con «Password dimenticata».",
            n=minutes_left(email),
        )

    user = db.scalar(select(User).where(User.email == email))
    if not user or not verify_password(payload.password, user.password_hash):
        record_failed(email)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Email o password non corretti")

    lockout_reset(email)   # reset contatore su login riuscito
    # Un hash fatto con meno giri di quelli attuali si rifà adesso, con la password in mano.
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
        db.commit()
    return TokenOut(access_token=create_access_token(user))


@router.post("/refresh", response_model=TokenOut)
@limiter.limit("30/minute", key_func=account_or_ip)
def refresh(request: Request, user: User = Depends(get_current_user)) -> TokenOut:
    """Un token nuovo al posto di uno ancora valido: chi usa il sito non deve
    rifare l'accesso, e un token rubato scade comunque presto."""
    if request.headers.get("X-Act-As"):
        raise HTTPException(status_code=400, detail="Il token si rinnova per il proprio account")
    return TokenOut(access_token=create_access_token(user))


@router.post("/logout-all")
def logout_everywhere(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict[str, str]:
    """Esce da tutti i dispositivi: i token già emessi smettono di valere."""
    user.token_version = (user.token_version or 0) + 1
    db.commit()
    return {"detail": "Sei uscito da tutti i dispositivi."}


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    return user


@router.put("/me/language", status_code=204)
def set_language(
    request: Request, payload: LanguageIn,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> None:
    """In che lingua scrivergli. La dicono il sito e l'app, quando cambia."""
    if request.headers.get("X-Act-As"):
        raise HTTPException(status_code=400, detail="Si cambia dal proprio account, non da un profilo gestito")
    if user.language != payload.language:
        user.language = payload.language
        db.commit()


@router.post("/forgot-password")
@limiter.limit(EMAIL_LINK_LIMIT)
def forgot_password(
    request: Request, payload: ForgotPasswordIn, db: Session = Depends(get_db)
) -> dict[str, str]:
    """Invia un'email con il link di reset. Risponde sempre 200 per non
    rivelare se l'email è registrata (user enumeration)."""
    settings = get_settings()
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if user and user.is_active:
        token = create_reset_token(user)
        reset_url = f"{str(settings.frontend_url).rstrip('/')}/reset-password.html?token={token}"
        say = speak(user.language or payload.language)
        send_email(
            user.email,
            say("Mull2Five — Reimposta la tua password"),
            "\n\n".join((
                greeting(user, say),
                say("per reimpostare la password apri questo link (valido 30 minuti):") + f"\n{reset_url}",
                say("Se non hai richiesto tu il reset, ignora questa email."),
            )),
            sender=Sender.ACCOUNT,
        )
    return {"detail": "Se l'email è registrata, ti abbiamo mandato un link per scegliere una password nuova."}


@router.post("/reset-password")
@limiter.limit(ACCESS_LIMIT)
def reset_password(
    request: Request, payload: ResetPasswordIn, db: Session = Depends(get_db)
) -> dict[str, str]:
    checked = verify_reset_token(payload.token)
    if not checked:
        raise HTTPException(status_code=400, detail="Il link non è valido o è scaduto: chiedine uno nuovo.")
    user_id, version = checked
    user = db.get(User, user_id)
    # Il link vale una volta sola: dopo il cambio la versione dei token è un'altra.
    if not user or not user.is_active or version != (user.token_version or 0):
        raise HTTPException(status_code=400, detail="Il link non è valido o è scaduto: chiedine uno nuovo.")
    user.password_hash = hash_password(payload.new_password)
    user.token_version = (user.token_version or 0) + 1   # fuori chi aveva la sessione aperta
    mark_confirmed(db, user)   # il link è arrivato alla sua casella
    db.commit()
    lockout_reset(user.email)   # sblocca eventuale lockout precedente
    return {"detail": "Password aggiornata. Ora puoi accedere."}


def _own_account_with_password(request: Request, user: User, password: str) -> None:
    """Password ed email si cambiano dal proprio account, e chi le cambia dice
    la password di adesso: una sessione rubata da sola non basta. Gli errori
    contano come i tentativi sbagliati del login."""
    if request.headers.get("X-Act-As"):
        raise HTTPException(status_code=400, detail="Si cambia dal proprio account, non da un profilo gestito")
    if not user.password_hash:
        raise HTTPException(
            status_code=409,
            detail="L'account non ha ancora una password: sceglila prima con il link che arriva per email",
        )
    if is_locked(user.email):
        raise Problem(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Troppe password sbagliate. Riprova tra {n} minuti, "
            "oppure scegline una nuova con «Password dimenticata».",
            n=minutes_left(user.email),
        )
    if not verify_password(password, user.password_hash):
        record_failed(user.email)
        raise HTTPException(status_code=400, detail="La password attuale non è corretta")


@router.post("/me/password")
@limiter.limit("5/minute", key_func=account_or_ip)
def change_password(
    request: Request, payload: ChangePasswordIn,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> dict[str, str]:
    """Una password nuova, da dentro l'account. Gli altri dispositivi escono
    (come col reset); questo resta dentro con il token che riceve."""
    _own_account_with_password(request, user, payload.current_password)
    user.password_hash = hash_password(payload.new_password)
    user.token_version = (user.token_version or 0) + 1
    db.commit()
    lockout_reset(user.email)
    return {"access_token": create_access_token(user), "token_type": "bearer",
            "detail": "Password aggiornata: gli altri dispositivi sono stati disconnessi."}


@router.post("/me/email")
@limiter.limit("3/minute", key_func=account_or_ip)
def change_email(
    request: Request, payload: ChangeEmailIn,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> dict[str, str]:
    """Chiede di cambiare email. Il cambio vale solo dopo il clic sul link che arriva alla casella nuova.
    Altrimenti chiunque avesse una sessione aperta potrebbe portarsi via
    l'account, e un'email altrui diventerebbe sua anche per l'accesso con Google."""
    _own_account_with_password(request, user, payload.password)
    new_email = payload.new_email.lower()
    if new_email == user.email:
        raise HTTPException(status_code=400, detail="È già la tua email")
    if db.scalar(select(User.id).where(User.email == new_email)):
        raise HTTPException(status_code=409, detail="Questa email è già usata da un altro account")
    token = create_email_change_token(user, new_email)
    url = f"{str(get_settings().frontend_url).rstrip('/')}/confirm-email.html?token={token}"
    say = speak_to(user)
    send_email(
        new_email,
        say("Mull2Five — Conferma la nuova email"),
        "\n\n".join((
            say("Ciao {nome},", nome=user.display_name),
            say("per usare questo indirizzo sul tuo account Mull2Five apri il link (valido 24 ore):") + f"\n{url}",
            say("Finché non lo apri resta l'email di prima. Se non hai chiesto tu il cambio, ignora questa email."),
        )),
        sender=Sender.ACCOUNT,
    )
    return {"detail": "Ti abbiamo mandato un link alla nuova email: il cambio vale quando lo apri."}


@router.post("/confirm-email")
@limiter.limit(ACCESS_LIMIT)
def confirm_email(request: Request, payload: ConfirmEmailIn, db: Session = Depends(get_db)) -> dict[str, str]:
    """Il clic su uno dei due link: quello della registrazione, che conferma
    l'indirizzo, o quello della nuova casella, da cui l'account usa quell'email.
    Il secondo vale una volta sola, perché porta l'email di prima. All'indirizzo
    vecchio arriva un avviso: se il cambio non l'ha chiesto chi lo legge, lo sa."""
    signup = verify_email_confirm_token(payload.token)
    if signup:
        user = db.get(User, signup[0])
        if not user or not user.is_active or user.email != signup[1]:
            raise HTTPException(status_code=400, detail="Link non valido o scaduto")
        mark_confirmed(db, user)
        db.commit()
        return {"detail": "Email confermata: da adesso ti scriviamo dei tuoi tornei."}
    checked = verify_email_change_token(payload.token)
    user = db.get(User, checked[0]) if checked else None
    if not checked or not user or not user.is_active or user.email != checked[1]:
        raise HTTPException(status_code=400, detail="Link non valido o scaduto")
    old_email, new_email = checked[1], checked[2]
    if db.scalar(select(User.id).where(User.email == new_email)):
        raise HTTPException(status_code=409, detail="Questa email è già usata da un altro account")
    user.email = new_email
    mark_confirmed(db, user)
    db.commit()
    lockout_reset(old_email)
    say = speak_to(user)
    send_email(
        old_email,
        say("Mull2Five — La tua email è cambiata"),
        "\n\n".join((
            say("Ciao {nome},", nome=user.display_name),
            say("da adesso il tuo account Mull2Five usa l'email {email}: è con quella che si accede.",
                email=new_email),
            say("Se non sei stato tu, rispondi subito a questa email."),
        )),
        sender=Sender.ACCOUNT,
    )
    return {"detail": "Email aggiornata: da adesso accedi con quella nuova."}


@router.post("/me/confirm-email")
@limiter.limit("3/minute", key_func=account_or_ip)
def resend_confirmation(
    request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> dict[str, str]:
    """Rimanda il link che conferma l'email della registrazione."""
    if request.headers.get("X-Act-As"):
        raise HTTPException(status_code=400, detail="Si cambia dal proprio account, non da un profilo gestito")
    if user.email_confirmed:
        return {"detail": "La tua email è già confermata."}
    if not allow(f"{CONFIRMATIONS_PER_DAY}/day", "confirm-email", str(user.id)):
        raise HTTPException(status_code=429, detail="Per oggi ti abbiamo mandato il link abbastanza volte: "
                                                    "guarda anche nella posta indesiderata")
    if not send_confirmation(db, user):
        raise HTTPException(status_code=503, detail="In questo momento non riusciamo a mandare email: riprova più tardi")
    return {"detail": "Ti abbiamo mandato un link: aprilo per confermare la tua email."}


@router.get("/me/publisher-ids")
def my_publisher_ids(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict[str, str]:
    """L'ultimo ID presso l'editore usato per ogni gioco: l'iscrizione lo ripropone."""
    rows = db.execute(
        select(Tournament.game, Registration.wizards_account)
        .join(Tournament, Tournament.id == Registration.tournament_id)
        .where(Registration.player_id == user.id, Registration.wizards_account != "")
        .order_by(Registration.created_at, Registration.id)
    ).all()
    return {game: publisher_id for game, publisher_id in rows}


@router.get("/me/handles")
def my_handles(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict[str, str]:
    """L'ultimo nome in gioco usato su ogni piattaforma: l'iscrizione lo ripropone."""
    rows = db.execute(
        select(Tournament.online_platform, Registration.game_handle)
        .join(Tournament, Tournament.id == Registration.tournament_id)
        .where(Registration.player_id == user.id, Registration.game_handle != "")
        .order_by(Registration.created_at, Registration.id)
    ).all()
    return {platform: handle for platform, handle in rows}   # vince l'ultima iscrizione


@router.get("/me/export")
def export_my_data(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    """GDPR: esporta tutti i dati personali dell'utente in JSON."""
    profiles = db.scalars(select(User).where(User.guardian_id == user.id)).all()

    def registrations_of(player_id: int) -> list[dict]:
        registrations = db.scalars(
            select(Registration).where(Registration.player_id == player_id)
            .options(joinedload(Registration.tournament), joinedload(Registration.payment),
                     selectinload(Registration.decklists))
            .order_by(Registration.id)
        ).all()
        answers: dict[int, list[dict]] = {}
        for registration_id, question, value in db.execute(
            select(RegistrationAnswer.registration_id, RegistrationField.label, RegistrationAnswer.value)
            .join(RegistrationField, RegistrationField.id == RegistrationAnswer.field_id)
            .where(RegistrationAnswer.registration_id.in_([r.id for r in registrations]))
            .order_by(RegistrationField.position, RegistrationField.id)
        ):
            answers.setdefault(registration_id, []).append({"question": question, "answer": value})
        return [
            {
                "tournament_id": reg.tournament_id,
                "tournament": reg.tournament.name,
                "starts_on": reg.tournament.starts_on.isoformat(),
                "archetype": reg.archetype,
                "wizards_account": reg.wizards_account,
                "game_handle": reg.game_handle,
                "checked_in": reg.checked_in,
                "dropped": reg.dropped,
                "waitlisted": reg.waitlisted,
                "created_at": reg.created_at.isoformat(),
                "ticket": reg.entry_option.name if reg.entry_option else None,
                "answers": answers.get(reg.id, []),
                "decklists": [{"format": deck.format, "raw_text": deck.raw_text} for deck in reg.decklists],
                "payment": {
                    "provider": reg.payment.provider, "status": reg.payment.status,
                    "amount_cents": reg.payment.amount_cents, "currency": reg.payment.currency,
                    "created_at": reg.payment.created_at.isoformat(),
                    "paid_at": reg.payment.paid_at.isoformat() if reg.payment.paid_at else None,
                } if reg.payment else None,
            }
            for reg in registrations
        ]

    def tickets_of(opener_id: int) -> list[dict]:
        return [
            {"subject": ticket.subject, "scope": ticket.scope, "status": ticket.status,
             "created_at": ticket.created_at.isoformat(),
             "messages": [
                 {"from_me": message.author_id == opener_id, "body": message.body,
                  "created_at": message.created_at.isoformat()}
                 for message in ticket.messages
             ]}
            for ticket in db.scalars(
                select(Ticket).where(Ticket.opened_by_id == opener_id)
                .options(selectinload(Ticket.messages)).order_by(Ticket.id))
        ]

    def stores_about(person_id: int) -> dict:
        """Cosa hanno segnato i negozi. Il motivo di una sospensione lo dice il negozio, come a chi prova a iscriversi."""
        tags = db.execute(
            select(Organization.name, PlayerTag.name).join(PlayerTag, PlayerTag.organization_id == Organization.id)
            .join(PlayerTagAssignment, PlayerTagAssignment.tag_id == PlayerTag.id)
            .where(PlayerTagAssignment.user_id == person_id).order_by(PlayerTagAssignment.id))
        suspensions = db.execute(
            select(Organization.name, Suspension).join(Suspension, Suspension.organization_id == Organization.id)
            .where(Suspension.user_id == person_id).order_by(Suspension.id))
        return {
            "store_tags": [{"store": store, "tag": tag} for store, tag in tags],
            "suspensions": [
                {"store": store, "since": s.created_at.isoformat(), "until": s.ends_on.isoformat() if s.ends_on else None,
                 "lifted_at": s.lifted_at.isoformat() if s.lifted_at else None} for store, s in suspensions],
        }

    def decks_of(owner_id: int) -> list[dict]:
        return [
            {"name": deck.name, "game": deck.game, "format": deck.format, "archetype": deck.archetype,
             "raw_text": deck.raw_text, "updated_at": deck.updated_at.isoformat()}
            for deck in db.scalars(select(SavedDeck).where(SavedDeck.owner_id == owner_id))
        ]

    return {
        # I profili dei minori gestiti da questo account: i loro dati li esporta il genitore.
        "managed_profiles": [
            {
                "display_name": profile.display_name,
                "created_at": profile.created_at.isoformat(),
                "tournaments": list(db.scalars(
                    select(Registration.tournament_id).where(Registration.player_id == profile.id)
                )),
                "registrations": registrations_of(profile.id),
                "saved_decks": decks_of(profile.id),
                "tickets": tickets_of(profile.id),
                **stores_about(profile.id),
            }
            for profile in profiles
        ],
        "saved_decks": decks_of(user.id),
        "elo": my_elo(user, db).model_dump() if not user.guardian_id else None,
        "user": {
            "id": user.id,
            "email": user.email,
            "display_name": user.display_name,
            "role": user.role,
            "language": user.language,
            "created_at": user.created_at.isoformat(),
            "email_confirmed_at": user.email_confirmed_at.isoformat() if user.email_confirmed_at else None,
            "terms_accepted_at": user.terms_accepted_at.isoformat() if user.terms_accepted_at else None,
        },
        "linked_accounts": [
            {"provider": identity.provider, "email": identity.email,
             "linked_at": identity.created_at.isoformat()}
            for identity in db.scalars(select(UserIdentity).where(UserIdentity.user_id == user.id))
        ],
        "notifications": [
            {"kind": note.kind, "context": note.context, "title": note.title, "body": note.body,
             "detail": note.detail, "created_at": note.created_at.isoformat(),
             "read_at": note.read_at.isoformat() if note.read_at else None}
            for note in db.scalars(
                select(Notification).where(Notification.user_id == user.id).order_by(Notification.id))
        ],
        # I telefoni che Firebase sveglia: quando si sono registrati, non il token.
        "devices": [
            {"platform": device.platform, "registered_at": device.created_at.isoformat(),
             "last_seen_at": device.last_seen_at.isoformat()}
            for device in db.scalars(select(DeviceToken).where(DeviceToken.user_id == user.id))
        ],
        # I browser con le notifiche accese: lingua e data, non l'indirizzo.
        "browsers": [
            {"language": browser.lang, "registered_at": browser.created_at.isoformat()}
            for browser in db.scalars(select(PushSubscription).where(PushSubscription.user_id == user.id))
        ],
        "followed_stores": [
            {"store": name, "since": since.isoformat()}
            for name, since in db.execute(
                select(Organization.name, StoreFollow.created_at)
                .join(StoreFollow, StoreFollow.organization_id == Organization.id)
                .where(StoreFollow.user_id == user.id).order_by(StoreFollow.id))
        ],
        "registrations": registrations_of(user.id),
        "tickets": tickets_of(user.id),
        **stores_about(user.id),
    }


DELETED_NAME = "Utente eliminato"


def _erase(people: list[User], db: Session) -> None:
    """Toglie i dati di queste persone: un account coi profili dei suoi figli, o un profilo solo.
    I risultati restano nelle classifiche, senza nome."""
    ids = [person.id for person in people]
    # I registri dei tornei lo nominano ("Nome Cognome: 1 bye"). Prima di lasciarli:
    # un'iscrizione in calendario può sparire, e il torneo non si troverebbe più.
    forget_names(people, DELETED_NAME, db)
    # Prima i tornei in calendario, finché l'account è ancora il suo: il posto
    # torna agli altri e chi ha pagato chiede il rimborso.
    leave_tournaments(ids, db)
    # Le liste salvate sono solo sue: non servono a nessuna classifica.
    db.execute(delete(SavedDeck).where(SavedDeck.owner_id.in_(ids)))
    # Anche Google: l'account anonimo non si riapre, e la persona può registrarsi di nuovo.
    db.execute(delete(UserIdentity).where(UserIdentity.user_id.in_(ids)))
    # La campanella: dentro ci sono segnalazioni e annunci scritti per lei.
    db.execute(delete(Notification).where(Notification.user_id.in_(ids)))
    # E nessun telefono si sveglia più per un account che non c'è.
    db.execute(delete(DeviceToken).where(DeviceToken.user_id.in_(ids)))
    db.execute(delete(PushSubscription).where(PushSubscription.user_id.in_(ids)))
    db.execute(delete(StoreFollow).where(StoreFollow.user_id.in_(ids)))
    # Le etichette dei negozi su una persona che non c'è più, e perché era sospesa.
    db.execute(delete(PlayerTagAssignment).where(PlayerTagAssignment.user_id.in_(ids)))
    db.execute(update(Suspension).where(Suspension.user_id.in_(ids)).values(reason=""))
    # Le iscrizioni ai tornei giocati restano, ma senza dati personali: le
    # risposte ai moduli (un'allergia, per esempio) e gli ID, anche dei figli.
    played = select(Registration.id).where(Registration.player_id.in_(ids))
    db.execute(delete(RegistrationAnswer).where(RegistrationAnswer.registration_id.in_(played)))
    db.execute(update(Registration).where(Registration.player_id.in_(ids))
               .values(wizards_account="", game_handle=""))
    for person in people:
        # Il negozio nato da solo porta il suo nome: se non resta nessuno a
        # gestirlo, si chiude; altrimenti va avanti con lo staff.
        leave_stores(person, db)
        person.email = f"deleted-{person.id}@anon.invalid"
        person.display_name = DELETED_NAME
        person.password_hash = None
        person.email_confirmed_at = None
        person.language = None
        person.is_active = False
        person.guardian_id = None
        person.token_version = (person.token_version or 0) + 1
    db.commit()


def delete_account(user: User, db: Session) -> None:
    """GDPR: anonimizza l'account. I risultati storici dei tornei restano
    (integrità delle classifiche) ma senza dati personali. Lo chiamano chi
    elimina il suo e l'admin, per chi non riesce più ad accedere (admin.py)."""
    # I profili dei minori gestiti se ne vanno con l'account del genitore.
    _erase([user, *db.scalars(select(User).where(User.guardian_id == user.id))], db)
    # Le liste dei tornei in cache hanno ancora il nome del negozio chiuso, e la
    # sitemap la sua vecchia pagina.
    cache_invalidate("tournaments:")
    cache_invalidate("site:sitemap:")
    # I tornei in calendario di un negozio appena chiuso non li gestirà nessuno:
    # si annullano adesso, con rimborsi e avvisi. Se qualcosa si rompe l'account
    # è già eliminato, e ci riprova il giro dei dieci minuti (main.py).
    from backend.app.services.tournament_closing import cancel_closed_store_tournaments
    try:
        cancel_closed_store_tournaments(db)
    except Exception:  # noqa: BLE001
        db.rollback()
        logger.exception("Tornei del negozio chiuso non annullati: ci riprova il giro dei dieci minuti")


@router.delete("/me", status_code=200)
def delete_my_account(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict[str, str]:
    delete_account(user, db)
    return {"detail": "Account eliminato. I tuoi dati personali sono stati rimossi."}


# ── Età minima e profili dei minori ───────────────────────────


@router.get("/rules")
def account_rules() -> dict:
    """Le regole per aprire un account, per il modulo di registrazione."""
    return {"min_account_age": get_settings().min_account_age,
            # Il bottone "Accedi con Google" c'è solo se le credenziali sono impostate.
            "google_login": google_login.is_enabled()}


MAX_PROFILES = 10


def _profile_out(profile: User, db: Session) -> ProfileOut:
    played = db.scalar(select(func.count(Registration.id)).where(Registration.player_id == profile.id)) or 0
    return ProfileOut(id=profile.id, display_name=profile.display_name,
                      created_at=profile.created_at, registrations=played)


@router.get("/me/profiles", response_model=list[ProfileOut])
def my_profiles(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[ProfileOut]:
    """I profili che questo account gestisce: figli, ragazzi sotto l'età minima.

    Non si creano da qui: il genitore apre una segnalazione al sito e il profilo
    lo crea un admin (POST /api/admin/profiles). Chi lo gestisce lo iscrive, lo
    paga e ne segue i tornei come prima.
    """
    profiles = db.scalars(
        select(User).where(User.guardian_id == user.id, User.is_active.is_(True)).order_by(User.display_name)
    ).all()
    return [_profile_out(p, db) for p in profiles]


@router.delete("/me/profiles/{profile_id}", status_code=204)
def delete_profile(profile_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    """Sempre, anche a torneo in corso: è il diritto alla cancellazione, e per il figlio lo esercita il genitore."""
    profile = db.get(User, profile_id)
    if not profile or profile.guardian_id != user.id:
        raise HTTPException(status_code=404, detail="Profilo non trovato")
    _erase([profile], db)
