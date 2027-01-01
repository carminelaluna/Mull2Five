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
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING

from sqlalchemy.orm import object_session

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from backend.app.models import Registration, Ticket, Tournament, User

from backend.app.core.config import get_settings
from backend.app.models import TournamentStatus
from backend.app.services.email import Sender, event_announcement_html, send_email
from backend.app.services.email_texts import Say, speak_to
from backend.app.services.inbox import TICKETS_URL, console_url, event_url, live_url, notify
from backend.app.services.recipients import reachable

logger = logging.getLogger(__name__)


# ── Template helpers ─────────────────────────────────


def _letter(say: Say, user: "User", *paragraphs: str) -> str:
    return "\n\n".join((say("Ciao {nome},", nome=user.display_name), *paragraphs, "Mull2Five"))


def _registration_confirmed(player: "User", tournament: "Tournament") -> tuple[str, str, str]:
    say = speak_to(player)
    unknown = say("da definire")
    body = _letter(
        say, player,
        say("La tua iscrizione a {torneo} è stata confermata.", torneo=tournament.name),
        "\n".join((
            say("Data: {data}",
                data=tournament.starts_on.strftime("%d/%m/%Y") if tournament.starts_on else unknown),
            say("Formato: {formato}", formato=tournament.format),
            say("Luogo: {luogo}", luogo=tournament.place or unknown),
        )),
        say("Buona fortuna!"),
    )
    html = event_announcement_html(tournament.name, say("Iscrizione confermata ✓"), body)
    return say("Iscrizione confermata — {torneo}", torneo=tournament.name), body, html


def _pairings_ready(player: "User", tournament: "Tournament", round_number: int) -> tuple[str, str, str]:
    say = speak_to(player)
    body = _letter(
        say, player,
        say("Gli abbinamenti del turno {n} di {torneo} sono pronti.", n=round_number, torneo=tournament.name)
        + "\n" + say("Guarda sul sito qual è il tuo tavolo, e siediti."),
        say("In bocca al lupo!"),
    )
    html = event_announcement_html(tournament.name, say("Turno {n} — Abbinamenti pronti", n=round_number), body)
    return say("Turno {n} — {torneo}", n=round_number, torneo=tournament.name), body, html


def _tournament_started(player: "User", tournament: "Tournament") -> tuple[str, str, str]:
    say = speak_to(player)
    body = _letter(say, player, say("{torneo} è ufficialmente iniziato.", torneo=tournament.name)
                   + "\n" + say("Assicurati di avere la tua decklist con te."))
    html = event_announcement_html(tournament.name, say("Il torneo è iniziato!"), body)
    return say("Il torneo è iniziato — {torneo}", torneo=tournament.name), body, html


def _payment_confirmed(player: "User", tournament: "Tournament", amount: float) -> tuple[str, str, str]:
    say = speak_to(player)
    body = _letter(say, player, say("Il tuo pagamento di €{quota} per {torneo} è stato ricevuto.",
                                    quota=f"{amount:.2f}", torneo=tournament.name))
    html = event_announcement_html(tournament.name, say("Pagamento confermato ✓"), body)
    return say("Pagamento confermato — {torneo}", torneo=tournament.name), body, html


def _tournament_cancelled(
    player: "User", tournament: "Tournament", refund: str | None, amount: float,
) -> tuple[str, str, str]:
    say = speak_to(player)
    if tournament.starts_on:
        news = say("il negozio ha annullato {torneo} del {data}: il torneo non si gioca.",
                   torneo=tournament.name, data=tournament.starts_on.strftime("%d/%m/%Y"))
    else:
        news = say("il negozio ha annullato {torneo}: il torneo non si gioca.", torneo=tournament.name)
    if refund == "refunded":
        money = say("Avevi pagato €{quota}: il rimborso è partito e torna sul metodo con cui avevi pagato. "
                    "Possono volerci alcuni giorni prima che tu lo veda.", quota=f"{amount:.2f}")
    elif refund == "requested":
        money = say("Avevi pagato €{quota}: la richiesta di rimborso è registrata, e la quota te la "
                    "restituisce il negozio. Per qualsiasi cosa, scrivi a chi organizza.", quota=f"{amount:.2f}")
    else:
        money = say("Non devi fare niente.")
    body = _letter(say, player, news, money)
    html = event_announcement_html(tournament.name, say("Torneo annullato"), body)
    return say("Torneo annullato — {torneo}", torneo=tournament.name), body, html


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
        registration.player, tournament
    )
    send_email(registration.player.email, subject, body, html)


def notify_pairings_ready(tournament: "Tournament", round_number: int, registrations: list) -> None:
    from backend.app.services.discord import announce_round  # discord.py usa questo file

    if registrations:   # un turno riscritto uguale non è una notizia
        announce_round(tournament, round_number)
    notify(object_session(tournament), [reg.player_id for reg in registrations], "pairings",
           context=tournament.name, detail=str(round_number), url=live_url(tournament.id))
    if not getattr(tournament, "email_notifications_enabled", False):
        return
    for reg in reachable(registrations):
        subject, body, html = _pairings_ready(reg.player, tournament, round_number)
        send_email(reg.player.email, subject, body, html)


def notify_result_to_confirm(pairing, reporter_registration_id: int) -> None:
    """Un giocatore ha segnato il risultato: chi gioca con lui lo conferma o lo rifiuta.
    Solo campanella (e telefono): un'email per ogni match sarebbe troppo."""
    others = [r.player_id for r in pairing.seated if r.id != reporter_registration_id]
    round_ = pairing.round
    notify(object_session(pairing), others, "result_to_confirm",
           context=round_.tournament.name, detail=str(round_.number), url=live_url(round_.tournament_id))


def notify_judge_call(pairing, user_ids: Iterable[int]) -> None:
    """Un giocatore chiama il judge dal tavolo. Solo campanella (e telefono): serve adesso."""
    tournament = pairing.round.tournament
    notify(object_session(pairing), user_ids, "judge_call",
           context=tournament.name, detail=str(pairing.table_number),
           url=console_url(tournament.id, pairing.table_number))


def notify_tournament_started(tournament: "Tournament", registrations: list) -> None:
    notify(object_session(tournament), [reg.player_id for reg in registrations], "started",
           context=tournament.name, url=live_url(tournament.id))
    if not getattr(tournament, "email_notifications_enabled", False):
        return
    for reg in reachable(registrations):
        subject, body, html = _tournament_started(reg.player, tournament)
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
        subject, body, html = _tournament_cancelled(reg.player, tournament, refund, amount)
        send_email(reg.player.email, subject, body, html, sender=Sender.PAYMENTS)


def deletion_notice(tournament: "Tournament", registrations: list["Registration"]) -> Callable[["Session"], None]:
    """L'avviso per un torneo che si cancella del tutto, da mandare a cancellazione
    fatta. La campanella non porta da nessuna parte: la pagina non c'è più."""
    name, players = tournament.name, [reg.player_id for reg in registrations]
    emails = [(reg.player.email, *_tournament_cancelled(reg.player, tournament, None, 0.0))
              for reg in reachable(registrations)]

    def send(db: "Session") -> None:
        notify(db, players, "cancelled", context=name)
        for address, subject, body, html in emails:
            send_email(address, subject, body, html)
    return send


def when_and_where(tournament: "Tournament") -> str:
    """"20/12/2026 · 20:30 · Negozio": senza parole, così si legge in ogni lingua
    anche da un'app vecchia, che il tipo "changed" non lo conosce."""
    place = tournament.online_platform if tournament.is_online else tournament.place
    return " · ".join(part for part in (
        tournament.starts_on.strftime("%d/%m/%Y"), tournament.start_time or "", place or "") if part)


def notify_tournament_changed(tournament: "Tournament", registrations: list["Registration"]) -> None:
    """Sono cambiati data, ora o luogo: lo si dice a chi è iscritto o aspetta un
    posto. L'email parte anche con quelle del torneo spente, come per l'annullamento:
    chi non la vede si presenta il giorno sbagliato."""
    where = when_and_where(tournament)
    notify(object_session(tournament), [reg.player_id for reg in registrations], "changed",
           context=tournament.name, body=where, url=event_url(tournament.id))
    for reg in reachable(registrations):
        say = speak_to(reg.player)
        body = _letter(
            say, reg.player,
            say("chi organizza ha cambiato data, ora o luogo di {torneo}. Adesso è:", torneo=tournament.name),
            where,
            say("Se non puoi più venire, annulla l'iscrizione dalla pagina del torneo."),
        )
        html = event_announcement_html(tournament.name, say("Data, ora o luogo cambiati"), body)
        send_email(reg.player.email, say("Cambiamento — {torneo}", torneo=tournament.name), body, html)


def notify_removed(tournament: "Tournament", registrations: list["Registration"], erased: bool = False) -> None:
    """Chi organizza li ha tolti dal torneo: prima lo scoprivano sul posto.

    A torneo iniziato chi era dentro è ritirato, non cancellato: resta in
    classifica con i risultati che ha fatto, e l'avviso lo dice. Con `erased`
    l'iscrizione non c'è più, anche a torneo iniziato."""
    started = not erased and tournament.status not in {TournamentStatus.DRAFT, TournamentStatus.PUBLISHED}
    withdrawn = [reg for reg in registrations if started and not reg.waitlisted]
    removed = [reg for reg in registrations if reg not in withdrawn]
    _tell_left_out(tournament, withdrawn, "withdrawn")
    _tell_left_out(tournament, removed, "removed")


def notify_payment_failed(registration: "Registration") -> None:
    """Aveva pagato con un metodo lento, e giorni dopo i soldi non sono arrivati."""
    _tell_left_out(registration.tournament, [registration], "payment_failed")


def _left_out(say: Say, tournament: "Tournament", kind: str) -> tuple[str, str, str]:
    if kind == "withdrawn":
        return (
            say("Ritiro dal torneo"), say("Ritiro dal torneo — {torneo}", torneo=tournament.name),
            say("chi organizza {torneo} ti ha ritirato: dal prossimo turno non hai più un tavolo.",
                torneo=tournament.name) + "\n" + say("I risultati già fatti restano in classifica."),
        )
    title, subject = say("Non sei più iscritto"), say("Non sei più iscritto — {torneo}", torneo=tournament.name)
    if kind == "payment_failed":
        return title, subject, say(
            "il pagamento per {torneo} non è andato a buon fine, e il posto si è liberato. Puoi iscriverti di nuovo.",
            torneo=tournament.name)
    return (
        title, subject,
        say("chi organizza {torneo} ti ha tolto dal torneo: non risulti più iscritto.", torneo=tournament.name),
    )


def _tell_left_out(tournament: "Tournament", registrations: list["Registration"], kind: str) -> None:
    if not registrations:
        return
    notify(object_session(tournament), [reg.player_id for reg in registrations], kind,
           context=tournament.name, url=event_url(tournament.id))
    if not getattr(tournament, "email_notifications_enabled", False):
        return
    for reg in reachable(registrations):
        say = speak_to(reg.player)
        title, subject, reason = _left_out(say, tournament, kind)
        body = _letter(say, reg.player,
                       reason + "\n" + say("Se pensi che sia un errore, scrivi a chi organizza."))
        html = event_announcement_html(tournament.name, title, body)
        send_email(reg.player.email, subject, body, html)


def notify_never_started(tournament: "Tournament", managers: list["User"]) -> None:
    """Domani il sito cancella un torneo che nessuno ha avviato (never_started.py). Parte
    anche con le email del torneo spente: quelle sono per i giocatori."""
    notify(object_session(tournament), [user.id for user in managers], "not_started",
           context=tournament.name, url=event_url(tournament.id))
    for user in managers:
        if not user.email:
            continue
        say = speak_to(user)
        body = _letter(
            say, user,
            say("{torneo} era in programma il {data}, e su Mull2Five non è mai stato avviato.",
                torneo=tournament.name, data=f"{tournament.starts_on:%d/%m/%Y}"),
            say("Si è giocato altrove? Chiudilo dal back-office: resta fra i conclusi, con iscritti e quote."),
            say("Non si è giocato? Eliminalo dal back-office: gli iscritti ricevono l'avviso, e chi ha pagato "
                "riceve il rimborso."),
            say("Si gioca un altro giorno? Cambia la data."),
            say("Se non fai niente, domani il sito lo cancella, con iscritti e liste, e ai giocatori non arriva "
                "niente. Se qualcuno ha pagato resta fra gli annullati, e i rimborsi li decidi tu."),
            site_page("organizer.html"),
        )
        send_email(user.email, say("Mai avviato — {torneo}", torneo=tournament.name), body,
                   event_announcement_html(tournament.name, say("Non è mai stato avviato"), body))


def _ticket_opened(recipient: "User", ticket: "Ticket", page: str) -> tuple[str, str, str]:
    say = speak_to(recipient)
    opener = ticket.opened_by.display_name if ticket.opened_by else say("Un giocatore")
    # L'oggetto lo scrive il giocatore e va nell'intestazione dell'email, dove un
    # a capo non può stare (EmailMessage solleva): lo si tiene su una riga.
    title = " ".join(ticket.subject.split())
    first = ticket.messages[0].body if ticket.messages else ""
    if ticket.tournament:
        context = ticket.tournament.name
        news = say("{chi} ha aperto una segnalazione sul torneo {torneo}.", chi=opener, torneo=context)
    else:
        context = say("Segnalazione al sito")
        news = say("{chi} ha aperto una segnalazione per chi tiene il sito.", chi=opener)
    body = _letter(say, recipient, news, title, first,
                   say("La leggi e rispondi da Segnalazioni, scheda Ricevute: {pagina}", pagina=page))
    html = event_announcement_html(context, say("Nuova segnalazione"), body)
    return say("Nuova segnalazione: {titolo}", titolo=title), body, html


def notify_ticket_opened(ticket: "Ticket", recipients: list["User"], page: str) -> None:
    """Una segnalazione nuova: lo si dice a chi la deve leggere, che sennò lo
    scopre solo aprendo la pagina. Parte anche con le email del torneo spente:
    quelle sono per i giocatori, questa è posta per chi organizza."""
    notify(object_session(ticket), [user.id for user in recipients], "ticket_new",
           context=ticket.tournament.name if ticket.tournament else "", title=ticket.subject,
           body=ticket.messages[0].body if ticket.messages else "", url=TICKETS_URL)
    for user in recipients:
        if user.email:
            subject, body, html = _ticket_opened(user, ticket, page)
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
    say = speak_to(user)
    title = say("Ora puoi organizzare tornei")
    body = _letter(say, user, say(welcome), site_page("organizer.html"))
    send_email(user.email, title, body, event_announcement_html(say("Il tuo account"), title, body))


def notify_payment_confirmed(registration: "Registration", amount: float) -> None:
    tournament = registration.tournament
    if tournament:
        notify(object_session(registration), [registration.player_id], "paid",
               context=tournament.name, detail=f"{amount:.2f} {tournament.currency}",
               url=event_url(tournament.id))
    if not reachable([registration]):
        return
    subject, body, html = _payment_confirmed(
        registration.player, tournament, amount
    )
    send_email(registration.player.email, subject, body, html, sender=Sender.PAYMENTS)
