"""
reminders.py — Il promemoria del giorno prima.

Un torneo prenotato dieci giorni prima si dimentica, e chi non si presenta lascia
un posto vuoto che il negozio aveva già venduto. Questo compito manda **una sola**
email, il giorno prima, a chi è iscritto davvero: non a chi è in lista d'attesa,
non a chi si è ritirato. Che sia partita sta scritta sul torneo
(`reminder_sent_at`), perché il compito gira ogni ora e un riavvio del server non
deve far ripartire le stesse email da capo.

Rispetta l'interruttore del torneo (`email_notifications_enabled`), come tutte le
altre email automatiche: se l'organizzatore ha deciso che il sito non scrive ai
suoi giocatori, questo non fa eccezione. La campanella (inbox.py) invece lo
riceve sempre: l'interruttore spegne le email.
"""
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.app.core.clock import local_today
from backend.app.core.config import get_settings
from backend.app.models import (
    Registration,
    Tournament,
    TournamentStatus,
)
from backend.app.services.email import event_announcement_html, send_email
from backend.app.services.inbox import event_url, notify
from backend.app.services.payments import amount_due, is_settled, payment_methods


def reminder_body(player_name: str, tournament: Tournament, due_cents: int) -> str:
    """Il testo del promemoria. Fuori dalla funzione che manda, così un test può
    leggerlo senza un server SMTP. `due_cents` è quanto resta da pagare a lui,
    sconti compresi: zero se è a posto."""
    pagina = f"{str(get_settings().frontend_url).rstrip('/')}/event.html?id={tournament.ref}"
    ora = f" alle {tournament.start_time}" if tournament.start_time else ""
    righe = [
        f"Ciao {player_name},",
        "",
        f"domani si gioca: {tournament.name} ({tournament.format}), "
        f"{tournament.starts_on.strftime('%d/%m')}{ora}.",
    ]
    if tournament.is_online:
        # Il link della stanza lo vedono solo gli iscritti, e qui lo sono tutti.
        dove = f" su {tournament.online_platform}" if tournament.online_platform else ""
        righe.append(f"Si gioca online{dove}.")
        if tournament.online_link:
            righe.append(f"Stanza: {tournament.online_link}")
    elif tournament.place:
        righe.append(f"Dove: {tournament.place}")
    if due_cents:
        # Chi deve ancora pagare lo scopre adesso, non al banco con la fila dietro.
        quota = f"{due_cents / 100:.2f} {tournament.currency}"
        methods = payment_methods(tournament)
        if methods == ["at_event"]:
            come = "si paga al banco, il giorno del torneo."
        elif "at_event" in methods:
            come = "puoi farlo dalla pagina del torneo, o al banco."
        else:
            come = "puoi farlo dalla pagina del torneo."
        righe += ["", f"L'iscrizione risulta ancora da pagare ({quota}): {come}"]
    if tournament.decklist_required:
        righe += ["", "Ricordati la lista del mazzo."]
    righe += ["", f"Tutti i dettagli: {pagina}", "", "Mull2Five"]
    return "\n".join(righe)


def send_event_reminders(db: Session) -> int:
    """Manda il promemoria agli iscritti dei tornei di domani, una volta sola.
    Ritorna quante email sono partite. Pensata per essere chiamata periodicamente
    da un task in background."""
    tomorrow = local_today() + timedelta(days=1)
    tournaments = db.scalars(
        select(Tournament)
        .where(
            Tournament.starts_on == tomorrow,
            Tournament.reminder_sent_at.is_(None),
            Tournament.status.in_([TournamentStatus.PUBLISHED, TournamentStatus.RUNNING]),
        )
        .options(joinedload(Tournament.location))
    ).all()

    sent = 0
    bells: list[tuple[list[int], str, str, int]] = []
    for tournament in tournaments:
        registrations = db.scalars(
            select(Registration)
            .where(
                Registration.tournament_id == tournament.id,
                Registration.waitlisted == False,   # noqa: E712
                Registration.dropped == False,      # noqa: E712
            )
            .options(joinedload(Registration.player), joinedload(Registration.payment),
                     joinedload(Registration.discount_code))
        ).all()
        bells.append(([reg.player_id for reg in registrations], tournament.name,
                      tournament.start_time or "", tournament.id))
        for reg in registrations:
            if not tournament.email_notifications_enabled:
                break
            if not reg.player or not reg.player.email:
                continue
            due = 0 if is_settled(reg, tournament) else amount_due(reg, tournament)
            body = reminder_body(reg.player.display_name, tournament, due)
            html = event_announcement_html(tournament.name, "Si gioca domani", body)
            if send_email(reg.player.email, f"Domani: {tournament.name}", body, html):
                sent += 1
        # Segnato anche se non è partita nessuna email (SMTP spento, nessun
        # iscritto): il torneo è stato guardato, e non va riguardato ogni ora.
        tournament.reminder_sent_at = datetime.now(UTC)
        db.add(tournament)
    db.commit()
    # Dopo il commit: se la campanella fallisse, le email risultano partite lo
    # stesso e non ripartono fra un'ora.
    for players, name, start_time, tournament_id in bells:
        notify(db, players, "reminder", context=name, detail=start_time, url=event_url(tournament_id))
    return sent
