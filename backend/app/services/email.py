"""
email.py — L'invio delle email.

L'invio parte su un thread a parte: un server SMTP lento non deve far aspettare
chi si sta iscrivendo a un torneo. Nei test (EMAIL_ASYNC=false) si invia invece
subito, così quello che si verifica è successo davvero.

La coda sta in memoria: quando il sito si spegne, a ogni deploy, prima si finisce
di mandare (`finish_sending`, chiamata da main.py).
"""
import logging
import smtplib
import ssl
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from email.message import EmailMessage
from enum import StrEnum
from html import escape

from backend.app.core.alerting import send_alert
from backend.app.core.config import get_settings

logger = logging.getLogger(__name__)
# Una casella rotta fallisce a ogni email: basta saperlo una volta l'ora.
FAILURE_ALERT_SECS = 3600
# Poche email per volta: sono avvisi, non una newsletter.
_sender = ThreadPoolExecutor(max_workers=2, thread_name_prefix="email")
_queued: set[Future] = set()
# Render ne aspetta trenta fra l'avviso di spegnimento e la chiusura forzata.
SHUTDOWN_SECS = 20


class Sender(StrEnum):
    """Da quale casella parte un'email: chi risponde scrive a quella."""
    ACCOUNT = "account"      # accesso: reset password, invito a sceglierla
    PAYMENTS = "payments"    # pagamenti: ricevuta, posto da pagare dalla lista d'attesa
    GENERAL = "general"      # tutto il resto: iscrizioni, turni, annunci, promemoria


@dataclass(frozen=True)
class _Mailbox:
    from_email: str
    username: str | None
    password: str | None


def _mailbox(sender: Sender) -> _Mailbox:
    settings = get_settings()
    general = _Mailbox(settings.smtp_from_email, settings.smtp_username, settings.smtp_password)
    own = {
        Sender.ACCOUNT: (settings.smtp_account_from_email, settings.smtp_account_username,
                         settings.smtp_account_password),
        Sender.PAYMENTS: (settings.smtp_payments_from_email, settings.smtp_payments_username,
                          settings.smtp_payments_password),
    }.get(sender)
    if not own or not own[0]:
        return general
    from_email, username, password = own
    if username:
        return _Mailbox(from_email, username, password)
    return _Mailbox(from_email, general.username, general.password)


def _deliver(message: EmailMessage, mailbox: _Mailbox) -> None:
    settings = get_settings()
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            if settings.smtp_use_tls:
                # Con il contesto di default il certificato si controlla: senza, la
                # password della casella andava a chiunque rispondesse al suo posto.
                smtp.starttls(context=ssl.create_default_context())
            if mailbox.username and mailbox.password:
                smtp.login(mailbox.username, mailbox.password)
            smtp.send_message(message)
    except smtplib.SMTPRecipientsRefused:
        # L'indirizzo è sbagliato, la casella funziona: nessun avviso. L'errore
        # contiene l'indirizzo, che è di una persona: qui non si scrive.
        logger.warning("Destinatario rifiutato dal server di %s", mailbox.from_email)
    except OSError as exc:      # server giù, timeout, credenziali rifiutate
        logger.warning("Email non inviata da %s: %s", mailbox.from_email, exc)
        # Una casella che non manda è un reset password che non arriva, e
        # nessuno se ne accorge: lo si dice, su Telegram e non per email (che
        # passerebbe dalla stessa casella). Il destinatario resta fuori: è di
        # un giocatore, e non serve a capire il guasto.
        send_alert(
            f"email-failed:{mailbox.from_email}",
            f"Email non partite da {mailbox.from_email}",
            f"{type(exc).__name__}: {exc}",
            email=False, throttle_secs=FAILURE_ALERT_SECS,
        )


def send_email(
    to_email: str, subject: str, body: str, html_body: str | None = None,
    sender: Sender = Sender.GENERAL,
) -> bool:
    """Mette l'email in coda (o la manda subito nei test). Vero se c'è qualcosa da mandare."""
    settings = get_settings()
    if not settings.smtp_host:
        return False
    # Ospiti, profili dei minori e account eliminati hanno un indirizzo finto
    # (.invalid): a quelli non si scrive.
    if to_email.lower().endswith(".invalid"):
        return False

    mailbox = _mailbox(sender)
    message = EmailMessage()
    message["From"] = mailbox.from_email
    message["To"] = to_email
    message["Subject"] = subject
    message.set_content(body)
    if html_body:
        message.add_alternative(html_body, subtype="html")

    if settings.email_async:
        queued = _sender.submit(_deliver, message, mailbox)
        _queued.add(queued)
        queued.add_done_callback(_queued.discard)
    else:
        _deliver(message, mailbox)
    return True


def finish_sending(timeout: float = SHUTDOWN_SECS) -> int:
    """Aspetta che la coda si svuoti. Quante ne restano fuori: un server di posta
    lento non può tenere acceso il sito, ma si deve sapere."""
    left = len(wait(set(_queued), timeout=timeout).not_done)
    if left:
        logger.error("Il sito si spegne con %d email ancora da mandare: vanno perse", left)
    return left


def event_announcement_html(event_name: str, title: str, body: str) -> str:
    """L'annuncio in una email leggibile. Il testo lo scrive l'organizzatore, e
    finisce dentro l'HTML: va passato da escape, non incollato."""
    escaped_body = escape(body)
    escaped_title = escape(title)
    escaped_event = escape(event_name)
    return f"""\
<!doctype html>
<html>
  <body style="margin:0;background:#0d0d0f;color:#f5efe0;font-family:Arial,sans-serif;">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#0d0d0f;padding:24px;">
      <tr>
        <td>
          <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:640px;margin:auto;background:#1e1d1a;border:1px solid #3a352d;border-radius:8px;">
            <tr>
              <td style="padding:24px;">
                <p style="margin:0 0 8px;color:#9a9aa5;font-size:12px;font-weight:bold;letter-spacing:.08em;text-transform:uppercase;">Mull2Five</p>
                <h1 style="margin:0 0 8px;font-size:24px;line-height:1.2;">{escaped_title}</h1>
                <p style="margin:0 0 20px;color:#9a9aa5;">{escaped_event}</p>
                <div style="font-size:16px;line-height:1.55;white-space:pre-wrap;">{escaped_body}</div>
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>"""
