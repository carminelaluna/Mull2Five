"""
notifications.py — Le email che il torneo manda da solo.

Iscrizione confermata, abbinamenti pronti, torneo avviato, pagamento
incassato. Le rotte chiamano queste funzioni e basta: non aspettano niente e
non devono proteggersi da niente, perché a mandare davvero è send_email, che
usa un suo thread e tiene per sé i guai di SMTP (email.py).

C'era un giro in più — le email passavano da un executor di asyncio preso con
get_event_loop() — che dentro una rotta sincrona, cioè in un thread del pool di
FastAPI, sollevava RuntimeError: nessuna email partiva, e i chiamanti lo
ingoiavano. Da qui in poi si manda e si prova con un test (test_notifications).

Dal 25/11/2026 ognuna resta anche nello storico della campanella (inbox.py),
prima di guardare se le email del torneo sono accese: quell'interruttore spegne
le email, non la campanella. Le email partono solo per chi ha aperto il suo
account (recipients.py), la campanella per tutti.
"""
import logging
from collections import defaultdict
from collections.abc import Callable
from typing import TYPE_CHECKING

from sqlalchemy.orm import object_session

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from backend.app.models import Registration, Ticket, Tournament, User

from backend.app.core.config import get_settings
from backend.app.models import TournamentStatus
from backend.app.services.email import Sender, event_announcement_html, send_email
from backend.app.services.inbox import TICKETS_URL, event_url, live_url, notify
from backend.app.services.recipients import reachable

logger = logging.getLogger(__name__)


# ── Template helpers ─────────────────────────────────


def _registration_confirmed(player_name: str, tournament: "Tournament") -> tuple[str, str, str]:
    subject = f"Iscrizione confermata — {tournament.name}"
    body = (
        f"Ciao {player_name},\n\n"
        f"La tua iscrizione a {tournament.name} è stata confermata.\n\n"
        f"Data: {tournament.starts_on.strftime('%d/%m/%Y') if tournament.starts_on else 'TBD'}\n"
        f"Formato: {tournament.format}\n"
        f"Luogo: {tournament.place or 'TBD'}\n\n"
        f"Buona fortuna!\n\nMull2Five"
    )
    html = event_announcement_html(tournament.name, "Iscrizione confermata ✓", body)
    return subject, body, html


def _pairings_ready(player_name: str, tournament: "Tournament", round_number: int) -> tuple[str, str, str]:
    subject = f"Round {round_number} — {tournament.name}"
    body = (
        f"Ciao {player_name},\n\n"
        f"Gli abbinamenti del Round {round_number} di {tournament.name} sono pronti.\n"
        f"Controlla i pairings sul sito e siediti al tuo tavolo.\n\n"
        f"In bocca al lupo!\n\nMull2Five"
    )
    html = event_announcement_html(tournament.name, f"Round {round_number} — Abbinamenti pronti", body)
    return subject, body, html


def _tournament_started(player_name: str, tournament: "Tournament") -> tuple[str, str, str]:
    subject = f"Il torneo è iniziato — {tournament.name}"
    body = (
        f"Ciao {player_name},\n\n"
        f"{tournament.name} è ufficialmente iniziato.\n"
        f"Assicurati di avere la tua decklist con te.\n\n"
        f"Mull2Five"
    )
    html = event_announcement_html(tournament.name, "Il torneo è iniziato!", body)
    return subject, body, html


def _payment_confirmed(player_name: str, tournament: "Tournament", amount: float) -> tuple[str, str, str]:
    subject = f"Pagamento confermato — {tournament.name}"
    body = (
        f"Ciao {player_name},\n\n"
        f"Il tuo pagamento di €{amount:.2f} per {tournament.name} è stato ricevuto.\n\n"
        f"Mull2Five"
    )
    html = event_announcement_html(tournament.name, "Pagamento confermato ✓", body)
    return subject, body, html


def _tournament_cancelled(
    player_name: str, tournament: "Tournament", refund: str | None, amount: float,
) -> tuple[str, str, str]:
    subject = f"Torneo annullato — {tournament.name}"
    giorno = f" del {tournament.starts_on.strftime('%d/%m/%Y')}" if tournament.starts_on else ""
    body = (
        f"Ciao {player_name},\n\n"
        f"il negozio ha annullato {tournament.name}{giorno}: il torneo non si gioca.\n\n"
    )
    if refund == "refunded":
        body += (f"Avevi pagato €{amount:.2f}: il rimborso è partito e torna sul metodo con cui "
                 "avevi pagato. Possono volerci alcuni giorni prima che tu lo veda.\n\n")
    elif refund == "requested":
        body += (f"Avevi pagato €{amount:.2f}: la richiesta di rimborso è registrata, e la quota "
                 "te la restituisce il negozio. Per qualsiasi cosa, scrivi a chi organizza.\n\n")
    else:
        body += "Non devi fare niente.\n\n"
    body += "Mull2Five"
    html = event_announcement_html(tournament.name, "Torneo annullato", body)
    return subject, body, html


# ── Funzioni pubbliche chiamate dai router ────────────


def notify_registration_confirmed(registration: "Registration") -> None:
    tournament = registration.tournament
    if tournament:
        notify(object_session(registration), [registration.player_id],
               "waitlisted" if registration.waitlisted else "registered",
               context=tournament.name, url=event_url(tournament.id))
    if not reachable([registration]):
        return
    if not tournament or not getattr(tournament, "email_notifications_enabled", False):
        return
    subject, body, html = _registration_confirmed(
        registration.player.display_name, tournament
    )
    send_email(registration.player.email, subject, body, html)


def notify_pairings_ready(tournament: "Tournament", round_number: int, registrations: list) -> None:
    notify(object_session(tournament), [reg.player_id for reg in registrations], "pairings",
           context=tournament.name, detail=str(round_number), url=live_url(tournament.id))
    if not getattr(tournament, "email_notifications_enabled", False):
        return
    for reg in reachable(registrations):
        subject, body, html = _pairings_ready(reg.player.display_name, tournament, round_number)
        send_email(reg.player.email, subject, body, html)


def notify_result_to_confirm(pairing, reporter_registration_id: int) -> None:
    """Un giocatore ha segnato il risultato: l'avversario lo conferma o lo rifiuta.
    Solo campanella (e telefono): un'email per ogni match sarebbe troppo."""
    opponent = pairing.player_b if reporter_registration_id == pairing.player_a_registration_id else pairing.player_a
    if not opponent:
        return
    round_ = pairing.round
    notify(object_session(pairing), [opponent.player_id], "result_to_confirm",
           context=round_.tournament.name, detail=str(round_.number), url=live_url(round_.tournament_id))


def notify_tournament_started(tournament: "Tournament", registrations: list) -> None:
    notify(object_session(tournament), [reg.player_id for reg in registrations], "started",
           context=tournament.name, url=live_url(tournament.id))
    if not getattr(tournament, "email_notifications_enabled", False):
        return
    for reg in reachable(registrations):
        subject, body, html = _tournament_started(reg.player.display_name, tournament)
        send_email(reg.player.email, subject, body, html)


def notify_tournament_cancelled(
    tournament: "Tournament", notices: list[tuple["Registration", str | None, float]],
) -> None:
    """Il torneo è stato annullato: lo dice a ognuno, con cosa succede alla sua
    quota ("refunded", "requested" o None se non aveva pagato). Parte anche con
    le email del torneo spente, come la ricevuta: ci sono di mezzo dei soldi, e
    chi viene apposta deve saperlo."""
    by_refund: dict[str, list[int]] = defaultdict(list)
    for reg, refund, _ in notices:
        by_refund[refund or ""].append(reg.player_id)
    for refund, players in by_refund.items():
        notify(object_session(tournament), players, "cancelled",
               context=tournament.name, detail=refund, url=event_url(tournament.id))
    told = {reg.id for reg in reachable(reg for reg, _, _ in notices)}
    for reg, refund, amount in notices:
        if reg.id not in told:
            continue
        subject, body, html = _tournament_cancelled(reg.player.display_name, tournament, refund, amount)
        send_email(reg.player.email, subject, body, html, sender=Sender.PAYMENTS)


def deletion_notice(tournament: "Tournament", registrations: list["Registration"]) -> Callable[["Session"], None]:
    """L'avviso per un torneo che si cancella del tutto, da mandare a cancellazione
    fatta. La campanella non porta da nessuna parte: la pagina non c'è più."""
    name, players = tournament.name, [reg.player_id for reg in registrations]
    emails = [(reg.player.email, *_tournament_cancelled(reg.player.display_name, tournament, None, 0.0))
              for reg in reachable(registrations)]

    def send(db: "Session") -> None:
        notify(db, players, "cancelled", context=name)
        for address, subject, body, html in emails:
            send_email(address, subject, body, html)
    return send


def _when_and_where(tournament: "Tournament") -> str:
    """"20/12/2026 · 20:30 · Negozio": senza parole, così si legge in ogni lingua
    anche da un'app vecchia, che il tipo "changed" non lo conosce."""
    place = tournament.online_platform if tournament.is_online else tournament.place
    return " · ".join(part for part in (
        tournament.starts_on.strftime("%d/%m/%Y"), tournament.start_time or "", place or "") if part)


def notify_tournament_changed(tournament: "Tournament", registrations: list["Registration"]) -> None:
    """Sono cambiati data, ora o luogo: lo si dice a chi è iscritto o aspetta un
    posto. L'email parte anche con quelle del torneo spente, come per l'annullamento:
    chi non la vede si presenta il giorno sbagliato."""
    where = _when_and_where(tournament)
    notify(object_session(tournament), [reg.player_id for reg in registrations], "changed",
           context=tournament.name, body=where, url=event_url(tournament.id))
    for reg in reachable(registrations):
        body = (f"Ciao {reg.player.display_name},\n\n"
                f"chi organizza ha cambiato data, ora o luogo di {tournament.name}. Adesso è:\n\n"
                f"{where}\n\n"
                "Se non puoi più venire, annulla l'iscrizione dalla pagina del torneo.\n\nMull2Five")
        html = event_announcement_html(tournament.name, "Data, ora o luogo cambiati", body)
        send_email(reg.player.email, f"Cambiamento — {tournament.name}", body, html)


def notify_removed(tournament: "Tournament", registrations: list["Registration"], erased: bool = False) -> None:
    """Chi organizza li ha tolti dal torneo: prima lo scoprivano sul posto.

    A torneo iniziato chi era dentro è ritirato, non cancellato: resta in
    classifica con i risultati che ha fatto, e l'avviso lo dice. Con `erased`
    l'iscrizione non c'è più, anche a torneo iniziato."""
    started = not erased and tournament.status not in {TournamentStatus.DRAFT, TournamentStatus.PUBLISHED}
    withdrawn = [reg for reg in registrations if started and not reg.waitlisted]
    removed = [reg for reg in registrations if reg not in withdrawn]
    _tell_left_out(tournament, withdrawn, "withdrawn", "Ritiro dal torneo",
                   f"chi organizza {tournament.name} ti ha ritirato: dal prossimo turno non hai più un tavolo.\n"
                   "I risultati già fatti restano in classifica.")
    _tell_left_out(tournament, removed, "removed", "Non sei più iscritto",
                   f"chi organizza {tournament.name} ti ha tolto dal torneo: non risulti più iscritto.")


def _tell_left_out(tournament: "Tournament", registrations: list["Registration"], kind: str,
                   title: str, reason: str) -> None:
    if not registrations:
        return
    notify(object_session(tournament), [reg.player_id for reg in registrations], kind,
           context=tournament.name, url=event_url(tournament.id))
    if not getattr(tournament, "email_notifications_enabled", False):
        return
    for reg in reachable(registrations):
        body = (f"Ciao {reg.player.display_name},\n\n{reason}\n"
                "Se pensi che sia un errore, scrivi a chi organizza.\n\nMull2Five")
        html = event_announcement_html(tournament.name, title, body)
        send_email(reg.player.email, f"{title} — {tournament.name}", body, html)


def notify_never_started(tournament: "Tournament", managers: list["User"]) -> None:
    """Domani il sito chiude un torneo che nessuno ha avviato (never_started.py). Parte
    anche con le email del torneo spente: quelle sono per i giocatori."""
    notify(object_session(tournament), [user.id for user in managers], "not_started",
           context=tournament.name, url=event_url(tournament.id))
    for user in managers:
        if not user.email:
            continue
        body = (f"Ciao {user.display_name},\n\n"
                f"{tournament.name} era in programma il {tournament.starts_on:%d/%m/%Y}, e su Mull2Five non è "
                "mai stato avviato.\n\n"
                "Si è giocato altrove? Non devi fare niente: domani il sito lo mette fra i conclusi. Le quote "
                "restano dove sono, e ai giocatori non arriva niente. Se non ha iscritti, lo annulla.\n\n"
                "Non si è giocato? Eliminalo dal back-office: gli iscritti ricevono l'avviso, e chi ha pagato "
                "riceve il rimborso.\n\n"
                "Si gioca un altro giorno? Cambia la data.\n\n"
                f"{site_page('organizer.html')}\n\nMull2Five")
        send_email(user.email, f"Mai avviato — {tournament.name}", body,
                   event_announcement_html(tournament.name, "Non è mai stato avviato", body))


def _ticket_opened(recipient_name: str, ticket: "Ticket", page: str) -> tuple[str, str, str]:
    opener = ticket.opened_by.display_name if ticket.opened_by else "Un giocatore"
    about = f"sul torneo {ticket.tournament.name}" if ticket.tournament else "per chi tiene il sito"
    # L'oggetto lo scrive il giocatore e va nell'intestazione dell'email, dove un
    # a capo non può stare (EmailMessage solleva): lo si tiene su una riga.
    title = " ".join(ticket.subject.split())
    first = ticket.messages[0].body if ticket.messages else ""
    subject = f"Nuova segnalazione: {title}"
    body = (
        f"Ciao {recipient_name},\n\n"
        f"{opener} ha aperto una segnalazione {about}.\n\n"
        f"{title}\n\n{first}\n\n"
        f"La leggi e rispondi da Segnalazioni, scheda Ricevute: {page}\n\n"
        "Mull2Five"
    )
    context = ticket.tournament.name if ticket.tournament else "Segnalazione al sito"
    html = event_announcement_html(context, "Nuova segnalazione", body)
    return subject, body, html


def notify_ticket_opened(ticket: "Ticket", recipients: list["User"], page: str) -> None:
    """Una segnalazione nuova: lo si dice a chi la deve leggere, che sennò lo
    scopre solo aprendo la pagina. Parte anche con le email del torneo spente:
    quelle sono per i giocatori, questa è posta per chi organizza."""
    notify(object_session(ticket), [user.id for user in recipients], "ticket_new",
           context=ticket.tournament.name if ticket.tournament else "", title=ticket.subject,
           body=ticket.messages[0].body if ticket.messages else "", url=TICKETS_URL)
    for user in recipients:
        if user.email:
            subject, body, html = _ticket_opened(user.display_name, ticket, page)
            send_email(user.email, subject, body, html)


def notify_ticket_reply(ticket: "Ticket", body: str, recipients: list["User"]) -> None:
    """Una risposta: solo nella campanella. Chi ha aperto la segnalazione la
    aspetta, e prima lo scopriva solo riaprendo la pagina; niente email, che
    per una conversazione sarebbero una per messaggio."""
    notify(object_session(ticket), [user.id for user in recipients], "ticket_reply",
           context=ticket.tournament.name if ticket.tournament else "", title=ticket.subject,
           body=body, url=TICKETS_URL)


def site_page(path: str) -> str:
    settings = get_settings()
    return f"{(settings.site_url or str(settings.frontend_url)).rstrip('/')}/{path}"


def notify_organizer_enabled(user: "User", request: "Ticket | None", welcome: str) -> None:
    """Un giocatore ora organizza. Un'email, perché è una volta sola e magari non
    ha il sito aperto; nella campanella è la risposta alla sua richiesta."""
    if request:
        notify_ticket_reply(request, welcome, [user])
    if not user.email:
        return
    body = (f"Ciao {user.display_name},\n\n{welcome}\n\n"
            f"{site_page('organizer.html')}\n\nMull2Five")
    send_email(user.email, "Ora puoi organizzare tornei", body,
               event_announcement_html("Il tuo account", "Ora puoi organizzare tornei", body))


def notify_payment_confirmed(registration: "Registration", amount: float) -> None:
    tournament = registration.tournament
    if tournament:
        notify(object_session(registration), [registration.player_id], "paid",
               context=tournament.name, detail=f"{amount:.2f} {tournament.currency}",
               url=event_url(tournament.id))
    if not reachable([registration]):
        return
    subject, body, html = _payment_confirmed(
        registration.player.display_name, tournament, amount
    )
    send_email(registration.player.email, subject, body, html, sender=Sender.PAYMENTS)
