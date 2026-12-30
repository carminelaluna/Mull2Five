"""
Avvisi per chi organizza: cose che il sistema accetta ma che quasi sempre sono
una svista. Non bloccano niente, perche l'organizzatore puo avere le sue ragioni,
ma vanno dette prima che le scopra un giocatore al banco.

Due livelli:
- "warn": qualcosa andra storto se nessuno interviene (un pagamento che fallira,
  una tappa che in calendario sta fuori dalla manifestazione).
- "info": una nota. Resta dentro il torneo e non entra nel contatore della lista
  eventi, altrimenti i badge si accenderebbero ovunque e si smetterebbe di leggerli.

Un solo posto per le regole: il back-office legge da qui sia il contatore sulle
schede sia la striscia dentro il torneo.
"""
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from backend.app.core.clock import local_today, local_zone
from backend.app.core.config import get_settings
from backend.app.games import OFFICIAL_EVENT_TYPES, get_game
from backend.app.models import (
    Decklist,
    Event,
    EventStaff,
    Organization,
    Registration,
    RulesEnforcementLevel,
    StaffRole,
    Suspension,
    Tournament,
    TournamentStaff,
    TournamentStatus,
    TournamentStructure,
    User,
)
from backend.app.schemas import WarningOut
from backend.app.services.payments import takes_cards

# Quando le liste mancanti diventano un problema: una settimana prima e normale
# che manchino, due giorni prima bisogna sollecitare.
MISSING_DECKLISTS_WINDOW = timedelta(hours=48)

NOT_STARTED = {TournamentStatus.DRAFT, TournamentStatus.PUBLISHED}
CLOSED = {TournamentStatus.COMPLETED, TournamentStatus.CANCELLED}
REL_WITH_HEAD_JUDGE = {RulesEnforcementLevel.COMPETITIVE, RulesEnforcementLevel.PROFESSIONAL}


def _d(value: date) -> str:
    return value.strftime("%d/%m")


def event_end(event: Event) -> date:
    """Ultimo giorno della manifestazione: senza data di fine, dura un giorno."""
    return event.ends_on or event.starts_on


def outside_period(tournament: Tournament, event: Event) -> bool:
    return not (event.starts_on <= tournament.starts_on <= event_end(event))


def _warning(code: str, level: str, text: str, tournament_id: int | None = None, **params) -> WarningOut:
    values = {name: str(value) for name, value in params.items()}
    return WarningOut(code=code, level=level, message=text.format(**values), text=text, params=values,
                      tournament_id=tournament_id)


def _period_label(event: Event) -> str:
    end = event_end(event)
    return _d(event.starts_on) if end == event.starts_on else f"{_d(event.starts_on)} → {_d(end)}"


@dataclass
class WarningContext:
    """I dati che le regole leggono, caricati una volta per tutti i tornei: la
    lista eventi ne mostra decine e non deve fare una query per scheda."""
    events: dict[int, Event] = field(default_factory=dict)
    # tournament_id -> (iscritti attivi, quanti senza lista principale)
    decklists: dict[int, tuple[int, int]] = field(default_factory=dict)
    head_judge_tournaments: set[int] = field(default_factory=set)
    head_judge_events: set[int] = field(default_factory=set)
    # tournament_id -> nomi degli iscritti sospesi dal negozio
    suspended: dict[int, list[str]] = field(default_factory=dict)
    # tournament_id -> nomi di chi non ha dato l'ID all'editore (solo eventi ufficiali)
    missing_ids: dict[int, list[str]] = field(default_factory=dict)
    # I negozi dei tornei: servono a sapere dove vanno gli incassi online.
    stores: dict[int, Organization] = field(default_factory=dict)


def build_context(tournaments: list[Tournament], db: Session) -> WarningContext:
    ctx = WarningContext()
    ids = [t.id for t in tournaments]
    if not ids:
        return ctx

    event_ids = {t.event_id for t in tournaments if t.event_id}
    if event_ids:
        ctx.events = {e.id: e for e in db.scalars(select(Event).where(Event.id.in_(event_ids)))}
        ctx.head_judge_events = set(db.scalars(
            select(EventStaff.event_id).where(
                EventStaff.event_id.in_(event_ids), EventStaff.role == StaffRole.HEAD_JUDGE
            )
        ))
    ctx.head_judge_tournaments = set(db.scalars(
        select(TournamentStaff.tournament_id).where(
            TournamentStaff.tournament_id.in_(ids), TournamentStaff.role == StaffRole.HEAD_JUDGE
        )
    ))

    # Chi ha lasciato o aspetta in lista d'attesa non deve una lista: non gioca.
    with_main_list = select(Decklist.registration_id).where(Decklist.format == "")
    rows = db.execute(
        select(
            Registration.tournament_id,
            func.count(Registration.id),
            func.sum(case((Registration.id.not_in(with_main_list), 1), else_=0)),
        )
        .where(
            Registration.tournament_id.in_(ids),
            Registration.dropped.is_(False),
            Registration.waitlisted.is_(False),
        )
        .group_by(Registration.tournament_id)
    ).all()
    ctx.decklists = {tid: (int(total), int(missing or 0)) for tid, total, missing in rows}

    today = local_today()
    suspended = db.execute(
        select(Registration.tournament_id, User.display_name)
        .join(User, User.id == Registration.player_id)
        .join(Tournament, Tournament.id == Registration.tournament_id)
        .join(Suspension, (Suspension.user_id == Registration.player_id)
              & (Suspension.organization_id == Tournament.organization_id))
        .where(
            Registration.tournament_id.in_(ids),
            Registration.dropped.is_(False),
            Suspension.lifted_at.is_(None),
            or_(Suspension.ends_on.is_(None), Suspension.ends_on >= today),
        )
        .order_by(User.display_name)
    ).all()
    for tid, name in suspended:
        ctx.suspended.setdefault(tid, []).append(name)

    store_ids = {t.organization_id for t in tournaments if t.organization_id}
    if store_ids:
        ctx.stores = {o.id: o for o in db.scalars(select(Organization).where(Organization.id.in_(store_ids)))}

    official = [t.id for t in tournaments if t.event_type in OFFICIAL_EVENT_TYPES or t.invites]
    if official:
        missing = db.execute(
            select(Registration.tournament_id, User.display_name)
            .join(User, User.id == Registration.player_id)
            .where(
                Registration.tournament_id.in_(official),
                Registration.dropped.is_(False),
                Registration.waitlisted.is_(False),
                func.trim(Registration.wizards_account) == "",
            )
            .order_by(User.display_name)
        ).all()
        for tid, name in missing:
            ctx.missing_ids.setdefault(tid, []).append(name)
    return ctx


def tournament_warnings(
    tournament: Tournament, ctx: WarningContext, now: datetime | None = None
) -> list[WarningOut]:
    """Gli avvisi di un torneo ancora aperto. Uno concluso o annullato non ne ha:
    non c'e piu niente da correggere."""
    if tournament.status in CLOSED:
        return []
    now = now or datetime.now(UTC)
    settings = get_settings()
    not_started = tournament.status in NOT_STARTED
    out: list[WarningOut] = []

    def add(code: str, level: str, text: str, **params) -> None:
        out.append(_warning(code, level, text, tournament.id, **params))

    event = ctx.events.get(tournament.event_id) if tournament.event_id else None
    if event and outside_period(tournament, event):
        add("outside_event_period", "warn",
            "Si gioca il {data}, fuori dal periodo di «{nome}» ({periodo}). "
            "Nel programma pubblico compare lo stesso.",
            data=_d(tournament.starts_on), nome=event.name, periodo=_period_label(event))

    registration_only = tournament.structure == TournamentStructure.REGISTRATION_ONLY
    if not_started and tournament.starts_on < now.astimezone(local_zone()).date():
        add("missed_start", "warn",
            "L'evento c'è stato il {data}: chiudilo per metterlo nello storico."
            if registration_only else
            "Doveva iniziare il {data} e non è mai partito: avvialo, chiudilo se si è giocato altrove, "
            "eliminalo se non si è giocato.",
            data=_d(tournament.starts_on))

    if not_started and tournament.entry_fee_cents > 0:
        broken = []
        if tournament.pay_stripe and not settings.stripe_secret_key:
            broken.append("Stripe")
        if tournament.pay_paypal and not (settings.paypal_client_id and settings.paypal_client_secret):
            broken.append("PayPal")
        if broken:
            add("online_payment_unavailable", "warn",
                "{metodi}: attivo sul torneo, ma il server non ne ha le credenziali e il pagamento "
                "online fallirà. I giocatori potranno pagare solo al banco."
                if tournament.pay_at_event else
                "{metodi}: attivo sul torneo, ma il server non ne ha le credenziali e il pagamento "
                "online fallirà. Nessuno potrà pagare l'iscrizione.",
                metodi=", ".join(broken))

    starts_at = tournament.starts_at
    deadline = tournament.decklist_deadline
    if not_started and deadline:
        deadline = deadline if deadline.tzinfo else deadline.replace(tzinfo=UTC)
        late = deadline > starts_at if starts_at else deadline.date() > tournament.starts_on
        # Passata l'ora d'inizio con il torneo ancora fermo, spostare in avanti la
        # scadenza è il modo di riaprire le liste: lì non è una svista.
        if late and not (starts_at and now > starts_at):
            add("decklist_deadline_after_start", "warn",
                "La scadenza delle liste ({data}) è dopo l'inizio del torneo. "
                "All'avvio le liste si chiudono comunque: ai giocatori stai mostrando "
                "una scadenza che non vale.", data=f"{deadline:%d/%m %H:%M}")

    store = ctx.stores.get(tournament.organization_id)
    if (not_started and tournament.entry_fee_cents > 0 and tournament.pay_stripe and settings.stripe_secret_key
            and not takes_cards(store)):
        add("store_stripe_not_connected", "warn",
            "Il pagamento con carta non è disponibile: collega Stripe dalla sezione Negozio. "
            "Per ora si paga solo al banco."
            if tournament.pay_at_event else
            "Il pagamento con carta non è disponibile: collega Stripe dalla sezione Negozio, "
            "o accendi il pagamento al banco. Nessuno può pagare l'iscrizione.")

    total, missing = ctx.decklists.get(tournament.id, (0, 0))
    if not_started and tournament.decklist_required and missing:
        reference = starts_at or datetime.combine(tournament.starts_on, time(0), tzinfo=local_zone())
        if now >= reference - MISSING_DECKLISTS_WINDOW:
            add("missing_decklists", "warn",
                "1 iscritto su {tot} non ha ancora caricato la lista." if missing == 1 else
                "{n} iscritti su {tot} non hanno ancora caricato la lista.", n=missing, tot=total)
        if tournament.decklist_locked:
            closed = tournament.decklist_locks_at.astimezone(local_zone())
            add("decklists_closed", "warn",
                "Le liste sono chiuse dal {data} alle {ora}: chi non l'ha inviata non può più farlo. "
                "Per riaprirle sposta in avanti la scadenza in Giocatori, "
                "«Controlli liste», oppure carica tu la lista dalla riga del giocatore.",
                data=f"{closed:%d/%m}", ora=f"{closed:%H:%M}")

    names = ctx.suspended.get(tournament.id)
    if names:
        add("suspended_players", "warn",
            "Iscritto sospeso dagli eventi del negozio: {nomi}. Toglilo dal torneo o revoca la sospensione."
            if len(names) == 1 else
            "Iscritti sospesi dagli eventi del negozio: {nomi}. Toglili dal torneo o revoca la sospensione.",
            nomi=", ".join(names))

    names = ctx.missing_ids.get(tournament.id)
    if names:
        label = get_game(tournament.game).publisher_id_label or "ID dell'editore"
        shown = ", ".join(names[:5]) + (f" +{len(names) - 5}" if len(names) > 5 else "")
        add("missing_publisher_ids", "warn",
            "1 iscritto senza {id}: {nomi}. "
            "In un evento ufficiale serve a tutti: risultati e inviti arrivano lì."
            if len(names) == 1 else
            "{n} iscritti senza {id}: {nomi}. "
            "In un evento ufficiale serve a tutti: risultati e inviti arrivano lì.",
            n=len(names), id=label, nomi=shown)

    if (
        not registration_only
        and tournament.rules_enforcement_level in REL_WITH_HEAD_JUDGE
        and tournament.id not in ctx.head_judge_tournaments
        and tournament.event_id not in ctx.head_judge_events
    ):
        add("no_head_judge", "info",
            "Nessun capojudge nominato. A REL {rel} di solito ce n'è uno: lo nomini dalla scheda Staff.",
            rel=tournament.rules_enforcement_level)

    if tournament.email_notifications_enabled and not settings.smtp_host:
        add("email_unavailable", "info",
            "Le notifiche email sono attive, ma il server non ha un SMTP configurato: "
            "non parte nessuna email.")

    return out


def event_warnings(event: Event, stages: list[Tournament]) -> list[WarningOut]:
    """Avvisi della manifestazione nel suo insieme. `stages` sono le tappe non
    annullate, concluse comprese: stanno ancora nel programma pubblico."""
    out: list[WarningOut] = []
    if event.ends_on and event.ends_on < event.starts_on:
        out.append(_warning("period_inverted", "warn", "Finisce il {fine}, prima di cominciare ({inizio}).",
                            fine=_d(event.ends_on), inizio=_d(event.starts_on)))
        # Con il periodo rovesciato ogni tappa risulterebbe fuori: basta questo.
        return out
    for stage in stages:
        if outside_period(stage, event):
            out.append(_warning("stage_outside_period", "warn",
                                "«{nome}» si gioca il {data}, fuori dal periodo ({periodo}).", stage.id,
                                nome=stage.name, data=_d(stage.starts_on), periodo=_period_label(event)))
    if event.is_public and not stages:
        out.append(_warning("public_without_stages", "info",
                            "La pagina pubblica è online, ma il programma è vuoto: aggiungi le tappe."))
    return out
