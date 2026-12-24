"""
email_confirmation.py — L'email di un account è di chi l'ha aperto?

Fino al 22/12/2026 ci si registrava con qualsiasi indirizzo, anche di un altro, e
il sito gli scriveva. Ora alla registrazione parte un link. L'account funziona
subito, perché chi si iscrive in negozio dal QR non può restare fuori se l'email
tarda; ma finché nessuno apre il link dei tornei lo avvisa solo la campanella
(services/recipients.py).

L'indirizzo è confermato anche da chi arriva per un'altra strada che passa dalla
sua casella: la password scelta col link, il cambio di email, Google.
"""
from datetime import UTC, datetime

from sqlalchemy import delete
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.models import Notification, User
from backend.app.security import create_email_confirm_token
from backend.app.services.email import Sender, send_email
from backend.app.services.email_texts import Say, speak_to
from backend.app.services.inbox import notify

BELL = "confirm_email"
ACCOUNT_URL = "/account.html"


def greeting(user: User, say: Say) -> str:
    """Il nome solo a chi ha confermato: lo sceglie chi si registra, e in una email
    a un indirizzo altrui diventerebbe un testo a piacere spedito dal sito."""
    return say("Ciao {nome},", nome=user.display_name) if user.email_confirmed else say("Ciao,")


def send_confirmation(db: Session, user: User) -> bool:
    """Manda il link, e lo ricorda nella campanella. Falso se non è partito niente."""
    if user.email_confirmed:
        return False
    url = (f"{str(get_settings().frontend_url).rstrip('/')}/confirm-email.html"
           f"?token={create_email_confirm_token(user)}")
    say = speak_to(user)
    sent = send_email(
        user.email,
        say("Mull2Five — Conferma la tua email"),
        "\n\n".join((
            greeting(user, say),
            say("per confermare che questo indirizzo è tuo apri il link (valido 7 giorni):") + f"\n{url}",
            say("Da lì in poi ti scriviamo anche per email dei tuoi tornei: promemoria, posti che "
                "si liberano, annunci. L'account intanto funziona già."),
            say("Se non hai aperto tu un account su Mull2Five, ignora questa email."),
        )),
        sender=Sender.ACCOUNT,
    )
    if sent:
        _clear_bell(db, user)
        notify(db, [user.id], BELL, context=user.email, url=ACCOUNT_URL)
    return sent


def mark_confirmed(db: Session, user: User) -> None:
    """L'indirizzo è suo. Il commit lo fa chi chiama."""
    if user.email_confirmed_at is None:
        user.email_confirmed_at = datetime.now(UTC)
        _clear_bell(db, user)


def _clear_bell(db: Session, user: User) -> None:
    db.execute(delete(Notification).where(Notification.user_id == user.id, Notification.kind == BELL))
