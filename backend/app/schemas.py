from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

from backend.app.core.problems import FieldProblem
from backend.app.core.webpush import is_push_service
from backend.app.services import round_robin


def _one_line(value: str) -> str:
    """Un nome sta su una riga e non è fatto di spazi: con l'a capo rompeva
    l'oggetto delle email, e "   " passava per un nome di tre lettere."""
    return " ".join(value.split()) if isinstance(value, str) else value


OneLine = Annotated[str, BeforeValidator(_one_line)]
# Un testo su più righe, che non può essere fatto di soli spazi.
Prose = Annotated[str, BeforeValidator(lambda value: value.strip() if isinstance(value, str) else value)]

# Più di così non è un torneo, è uno zero di troppo.
MAX_PLAYERS = 4096
MAX_FEE_CENTS = 1_000_000


def _plausible_day(value: date) -> date:
    """Ferma gli anni battuti male (0026, 2206). I tornei già giocati si
    possono riportare, quindi il passato resta aperto."""
    if not 2000 <= value.year <= date.today().year + 5:
        raise ValueError("controlla l'anno")
    return value


Day = Annotated[date, AfterValidator(_plausible_day)]


def _web_address(value: str) -> str:
    """`www.negozio.it` senza https:// diventava una pagina di questo sito."""
    if not isinstance(value, str) or not value.strip():
        return value.strip() if isinstance(value, str) else value
    address = value.strip()
    if "://" not in address:
        address = f"https://{address}"
    parts = urlsplit(address)
    if (parts.scheme not in ("http", "https") or "." not in (parts.hostname or "")
            or "@" in parts.netloc or any(c.isspace() for c in address)):
        raise ValueError("scrivi un indirizzo web, per esempio https://www.negozio.it")
    return address


def _image_address(value: str) -> str:
    address = _web_address(value)
    if isinstance(address, str) and address.lower().startswith("http://"):
        # Il browser le immagini in chiaro non le mostra (la CSP vuole https).
        raise ValueError("l'indirizzo dell'immagine deve cominciare con https://")
    return address


def _saved_address(value: str) -> str:
    """Quelli salvati prima del controllo: si completano, o non si mostrano."""
    try:
        return _web_address(value)
    except ValueError:
        return ""


WebAddress = Annotated[str, BeforeValidator(_web_address)]
ImageAddress = Annotated[str, BeforeValidator(_image_address)]
SavedAddress = Annotated[str, BeforeValidator(_saved_address)]


def _real_password(value: str) -> str:
    if len(set(value)) < 3:
        raise ValueError("la password è troppo semplice: usa almeno tre caratteri diversi")
    return value


NewPassword = Annotated[str, Field(min_length=8), AfterValidator(_real_password)]


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


# Le lingue del sito e dell'app.
Language = Literal["it", "en", "es", "fr", "de"]


class LanguageIn(BaseModel):
    language: Language


class UserCreate(BaseModel):
    email: EmailStr
    display_name: OneLine = Field(min_length=2, max_length=160)
    password: NewPassword
    role: str = "player"
    # Il modulo chiede di confermare l'età minima: False blocca la registrazione.
    age_confirmed: bool | None = None
    # E di accettare termini e informativa privacy: False blocca la registrazione.
    terms_accepted: bool | None = None
    # Quella della pagina: l'email di conferma parte subito.
    language: Language | None = None


class AdminOrganizerIn(BaseModel):
    """L'account da abilitare a organizzare."""
    email: EmailStr


class AdminAccountDeleteIn(BaseModel):
    """L'account da eliminare, per chi l'ha chiesto e non riesce ad accedere."""
    email: EmailStr


class AdminOrganizerOut(BaseModel):
    """Un account che può organizzare, per l'elenco dell'admin."""
    id: int
    email: str
    display_name: str
    tournaments: int
    open_tournaments: int


class AdminProfileIn(BaseModel):
    """Un profilo gestito creato da un admin, su richiesta di chi lo gestirà."""
    guardian_email: EmailStr
    display_name: OneLine = Field(min_length=2, max_length=160)


class ProfileOut(BaseModel):
    id: int
    display_name: str
    created_at: datetime
    registrations: int = 0


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class GoogleStartIn(BaseModel):
    # La pagina a cui tornare dopo l'accesso (solo un indirizzo relativo del sito).
    next: str = ""


class GoogleSignupIn(BaseModel):
    """Chi entra con Google per la prima volta: i dati che Google non dà."""
    display_name: OneLine = Field(min_length=2, max_length=160)
    role: str = "player"
    age_confirmed: bool | None = None
    terms_accepted: bool | None = None
    language: Language | None = None


class GoogleAppCodeIn(BaseModel):
    """L'app di ritorno da Google: il `code` dell'indirizzo e il segreto che solo lei ha."""
    code: str = Field(min_length=1, max_length=4000)
    # PKCE (RFC 7636): da 43 a 128 caratteri.
    verifier: str = Field(min_length=43, max_length=128, pattern=r"^[A-Za-z0-9._~-]+$")


class GoogleAppSignupIn(GoogleSignupIn, GoogleAppCodeIn):
    """Chi entra dall'app con Google per la prima volta."""


class GoogleAppLinkIn(BaseModel):
    """L'app che vuole collegare Google: l'hash del suo segreto (PKCE)."""
    challenge: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


class GoogleFinishOut(BaseModel):
    """Il ritorno da Google: o il token di accesso, o la registrazione da completare."""
    access_token: str | None = None
    token_type: str = "bearer"
    # Google è stato appena unito a un account che c'era già (con la password).
    linked_existing: bool = False
    signup_email: str | None = None
    signup_name: str | None = None


class GoogleStatusOut(BaseModel):
    available: bool
    linked: bool
    email: str = ""
    has_password: bool


class UserOut(BaseModel):
    id: int
    email: str          # str, non EmailStr: la validazione serve solo in input, non in output
    display_name: str
    role: str
    # L'indirizzo del profilo pubblico (player.html?p=…): l'email non ci finisce.
    public_id: str = ""
    email_confirmed: bool = False

    model_config = {"from_attributes": True}


def _top_cut(value: int) -> int:
    if value == 1:
        raise ValueError("La Top cut è di almeno due giocatori")
    return value


# 0 = automatica: 4 fino a 16 giocatori, 8 da 17 in su.
TopCut = Annotated[int, Field(ge=0, le=MAX_PLAYERS), AfterValidator(_top_cut)]


class TournamentCreate(BaseModel):
    name: OneLine = Field(min_length=3, max_length=180)
    format: OneLine = Field(min_length=1, max_length=80)
    game: str = "mtg"
    # 1: individuale; 2 o 3: a squadre.
    team_size: int = Field(default=1, ge=1, le=3)
    # Quanti si siedono a un tavolo: 4 per Commander. I punti si scelgono solo lì.
    table_size: Literal[2, 4] = 2
    points_win: int | None = Field(default=None, ge=1, le=20)
    points_draw: int | None = Field(default=None, ge=0, le=20)
    points_loss: int | None = Field(default=None, ge=0, le=20)
    # Una delle sedi del negozio: il torneo ne eredita indirizzo e coordinate.
    location_id: int | None = None
    # Vuoto: quello del regolamento del gioco (One Piece al meglio di 1, gli altri di 3).
    best_of: int | None = Field(default=None, ge=1, le=3)
    allow_intentional_draws: bool = True
    event_type: Literal["locals", "prerelease", "rcq", "store_championship", "premier", "other"] = "locals"
    rules_enforcement_level: str = "Competitive"
    venue: str = ""
    city: str = Field(default="", max_length=120)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    starts_on: Day
    start_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    capacity: int = Field(gt=1, le=MAX_PLAYERS)
    entry_fee_cents: int = Field(ge=0, le=MAX_FEE_CENTS)
    currency: str = "EUR"
    status: Literal["draft", "published"] = "published"
    structure: str = Field(default="swiss", pattern="^(swiss|single_elimination|swiss_topcut|round_robin|registration_only)$")
    swiss_rounds: int = Field(default=0, ge=0, le=30)
    top_cut_size: TopCut = 0
    decklist_required: bool = True
    decklist_deadline: datetime | None = None
    check_in_required: bool = False
    self_check_in_enabled: bool = False
    late_registration_enabled: bool = False
    registration_mode: str = Field(default="open", pattern="^(open|closed)$")
    pairings_public: bool = False
    standings_public: bool = True
    decklists_public: bool = True
    round_timer_minutes: int = Field(default=50, ge=1, le=120)
    refund_policy: str = ""
    email_notifications_enabled: bool = False
    legal_validation_enabled: bool = False
    description: str = ""
    pay_at_event: bool = True
    pay_stripe: bool = False
    pay_paypal: bool = False
    sanction_id: str = Field(default="", max_length=60)
    # Vuoto: uno in un RCQ (l'invito al Regional Championship), nessuno negli altri.
    invites: int | None = Field(default=None, ge=0, le=64)
    is_online: bool = False
    online_platform: str = Field(default="", max_length=30)
    online_link: str = Field(default="", max_length=300, pattern=r"^(https://\S+)?$")

    @model_validator(mode="after")
    def _game_and_match_format(self):
        from backend.app.games import GAMES, is_enabled

        if not is_enabled(self.game):
            raise FieldProblem("Gioco non disponibile: {gioco}", gioco=self.game)
        if self.best_of is None:
            self.best_of = GAMES[self.game].default_best_of
        return self

    @model_validator(mode="after")
    def _invites(self):
        if self.invites is None:
            self.invites = 1 if self.event_type == "rcq" else 0
        self.sanction_id = self.sanction_id.strip()
        return self

    @model_validator(mode="after")
    def _online_platform(self):
        from backend.app.games import online_platform

        if not self.is_online:
            self.online_platform, self.online_link = "", ""
        elif not online_platform(self.game, self.online_platform):
            raise ValueError("Scegli dove si gioca il torneo online")
        return self

    @model_validator(mode="after")
    def _teams_play_swiss(self):
        if self.team_size > 1 and self.structure != "swiss":
            raise ValueError("I tornei a squadre si giocano in svizzera")
        if problem := round_robin.settings_problem(self.structure, self.capacity, self.team_size):
            raise ValueError(problem)
        return self

    @model_validator(mode="after")
    def _tables(self):
        from backend.app.games import POINT_FIELDS, TABLE_POINTS, tables_problem

        four = self.table_size == 4
        for name, points in zip(POINT_FIELDS, TABLE_POINTS[self.table_size], strict=True):
            if not four or getattr(self, name) is None:
                setattr(self, name, points)
        if four:
            self.best_of = 1
            if problem := tables_problem(self):
                raise ValueError(problem)
        return self

    @model_validator(mode="after")
    def _require_payment_method(self):
        # Almeno un metodo di pagamento deve essere abilitato alla creazione
        if not (self.pay_at_event or self.pay_stripe or self.pay_paypal):
            raise ValueError("Seleziona almeno un metodo di pagamento (al banco, Stripe o PayPal).")
        return self


class RepeatIn(BaseModel):
    """Ripetere un torneo: quanto spesso, e quante volte oppure fino a quando."""
    frequency: Literal["weekly", "biweekly", "monthly"]
    count: int | None = Field(default=None, ge=1, le=52)
    until: date | None = None

    @model_validator(mode="after")
    def _how_long(self) -> RepeatIn:
        if (self.count is None) == (self.until is None):
            raise ValueError("Indica quante volte oppure fino a quando")
        return self


class RepeatPreviewOut(BaseModel):
    dates: list[date]
    # Date in cui la serie ha già un torneo: non si creano due volte.
    already_there: list[date] = []


class TournamentUpdate(BaseModel):
    """Modifiche dalla scheda Impostazioni. I campi non inviati restano com'erano."""
    name: OneLine | None = Field(default=None, min_length=3, max_length=180)
    # 0 toglie la sede; null la lascia com'è.
    location_id: int | None = Field(default=None, ge=0)
    team_size: int | None = Field(default=None, ge=1, le=3)
    table_size: Literal[2, 4] | None = None
    points_win: int | None = Field(default=None, ge=1, le=20)
    points_draw: int | None = Field(default=None, ge=0, le=20)
    points_loss: int | None = Field(default=None, ge=0, le=20)
    format: OneLine | None = Field(default=None, min_length=1, max_length=80)
    game: str | None = None
    best_of: int | None = Field(default=None, ge=1, le=3)
    allow_intentional_draws: bool | None = None
    event_type: Literal["locals", "prerelease", "rcq", "store_championship", "premier", "other"] | None = None
    rules_enforcement_level: str | None = Field(default=None, max_length=40)
    venue: str | None = Field(default=None, max_length=180)
    city: str | None = Field(default=None, max_length=120)
    description: str | None = None
    refund_policy: str | None = None
    starts_on: Day | None = None
    start_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    capacity: int | None = Field(default=None, gt=1, le=MAX_PLAYERS)
    entry_fee_cents: int | None = Field(default=None, ge=0, le=MAX_FEE_CENTS)
    pay_at_event: bool | None = None
    pay_stripe: bool | None = None
    pay_paypal: bool | None = None
    structure: str | None = Field(default=None, pattern="^(swiss|single_elimination|swiss_topcut|round_robin|registration_only)$")
    swiss_rounds: int | None = Field(default=None, ge=0, le=30)
    top_cut_size: TopCut | None = None
    decklist_required: bool | None = None
    check_in_required: bool | None = None
    self_check_in_enabled: bool | None = None
    round_timer_minutes: int | None = Field(default=None, ge=1, le=120)
    email_notifications_enabled: bool | None = None
    sanction_id: str | None = Field(default=None, max_length=60)
    invites: int | None = Field(default=None, ge=0, le=64)
    is_online: bool | None = None
    online_platform: str | None = Field(default=None, max_length=30)
    online_link: str | None = Field(default=None, max_length=300, pattern=r"^(https://\S+)?$")


class LeftOutOut(BaseModel):
    """Chi resterebbe fuori avviando adesso, per un motivo."""
    reason: str
    names: list[str]


class StartCheckOut(BaseModel):
    playing: int
    left_out: list[LeftOutOut] = []


class TournamentRefOut(BaseModel):
    """Il torneo di un link: il numero serve all'API, il codice all'indirizzo."""
    id: int
    public_id: str | None = None

    model_config = {"from_attributes": True}


class TournamentOut(BaseModel):
    id: int
    public_id: str | None = None
    organizer_id: int
    name: str
    format: str
    game: str = "mtg"
    best_of: int = 3
    allow_intentional_draws: bool = True
    # Chi organizza, come persona: il negozio (organization_name) non basta a
    # sapere a chi rivolgersi.
    organizer_name: str | None = None
    location_id: int | None = None
    location_name: str | None = None
    # Solo in /tournaments/mine: chi chiama lo gestisce (suo, o del suo negozio),
    # non ci arbitra soltanto.
    can_manage: bool = False
    series_id: int | None = None
    pod_size: int = 0
    team_size: int = 1
    table_size: int = 2
    points_win: int = 3
    points_draw: int = 1
    points_loss: int = 0
    # Solo nella risposta di una modifica estesa alla serie.
    series_updated: int | None = None
    series_skipped: list[str] = []
    event_type: str = "locals"
    rules_enforcement_level: str
    venue: str
    city: str = ""
    latitude: float | None = None
    longitude: float | None = None
    # Popolato solo dalla ricerca per distanza.
    distance_km: float | None = None
    event_slug: str | None = None
    event_name: str | None = None
    # Il circuito in cui conta il torneo (uno solo).
    season_id: int | None = None
    organization_slug: str | None = None
    organization_name: str | None = None
    starts_on: date
    start_time: str | None = None
    capacity: int
    entry_fee_cents: int
    # Uguale alla quota. Resta perché l'app Android legge il prezzo da qui.
    entry_fee_now_cents: int = 0
    currency: str
    status: str
    structure: str
    swiss_rounds: int
    # Sempre un numero vero, anche quando è automatica.
    top_cut_size: int
    top_cut_auto: bool = False
    decklist_required: bool
    decklist_deadline: datetime | None
    # Calcolati dal modello: il giocatore deve sapere entro quando può modificare.
    decklist_locks_at: datetime | None = None
    decklist_locked: bool = False
    # I segmenti per cui serve una lista: "" e la principale, poi i formati
    # dichiarati sui round. Un torneo a formato unico ha solo [""].
    decklist_formats: list[str] = [""]
    check_in_required: bool
    self_check_in_enabled: bool
    late_registration_enabled: bool
    registration_mode: str
    pairings_public: bool
    standings_public: bool
    decklists_public: bool = False
    round_timer_minutes: int
    refund_policy: str
    email_notifications_enabled: bool
    legal_validation_enabled: bool
    description: str
    pay_at_event: bool = True
    pay_stripe: bool = False
    pay_paypal: bool = False
    registered_players: int = 0
    sanction_id: str = ""
    invites: int = 0
    # "wizards" per i tornei vetrina importati dal Wizards Event Locator.
    source: str = ""
    external_url: str = ""
    is_online: bool = False
    online_platform: str = ""
    # Solo per chi è iscritto o nello staff (/tournaments/mine): altrove è vuoto.
    online_link: str = ""

    model_config = {"from_attributes": True}


class DiscountCodeIn(BaseModel):
    code: str = Field(min_length=3, max_length=32)
    percent_off: int = Field(default=0, ge=0, le=100)
    cents_off: int = Field(default=0, ge=0)
    max_uses: int = Field(default=0, ge=0)   # 0 = senza limite
    valid_until: date | None = None

    @model_validator(mode="after")
    def _uno_sconto_solo(self):
        self.code = self.code.strip().upper()
        if not self.code:
            raise ValueError("Il codice non può essere vuoto")
        if bool(self.percent_off) == bool(self.cents_off):
            raise ValueError("Scegli uno sconto solo: la percentuale o l'importo")
        return self


class DiscountCodeOut(BaseModel):
    id: int
    code: str
    percent_off: int = 0
    cents_off: int = 0
    max_uses: int = 0
    uses: int = 0
    valid_until: date | None = None


class EntryOptionIn(BaseModel):
    name: OneLine = Field(min_length=1, max_length=80)
    price_cents: int = Field(ge=1, le=MAX_FEE_CENTS)
    places: int = Field(default=0, ge=0, le=MAX_PLAYERS)   # 0 = senza limite


class EntryOptionOut(BaseModel):
    """Per il modulo d'iscrizione, che è pubblico: esaurito sì o no, non quanti."""
    id: int
    name: str
    price_cents: int
    sold_out: bool = False


class EntryOptionSoldOut(EntryOptionOut):
    places: int = 0
    taken: int = 0
    closed: bool = False


class EntryChoiceIn(BaseModel):
    entry_option_id: int | None   # null: la quota del torneo


class RegistrationCreate(BaseModel):
    wizards_account: str = ""
    # Il codice sconto, se chi si iscrive ne ha uno. Vuoto: quota piena.
    discount_code: str = Field(default="", max_length=32)
    # Nei tornei online: il nome in gioco (l'Arena ID su MTG Arena).
    game_handle: str = Field(default="", max_length=80)
    # Le risposte alle domande del torneo, per id della domanda.
    answers: dict[int, str | bool] = {}
    # Come paga: al banco è iscritto subito, online solo quando ha pagato.
    # Vuoto vale "al banco" dove il torneo lo accetta; altrimenti va scelto.
    payment_method: Literal["at_event", "stripe", "paypal"] | None = None
    # Il canale del link da cui è arrivato (services/store_channels.py). Uno inventato si ignora.
    channel: str = Field(default="", max_length=300)
    # Il tipo di biglietto. Vuoto (l'app fino alla 2.2.8 non lo manda): la quota del torneo.
    entry_option_id: int | None = None


class TeamIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class TeamSeatIn(BaseModel):
    registration_id: int | None = None   # null libera il posto


class TeamMemberOut(BaseModel):
    registration_id: int
    name: str
    seat: int


class TeamOut(BaseModel):
    id: int
    name: str
    members: list[TeamMemberOut]
    complete: bool


class TeamStandingOut(BaseModel):
    position: int
    team_id: int
    name: str
    points: int
    record: str
    opponent_match_win_percentage: float
    seat_wins: int


class FixedTableIn(BaseModel):
    table: int | None = Field(default=None, ge=1, le=500)   # null toglie il tavolo fisso


class PodsIn(BaseModel):
    pod_size: int = Field(default=8, ge=4, le=12)


class PodSeatOut(BaseModel):
    registration_id: int
    name: str
    seat: int


class PodOut(BaseModel):
    pod: int
    players: list[PodSeatOut]


class ByesIn(BaseModel):
    byes: int = Field(ge=0, le=3)


class TardinessIn(BaseModel):
    """Chi non si presenta al tavolo o arriva tardi. match_loss: l'avversario
    vince a tavolino; game_loss: la partita si gioca, la penalità resta scritta."""
    registration_id: int
    penalty: Literal["game_loss", "match_loss"] = "match_loss"
    # Chi non si è presentato si può anche ritirare dal torneo.
    drop: bool = False
    note: str = Field(default="", max_length=500)


class PrizeIn(BaseModel):
    """Premio consegnato (given) o annullato; note dice cosa: "3 buste", "20 € di credito"."""
    given: bool
    note: str = Field(default="", max_length=240)


class DropUnpaidOut(BaseModel):
    # Chi viene tolto (o verrebbe tolto, in anteprima), e quanti salgono dalla lista d'attesa.
    dropped: list[str]
    promoted: int = 0


class ImportIn(BaseModel):
    """Una lista di giocatori da iscrivere, così come esce da un foglio di calcolo."""
    csv_text: str = Field(min_length=1, max_length=200_000)
    # Tutti come pagati al banco, oltre a chi lo è già segnato nel file.
    mark_paid: bool = False
    # Vero: dice solo cosa succederebbe, riga per riga.
    dry_run: bool = True


class ImportRowOut(BaseModel):
    line: int
    email: str
    name: str
    outcome: Literal["added", "waitlisted", "already", "error"]
    detail: str = ""


class MyRegistrationOut(BaseModel):
    """Un'iscrizione con il suo torneo: quello che serve a "Le mie iscrizioni"."""
    tournament: TournamentOut
    registration: RegistrationOut


class ScheduleImportIn(BaseModel):
    """Il calendario del negozio, un torneo per riga, così come esce da un foglio di calcolo."""
    csv_text: str = Field(min_length=1, max_length=200_000)
    # Dove si gioca, per tutti: una sede del negozio o un luogo scritto.
    location_id: int | None = None
    venue: str = Field(default="", max_length=180)
    city: str = Field(default="", max_length=120)
    # Per le righe senza la colonna dei posti.
    capacity: int = Field(default=32, gt=1, le=MAX_PLAYERS)
    publish: bool = True
    decklist_required: bool = False
    # Vero: dice solo cosa succederebbe, riga per riga.
    dry_run: bool = True


class ScheduleRowOut(BaseModel):
    line: int
    name: str
    starts_on: date | None = None
    start_time: str | None = None
    format: str = ""
    entry_fee_cents: int = 0
    capacity: int = 0
    outcome: Literal["new", "already", "error"]
    detail: str = ""


class ScheduleImportOut(BaseModel):
    rows: list[ScheduleRowOut]
    new: int
    skipped: int


class ImportOut(BaseModel):
    rows: list[ImportRowOut]
    added: int
    waitlisted: int
    skipped: int


class RegistrationFieldIn(BaseModel):
    id: int | None = None       # presente: la domanda esiste già e tiene le sue risposte
    label: str = Field(min_length=1, max_length=160)
    kind: Literal["text", "choice", "checkbox"] = "text"
    options: list[str] = []
    required: bool = False

    @model_validator(mode="after")
    def _choices(self) -> RegistrationFieldIn:
        self.options = [o.strip() for o in self.options if o.strip()]
        if self.kind == "choice" and len(self.options) < 2:
            raise FieldProblem("«{domanda}»: servono almeno due scelte", domanda=self.label)
        return self


class RegistrationFieldOut(BaseModel):
    id: int
    label: str
    kind: str
    options: list[str]
    required: bool
    position: int


class WalkInIn(BaseModel):
    """Iscrizione 'al banco' creata dall'organizzatore per un giocatore presente.
    Senza email il giocatore è un ospite: gioca, ma non ha un account."""
    email: EmailStr | None = None
    display_name: OneLine = Field(min_length=2, max_length=160)
    wizards_account: str = ""
    mark_paid: bool = True
    answers: dict[int, str | bool] = {}
    entry_option_id: int | None = None


class TimerRestartIn(BaseModel):
    minutes: int = Field(default=50, ge=1, le=180)


class TimerExtendIn(BaseModel):
    minutes: int = Field(ge=1, le=120)


class TableExtendIn(BaseModel):
    minutes: int = Field(ge=1, le=120)


class ForgotPasswordIn(BaseModel):
    email: EmailStr
    # Quella della pagina: vale se l'account non ha ancora la sua.
    language: Language | None = None


class ResetPasswordIn(BaseModel):
    token: str
    new_password: NewPassword


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: NewPassword


class ChangeEmailIn(BaseModel):
    new_email: EmailStr
    password: str


class ConfirmEmailIn(BaseModel):
    token: str


class SeasonCreate(BaseModel):
    name: OneLine = Field(min_length=3, max_length=120)
    description: str = Field(default="", max_length=2000)
    starts_on: Day | None = None
    ends_on: Day | None = None
    points_win: int = Field(default=3, ge=0, le=100)
    points_draw: int = Field(default=1, ge=0, le=100)
    points_participation: int = Field(default=0, ge=0, le=100)
    points_champion_bonus: int = Field(default=0, ge=0, le=100)
    points_undefeated_bonus: int = Field(default=0, ge=0, le=100)
    drop_worst_scores: int = Field(default=0, ge=0, le=20)
    drop_above_tournaments: int = Field(default=4, ge=0, le=100)
    qualification_threshold: int | None = Field(default=None, ge=0)
    is_public: bool = True


class SeasonTournamentsIn(BaseModel):
    """Più tornei in una volta: quelli scelti dall'elenco del back-office."""
    tournament_ids: list[int] = Field(min_length=1, max_length=200)


class SeasonOut(BaseModel):
    id: int
    name: str
    slug: str | None = None
    description: str = ""
    starts_on: date | None = None
    ends_on: date | None = None
    points_win: int
    points_draw: int
    points_participation: int = 0
    points_champion_bonus: int = 0
    points_undefeated_bonus: int = 0
    drop_worst_scores: int = 0
    drop_above_tournaments: int = 4
    qualification_threshold: int | None = None
    is_public: bool = True
    is_active: bool
    tournament_count: int = 0
    organization_slug: str | None = None

    model_config = {"from_attributes": True}


class SeasonUpdate(BaseModel):
    name: OneLine | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = None
    starts_on: Day | None = None
    ends_on: Day | None = None
    points_win: int | None = Field(default=None, ge=0, le=100)
    points_draw: int | None = Field(default=None, ge=0, le=100)
    points_participation: int | None = Field(default=None, ge=0, le=100)
    points_champion_bonus: int | None = Field(default=None, ge=0, le=100)
    points_undefeated_bonus: int | None = Field(default=None, ge=0, le=100)
    drop_worst_scores: int | None = Field(default=None, ge=0, le=20)
    drop_above_tournaments: int | None = Field(default=None, ge=0, le=100)
    qualification_threshold: int | None = Field(default=None, ge=0)
    is_public: bool | None = None
    # Chiudere e riaprire il circuito: chiuso non prende tornei nuovi.
    is_active: bool | None = None


class SeriesPublicOut(BaseModel):
    season: SeasonOut
    tournaments: list[TournamentOut] = []
    leaderboard: list[LeaderboardRowOut] = []


class PlayerTagIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    color: str = Field(default="#d8b465", pattern=r"^#[0-9a-fA-F]{6}$")
    description: str = Field(default="", max_length=240)


class PlayerTagOut(BaseModel):
    id: int
    name: str
    color: str
    description: str = ""
    player_count: int = 0

    model_config = {"from_attributes": True}


class TaggedPlayerOut(BaseModel):
    """Chi porta un tag. Senza email: quella sta nella lista iscritti del torneo."""
    id: int
    display_name: str
    public_id: str = ""

    model_config = {"from_attributes": True}


class TagAssignIn(BaseModel):
    """Assegnazione singola o in blocco: la UI manda sempre una lista."""
    user_ids: list[int] = Field(min_length=1, max_length=500)


class DeskPlayerOut(TaggedPlayerOut):
    """Un cliente del negozio che si può iscrivere al banco, o perché non si può."""
    is_guest: bool = False
    tags: list[PlayerTagOut] = []
    blocked: Literal["", "already", "withdrawn", "suspended", "judge"] = ""


class DeskPlayersIn(TagAssignIn):
    """Chi iscrivere fra quelli che portano almeno uno di questi tag."""
    tag_ids: list[int] = Field(min_length=1, max_length=50)
    mark_paid: bool = False


class DeskPlayersOut(BaseModel):
    added: int
    waitlisted: int
    skipped: int


class LeaderboardRowOut(BaseModel):
    position: int
    player_name: str
    points: int
    wins: int
    draws: int
    losses: int
    tournaments_played: int
    # Tornei vinti: ognuno vale il bonus vincitore del circuito.
    titles: int = 0
    # Tornei chiusi senza perdere né pareggiare: ognuno vale il bonus imbattuto.
    undefeated: int = 0
    # Punti tolti dagli scarti: i punteggi di tappa peggiori, quando la regola vale.
    discarded: int = 0


class MyCircuitOut(BaseModel):
    """Un circuito in cui gioca chi chiama: la sua posizione e le righe da mostrare."""
    name: str
    slug: str
    position: int
    points: int
    leaderboard: list[LeaderboardRowOut] = []


class StaffIn(BaseModel):
    email: EmailStr
    role: Literal["head_judge", "scorekeeper", "judge"] = "judge"


class StaffRoleIn(BaseModel):
    role: Literal["head_judge", "scorekeeper", "judge"]


class StaffOut(BaseModel):
    id: int
    user_id: int
    display_name: str
    email: str
    role: str


class TournamentRoleOut(BaseModel):
    """Che cosa sei su questo torneo: serve alla UI per decidere cosa mostrare."""
    role: Literal["organizer", "head_judge", "scorekeeper", "judge", "player", "none"]
    can_manage_judges: bool


class PlayerHistoryRowOut(BaseModel):
    tournament_id: int
    public_id: str | None = None      # del torneo, per il link
    tournament_name: str
    starts_on: date
    format: str
    status: str
    placement: int | None = None
    record: str = ""
    points: int = 0
    event_type: str = "locals"
    # Ha chiuso fra i qualificati di un programma ufficiale (l'invito di un RCQ).
    invited: bool = False


class PushSubscriptionKeys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=255, pattern=r"^[A-Za-z0-9_\-=]+$")
    auth: str = Field(min_length=10, max_length=255, pattern=r"^[A-Za-z0-9_\-=]+$")


class PushSubscriptionIn(BaseModel):
    endpoint: str = Field(max_length=1000)
    keys: PushSubscriptionKeys
    lang: Language = "it"

    @field_validator("endpoint")
    @classmethod
    def _known_service(cls, value: str) -> str:
        if not is_push_service(value):
            raise ValueError("questo browser usa un servizio di notifiche che non conosciamo")
        return value


class PushUnsubscribeIn(BaseModel):
    endpoint: str = Field(max_length=1000)


class VapidKeyOut(BaseModel):
    public_key: str | None = None
    enabled: bool = False


class NotificationOut(BaseModel):
    """Una riga della campanella. La frase la scrive chi la mostra, da `kind` e
    `detail` (services/inbox.py). `headline` è quella italiana del server, coi
    segnaposto in `headline_params`: l'app la traduce coi dizionari del sito quando
    il tipo è più nuovo di lei, così un avviso nuovo non aspetta l'aggiornamento."""
    id: int
    kind: str
    context: str = ""
    title: str = ""
    body: str = ""
    detail: str = ""
    url: str = ""
    created_at: datetime
    read: bool = False
    # Il profilo di un figlio: la notifica è sua, la legge il genitore.
    for_name: str = ""
    headline: str = ""
    headline_params: dict[str, str] = {}


class NotificationsOut(BaseModel):
    items: list[NotificationOut]
    unread: int


class UnreadOut(BaseModel):
    unread: int
    # L'ultima notifica, letta o no: l'app chiede solo quelle dopo.
    latest_id: int = 0


class NotificationsReadIn(BaseModel):
    """Quali segnare come lette: senza `ids`, tutte."""
    ids: list[int] | None = Field(default=None, max_length=500)


class DeviceIn(BaseModel):
    """Il token che Firebase ha dato all'app, per svegliarla (services/fcm.py)."""
    token: str = Field(min_length=20, max_length=512, pattern=r"^[A-Za-z0-9_:.\-]+$")
    platform: Literal["android"] = "android"


class EventCreate(BaseModel):
    name: OneLine = Field(min_length=3, max_length=180)
    description: str = ""
    venue: str = Field(default="", max_length=180)
    city: str = Field(default="", max_length=120)
    starts_on: Day
    ends_on: Day | None = None
    is_public: bool = True


class EventUpdate(BaseModel):
    name: OneLine | None = Field(default=None, min_length=3, max_length=180)
    description: str | None = None
    venue: str | None = Field(default=None, max_length=180)
    city: str | None = Field(default=None, max_length=120)
    starts_on: Day | None = None
    ends_on: Day | None = None
    is_public: bool | None = None


class EventOut(BaseModel):
    id: int
    slug: str
    name: str
    description: str = ""
    venue: str = ""
    city: str = ""
    starts_on: date
    ends_on: date | None = None
    is_public: bool = True
    organization_slug: str | None = None
    tournament_count: int = 0

    model_config = {"from_attributes": True}


class WarningOut(BaseModel):
    """Qualcosa che il sistema accetta ma che quasi sempre e una svista.
    `warn` va risolto, `info` e una nota: solo i primi contano nei badge."""
    code: str
    level: str = Field(pattern="^(warn|info)$")
    message: str
    # Il messaggio a pezzi: la frase con i segnaposto e i loro valori, che il sito traduce.
    text: str = ""
    params: dict[str, str] = {}
    tournament_id: int | None = None


class EventOwnerOut(EventOut):
    """La manifestazione vista da chi la organizza. Gli avvisi stanno qui e non
    su EventOut, che e anche la risposta pubblica: cosi non possono uscire."""
    warnings: list[WarningOut] = []


class EventPublicOut(BaseModel):
    event: EventOut
    tournaments: list[TournamentOut] = []


class Day2In(BaseModel):
    """Chi passa alla seconda giornata. La lista sostituisce quella precedente:
    ripetere la chiamata con l'elenco giusto corregge un import sbagliato."""
    registration_ids: list[int] = Field(max_length=2000)


class Day2ConversionRow(BaseModel):
    archetype: str
    players: int
    day2: int
    conversion: float


class OrganizationCreateIn(BaseModel):
    name: OneLine = Field(min_length=2, max_length=160)
    slug: str = ""


class OrganizationOut(BaseModel):
    id: int
    slug: str
    name: str
    is_default: bool = False
    description: str = ""
    city: str = ""
    address: str = ""
    website: SavedAddress = ""
    logo_url: SavedAddress = ""
    latitude: float | None = None
    longitude: float | None = None
    is_premium: bool = False
    upcoming_count: int = 0
    past_count: int = 0
    distance_km: float | None = None
    # Solo in /organizations/mine: il ruolo di chi chiama nello staff.
    my_role: str | None = None
    # Idem: se i suoi tornei possono farsi pagare con carta.
    takes_cards: bool = False
    # Idem: quanti lo seguono. Chi, non lo sa nemmeno il negozio.
    followers_count: int | None = None
    # Idem: il canale Discord, "none", "on" o "gone" (su Discord non c'è più).
    discord: str | None = None
    # "wizards" per i negozi importati dal Wizards Store Locator, con il loro id lì.
    source: str = ""
    external_id: str = ""

    model_config = {"from_attributes": True}


class StoreCreate(BaseModel):
    name: OneLine = Field(min_length=2, max_length=120)
    city: str = Field(default="", max_length=120)


class FollowedStoreOut(BaseModel):
    slug: str
    name: str
    city: str = ""

    model_config = {"from_attributes": True}


class StoreMembershipOut(BaseModel):
    slug: str
    name: str
    role: str
    current: bool = False


class StoreMemberIn(BaseModel):
    email: EmailStr
    role: Literal["owner", "organizer"] = "organizer"


class StoreMemberRoleIn(BaseModel):
    role: Literal["owner", "organizer"]


class SuspensionIn(BaseModel):
    """Il giocatore si indica con l'email del suo account o, dalla lista iscritti, con l'id."""
    email: EmailStr | None = None
    user_id: int | None = None
    reason: str = Field(min_length=3, max_length=500)
    ends_on: date | None = None

    @model_validator(mode="after")
    def _someone(self) -> SuspensionIn:
        if not self.email and not self.user_id:
            raise ValueError("Indica il giocatore: email o id")
        return self


class SuspensionOut(BaseModel):
    id: int
    user_id: int
    display_name: str
    email: str
    reason: str
    ends_on: date | None = None
    created_at: datetime
    created_by_name: str | None = None
    lifted_at: datetime | None = None
    active: bool


class StoreMemberOut(BaseModel):
    user_id: int
    display_name: str
    email: str
    role: str
    created_at: datetime


class OrganizationUpdate(BaseModel):
    name: OneLine | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = None
    city: str | None = Field(default=None, max_length=120)
    address: str | None = Field(default=None, max_length=240)
    website: WebAddress | None = Field(default=None, max_length=240)
    logo_url: ImageAddress | None = Field(default=None, max_length=400)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)


class LocationIn(BaseModel):
    name: OneLine = Field(min_length=2, max_length=120)
    address: str = Field(default="", max_length=240)
    city: str = Field(default="", max_length=120)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    notes: str = ""


class LocationOut(LocationIn):
    id: int
    organization_id: int
    label: str = ""

    model_config = {"from_attributes": True}


class StoreProfileOut(BaseModel):
    """Pagina pubblica del negozio: anagrafica piu cosa c'e in calendario."""
    organization: OrganizationOut
    locations: list[LocationOut] = []
    upcoming: list[TournamentOut] = []
    past: list[TournamentOut] = []


class PublicStandingRow(BaseModel):
    position: int
    registration_id: int
    name: str
    points: int
    record: str
    archetype: str = ""
    decklist: str | None = None   # raw_text, solo se le liste sono pubbliche


class PublicResultsOut(BaseModel):
    tournament_id: int
    public_id: str | None = None
    name: str
    format: str
    starts_on: date
    start_time: str | None = None
    status: str
    standings_public: bool
    decklists_public: bool
    standings: list[PublicStandingRow] = []


class OrganizedTournamentRow(BaseModel):
    tournament_id: int
    public_id: str | None = None
    name: str
    format: str
    starts_on: date
    status: str
    registered_players: int = 0


class TournamentTemplateIn(BaseModel):
    """Un modello si salva da un torneo che esiste: le impostazioni sono già lì,
    e riscriverle in un secondo modulo sarebbe un secondo posto dove sbagliarle."""
    name: str = Field(min_length=2, max_length=120)
    from_tournament_id: int


class TournamentTemplateOut(BaseModel):
    id: int
    name: str
    created_at: datetime
    # I campi di TournamentCreate: li rilegge il modulo "Nuovo evento".
    payload: dict = {}


class PlayerBreakdownRow(BaseModel):
    """Il record di un giocatore in un formato o con un archetipo.

    Il totale non dice niente a chi vuole sapere dove è forte: un 60% complessivo
    può essere 75% in Modern e 40% in Legacy."""
    label: str
    tournaments: int = 0
    wins: int = 0
    draws: int = 0
    losses: int = 0
    # Percentuale sui match giocati, patte comprese al denominatore.
    win_rate: float = 0.0


class EloOut(BaseModel):
    """L'Elo di chi lo chiede, mai di un altro. `rating` è vuoto finché le partite sono poche."""
    rating: int | None
    games: int
    games_to_go: int
    provisional: bool


class PlayerPublicProfileOut(BaseModel):
    display_name: str
    # Identificativo casuale, non l'email: il profilo è pubblico.
    public_id: str = ""
    role: str = "player"
    tournaments_played: int = 0
    total_points: int = 0
    wins: int = 0
    draws: int = 0
    losses: int = 0
    rows: list[PlayerHistoryRowOut] = []
    organized: list[OrganizedTournamentRow] = []
    by_format: list[PlayerBreakdownRow] = []
    by_archetype: list[PlayerBreakdownRow] = []


class AuditLogOut(BaseModel):
    id: int
    action: str
    detail: str
    editor: str
    created_at: datetime


class MetaStatRow(BaseModel):
    archetype: str
    players: int
    wins: int
    draws: int
    losses: int
    win_rate: float


class RegenerateRoundIn(BaseModel):
    drop_registration_ids: list[int] = []
    # Il turno che si sta guardando: se intanto ne è nato un altro, non si rifà quello.
    round_id: int | None = None


class TournamentReportOut(BaseModel):
    tournament_id: int
    tournament_name: str
    starts_on: date
    format: str
    registrations: int
    paid_count: int
    revenue_cents: int
    currency: str


class PublicPairingOut(BaseModel):
    table_number: int
    player_a: str
    player_b: str | None
    result: str
    extra_seconds: int = 0
    ends_at: datetime | None = None   # fine effettiva del tavolo (round + extra)
    # Solo ai tavoli da tre o quattro: tutti i nomi in ordine di posto, e il posto di chi ha vinto.
    players: list[str] = []
    winner_seat: int | None = None


class PublicDisplayOut(BaseModel):
    tournament_name: str
    round_number: int | None
    round_ends_at: datetime | None
    matches_left: int = 0    # quelle senza un risultato: un bye non è una partita
    matches_total: int = 0
    pairings: list[PublicPairingOut] = []
    standings: list[StandingOut] = []


class RegistrationOut(BaseModel):
    id: int
    tournament_id: int
    player_id: int
    archetype: str
    wizards_account: str
    checked_in: bool
    dropped: bool
    waitlisted: bool = False
    day2: bool = False
    player: UserOut
    decklist_status: str = "missing"
    # Segmenti gia consegnati: "" e la lista principale.
    decklist_formats: list[str] = []
    payment_status: str = "pending"
    # Quanto deve questo iscritto: la quota di adesso meno il suo codice sconto.
    # La quota del torneo non basta a dirlo, e una pagina che promette una cifra
    # diversa da quella che il banco incassa è una pagina che mente.
    amount_due_cents: int = 0
    # Il tipo di biglietto scelto, "" per la quota del torneo.
    entry_option: str = ""
    entry_option_id: int | None = None
    # Il codice usato, da mostrare a chi l'ha usato ("hai usato AMICI20").
    discount_code: str = ""
    # Pod di draft, posto al tavolo del draft e tavolo fisso, se ci sono.
    pod: int | None = None
    pod_seat: int | None = None
    fixed_table: int | None = None
    team_id: int | None = None
    team_name: str | None = None
    team_seat: int | None = None
    game_handle: str = ""
    # Il link della stanza del torneo online: l'iscritto lo trova qui.
    online_link: str = ""
    # Ha scelto di pagare online e non ha ancora pagato: il posto è suo fino a qui.
    payment_due_by: datetime | None = None
    # Solo nella risposta all'iscrizione con pagamento online: dove andare a pagare.
    checkout_url: str = ""

    model_config = {"from_attributes": True}


class PublisherIdIn(BaseModel):
    publisher_id: str = Field(max_length=80)


class OfficialReportRowOut(BaseModel):
    position: int
    registration_id: int
    name: str
    publisher_id: str
    record: str
    points: int
    invited: bool


class OfficialReportOut(BaseModel):
    """Quello che l'editore chiede di un evento ufficiale: chi ha giocato, con che
    ID, come è finita e chi ha l'invito."""
    tournament_id: int
    name: str
    format: str
    starts_on: date
    status: str
    event_type: str
    sanction_id: str
    sanction_label: str
    publisher_id_label: str
    players: int
    rounds: int
    invites: int
    rows: list[OfficialReportRowOut]
    missing_ids: list[str]


class GameHandleIn(BaseModel):
    game_handle: str = Field(max_length=80)


class OrganizerRegistrationOut(RegistrationOut):
    player_email: str   # str, non EmailStr: output, non input
    decklist_id: int | None = None
    decklist_main_count: int | None = None
    decklist_side_count: int | None = None
    decklist_errors: str = ""
    decklist_raw_text: str = ""
    payment_id: int | None = None
    payment_provider: str | None = None
    decklist_revision_count: int = 0
    tags: list[PlayerTagOut] = []
    # Le risposte alle domande del torneo, per id della domanda.
    answers: dict[int, str] = {}
    prize_note: str = ""
    prize_given_at: datetime | None = None
    byes: int = 0
    # account | profile (un minore, gestito da un genitore) | guest (senza account)
    player_kind: str = "account"
    # Penalità prese negli altri tornei (senza le note): un judge vede i recidivi.
    prior_penalties: int = 0
    guardian_name: str | None = None
    guardian_email: str | None = None


class TournamentControlsIn(BaseModel):
    pairings_public: bool | None = None
    standings_public: bool | None = None
    decklists_public: bool | None = None
    decklist_deadline: datetime | None = None
    self_check_in_enabled: bool | None = None
    late_registration_enabled: bool | None = None
    registration_mode: str | None = Field(default=None, pattern="^(open|closed)$")
    round_timer_minutes: int | None = Field(default=None, ge=1, le=120)
    email_notifications_enabled: bool | None = None
    refund_policy: str | None = None
    email_notifications_enabled: bool | None = None
    legal_validation_enabled: bool | None = None


class TableAssignIn(BaseModel):
    """user_id nullo libera il tavolo."""
    user_id: int | None = None


class TableStatusIn(BaseModel):
    status: Literal["playing", "called", "attention"]


class DeckCheckIn(BaseModel):
    registration_id: int
    result: Literal["ok", "minor", "major", "not_found"] = "ok"
    note: str = Field(default="", max_length=500)


class DeckCheckOut(BaseModel):
    id: int
    registration_id: int
    player_name: str = ""
    round_number: int | None = None
    judge_name: str = ""
    result: str
    note: str = ""
    created_at: datetime

    model_config = {"from_attributes": True}


class ManualPairingIn(BaseModel):
    table_number: int = Field(gt=0)
    player_a_registration_id: int
    player_b_registration_id: int | None = None
    # Solo ai tavoli da quattro.
    player_c_registration_id: int | None = None
    player_d_registration_id: int | None = None

    @property
    def seated_ids(self) -> list[int]:
        return [rid for rid in (self.player_a_registration_id, self.player_b_registration_id,
                                self.player_c_registration_id, self.player_d_registration_id) if rid is not None]

    @classmethod
    def of(cls, table_number: int, seated_ids: list[int]) -> ManualPairingIn:
        names = ("player_a_registration_id", "player_b_registration_id",
                 "player_c_registration_id", "player_d_registration_id")
        return cls(table_number=table_number, **dict(zip(names, seated_ids, strict=False)))


class ManualRoundIn(BaseModel):
    # Il turno che si credeva di scrivere: se intanto è andato avanti, si rifiuta.
    number: int
    pairings: list[ManualPairingIn] = Field(min_length=1)


class BoardPlayerOut(BaseModel):
    registration_id: int
    name: str


class RoundBoardOut(BaseModel):
    """Il turno da scrivere a mano: la proposta del sito e chi ci gioca."""
    round_id: int | None = None   # nullo = un turno nuovo
    number: int
    phase: str
    pairings: list[ManualPairingIn]
    players: list[BoardPlayerOut]


class AnnouncementCreate(BaseModel):
    title: OneLine = Field(min_length=2, max_length=180)
    body: Prose = Field(min_length=2)
    send_email: bool = False
    # Lista vuota: a tutti gli iscritti. Con dei tag, solo a chi ne porta almeno uno.
    tag_ids: list[int] = Field(default_factory=list)


class AnnouncementOut(BaseModel):
    id: int
    tournament_id: int
    title: str
    body: str
    send_email: bool
    targeted: bool = False
    audience: str = ""
    created_at: datetime

    model_config = {"from_attributes": True}


class AnnouncementAudienceOut(BaseModel):
    """Quanti leggeranno un annuncio, prima di scriverlo: mandare a un
    sottoinsieme senza sapere quanto e grande e un errore facile."""
    recipients: int
    total: int
    label: str
    # A quanti arriva anche per email: gli altri non hanno mai aperto il loro account.
    emails: int = 0
    # Se "Invia anche via email" partira davvero: "ok", "tournament_off" (spenta
    # sul torneo, si accende da qui), "no_smtp" (manca il server di posta) o
    # "daily_limit" (chi scrive ne ha gia mandati troppi nelle ultime 24 ore).
    email_status: str = "ok"


class PenaltyCreate(BaseModel):
    registration_id: int
    round_id: int | None = None
    kind: str = Field(default="warning", pattern="^(warning|game_loss|match_loss|disqualification|note)$")
    note: str = ""
    is_private: bool = True


class PenaltyHistoryOut(BaseModel):
    """Una penalità del giocatore in un altro torneo, per chi lo arbitra ora."""
    tournament_id: int
    tournament_name: str
    starts_on: date
    store_name: str | None = None
    round_number: int | None = None
    kind: str
    note: str
    judge_name: str | None = None
    created_at: datetime


class PenaltyOut(BaseModel):
    id: int
    tournament_id: int
    registration_id: int
    judge_id: int
    round_id: int | None
    kind: str
    note: str
    is_private: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class RefundRequestIn(BaseModel):
    reason: str = ""


class RefundDecisionIn(BaseModel):
    approve: bool = True


class PlayerCardOut(BaseModel):
    registration: RegistrationOut
    payment: PaymentOut | None = None
    decklist: DecklistOut | None = None
    pairings: list[PairingOut]
    penalties: list[PenaltyOut]


class BracketMatchOut(BaseModel):
    pairing_id: int
    round_number: int
    table_number: int
    player_a: str
    player_b: str | None
    match_wins_a: int = 0
    match_wins_b: int = 0
    winner: str | None
    # Solo ai tavoli da tre o quattro: tutti i nomi in ordine di posto.
    players: list[str] = []


class DecklistCreate(BaseModel):
    raw_text: str = Field(min_length=5)
    # Sul sito e nell'app il nome è obbligatorio. Qui no: l'app già installata
    # incolla una lista senza nome, e deve poter continuare.
    archetype: str = Field(default="", max_length=120)
    # Vuoto = lista principale. Valorizzato sui segmenti di un evento misto.
    format: str = Field(default="", max_length=80)


class StorePaymentsOut(BaseModel):
    """Dove arrivano gli incassi online del negozio."""
    stripe_available: bool          # la piattaforma ha Stripe configurato
    stripe_status: str              # none | pending | active
    stripe_account_id: str = ""
    paypal_available: bool = False  # PAYPAL_PAYMENTS_ENABLED
    paypal_email: str = ""
    platform_fee_percent: float = 0.0


class StoreDiscordIn(BaseModel):
    webhook_url: str = Field(max_length=300)


class StoreChannelOut(BaseModel):
    channel: str
    visits: int
    signups: int


class StorePaypalIn(BaseModel):
    paypal_email: str = Field(default="", max_length=254, pattern=r"^([^@\s]+@[^@\s]+\.[^@\s]+)?$")


class StripeLinkOut(BaseModel):
    url: str


class LocatorImportIn(BaseModel):
    city: str = Field(min_length=2, max_length=80)
    distance_km: int = Field(default=50, ge=5, le=200)
    max_pages: int = Field(default=3, ge=1, le=10)


class LocatorImportOut(BaseModel):
    fetched: int
    created: int
    updated: int
    cancelled: int
    skipped: int
    stores_created: int


class LocatorStatusOut(BaseModel):
    enabled: bool
    imported_tournaments: int
    imported_stores: int


class ApiKeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class ApiKeyOut(BaseModel):
    id: int
    name: str
    prefix: str             # l'inizio della chiave, per riconoscerla
    created_at: datetime
    last_used_at: datetime | None = None
    created_by: str | None = None


class ApiKeyCreatedOut(ApiKeyOut):
    key: str                # in chiaro: solo nella risposta che la crea


class ApiTournamentOut(BaseModel):
    id: int
    name: str
    game: str
    format: str
    event_type: str
    status: str
    starts_on: date
    start_time: str | None = None
    place: str
    is_online: bool
    online_platform: str
    capacity: int
    registered_players: int
    entry_fee_cents: int
    currency: str
    structure: str
    current_round: int | None = None


class ApiPlayerOut(BaseModel):
    registration_id: int
    name: str
    checked_in: bool
    dropped: bool
    waitlisted: bool


class ApiPairingOut(BaseModel):
    table: int
    player_a: str
    player_b: str | None = None
    result: str
    match_wins_a: int
    match_wins_b: int
    draws: int
    # Solo ai tavoli da tre o quattro: tutti i nomi in ordine di posto, e il posto di chi ha vinto.
    players: list[str] = []
    winner_seat: int | None = None


class ApiPairingsOut(BaseModel):
    round: int
    phase: str
    ends_at: datetime | None = None
    pairings: list[ApiPairingOut]


class SavedDeckIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    game: str = Field(default="mtg", max_length=20)
    format: str = Field(default="", max_length=80)
    archetype: str = Field(default="", max_length=120)
    raw_text: str = Field(default="", max_length=20_000)

    @field_validator("name", "format", "archetype")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()


class DeckNamesOut(BaseModel):
    names: list[str]


class RenamedCardOut(BaseModel):
    """Una carta che il server ha riportato al nome inglese (services/card_names.py)."""
    typed: str
    name: str

    model_config = {"from_attributes": True}


class SavedDeckOut(BaseModel):
    id: int
    name: str
    game: str
    format: str
    archetype: str
    raw_text: str
    main_count: int
    side_count: int
    # Le regole del formato, senza rete: la legalità delle carte si chiede a parte.
    errors: list[str]
    updated_at: datetime
    # Solo nella risposta a chi ha appena salvato.
    renamed: list[RenamedCardOut] = []


class DeckValidateIn(BaseModel):
    raw_text: str = Field(default="", max_length=20_000)
    game: str = Field(default="mtg", max_length=20)
    format: str = Field(default="", max_length=80)
    # Chiede a Scryfall se le carte sono legali nel formato (serve la rete).
    legality: bool = False


class DeckValidateOut(BaseModel):
    main_count: int
    side_count: int
    status: str
    errors: list[str]


class CardLookupIn(BaseModel):
    game: str = Field(default="mtg", max_length=20)
    names: list[str] = Field(default_factory=list, max_length=250)


class CardOut(BaseModel):
    query: str
    found: bool
    name: str
    mana_cost: str
    type_line: str
    category: str
    image: str
    image_small: str = ""
    url: str = ""               # la pagina della carta su Scryfall
    cmc: float = 0


class ArchiveDeckOut(BaseModel):
    """Una lista dell'archivio pubblico: chi l'ha giocata, dove e come è andata."""
    decklist_id: int
    registration_id: int
    tournament_id: int
    tournament_name: str
    starts_on: date
    store_name: str | None = None
    store_slug: str | None = None
    format: str
    position: int
    players: int
    player_name: str
    # Per aprire il profilo pubblico (player.html?p=…); nullo per gli ospiti.
    player_public_id: str | None = None
    archetype: str
    record: str
    points: int
    main_count: int
    side_count: int


class ArchiveDeckDetailOut(ArchiveDeckOut):
    raw_text: str


class ArchivePageOut(BaseModel):
    total: int
    page: int
    per_page: int
    items: list[ArchiveDeckOut]


class ArchetypeShareOut(BaseModel):
    archetype: str
    lists: int
    share: float        # percentuale delle liste
    top8: int
    wins: int
    # I Top 8 dell'archetipo in ciascuno di `ArchiveMetaOut.stages`, nello stesso ordine.
    spark: list[int] = []


class MetaStageOut(BaseModel):
    """Un torneo delle barre del mosaico: gli ultimi del periodo, dal più vecchio."""
    tournament_id: int
    name: str
    starts_on: date


class CardShareOut(BaseModel):
    name: str
    lists: int
    share: float        # percentuale delle liste che la giocano
    copies: float       # copie in media, main e sideboard insieme


class FormatShareOut(BaseModel):
    format: str
    lists: int


class ArchiveMetaOut(BaseModel):
    total_lists: int
    archetypes: list[ArchetypeShareOut]
    top_cards: list[CardShareOut]
    stages: list[MetaStageOut] = []
    # Quante liste ha ogni formato, dal più giocato: la pagina parte dal primo,
    # perché un metagame di tutti i formati insieme non dice niente.
    formats: list[FormatShareOut] = []


class MatchupCellOut(BaseModel):
    """Come va `archetype` contro `opponent`: i match visti dalla sua parte."""
    archetype: str
    opponent: str
    wins: int
    losses: int
    draws: int
    win_rate: float     # percentuale, un pareggio vale mezza vittoria


class ArchiveMatchupsOut(BaseModel):
    archetypes: list[str]   # righe e colonne della matrice, dal più giocato
    matches: int
    cells: list[MatchupCellOut]


class DecklistOut(BaseModel):
    id: int
    registration_id: int
    format: str = ""
    # Il giocatore deve poter rileggere la propria lista per correggerla e vederla.
    raw_text: str = ""
    # Il nome del mazzo, che sta sull'iscrizione.
    archetype: str = ""
    main_count: int
    side_count: int
    status: str
    validation_errors: str
    submitted_at: datetime
    # Solo nella risposta a chi ha appena mandato la lista.
    renamed: list[RenamedCardOut] = []

    model_config = {"from_attributes": True}


class CheckoutCreate(BaseModel):
    provider: str = Field(pattern="^(stripe|paypal)$")


class PaymentOut(BaseModel):
    id: int
    provider: str
    status: str
    amount_cents: int
    currency: str
    checkout_url: str
    refund_reason: str = ""

    model_config = {"from_attributes": True}


class SandboxPaymentOut(BaseModel):
    id: int
    status: str


class PaypalCaptureIn(BaseModel):
    """L'ordine che PayPal rimette nell'indirizzo di ritorno (`token`)."""
    order_id: str = Field(min_length=1, max_length=64)


class SeatOut(BaseModel):
    registration_id: int
    name: str
    handle: str = ""      # il nome in gioco: solo nei propri abbinamenti di un torneo online


class PairingOut(BaseModel):
    id: int
    table_number: int
    player_a: str
    player_a_registration_id: int
    player_b: str | None = None
    player_b_registration_id: int | None = None
    result: str = ""
    match_wins_a: int = 0
    match_wins_b: int = 0
    draws: int = 0
    extra_seconds: int = 0
    assigned_judge_id: int | None = None
    assigned_judge_name: str = ""
    table_status: str = "playing"
    report_id: int | None = None
    report_status: str = ""
    report_score: str = ""
    report_reporter_registration_id: int | None = None
    report_reporter_name: str = ""
    # I nomi in gioco dei due giocatori: solo nei propri abbinamenti di un torneo online.
    player_a_handle: str = ""
    player_b_handle: str = ""
    # Solo nei propri abbinamenti: la chiamata al judge la annulla chi l'ha fatta.
    judge_called_by_me: bool = False
    # Solo ai tavoli da tre o quattro: chi ci gioca in ordine di posto, il posto di chi ha
    # vinto (nessuno se è patta), quelli di chi ha perso a tavolino, e quello proposto (0 è patta).
    seats: list[SeatOut] = []
    winner_seat: int | None = None
    lost_seats: list[int] = []
    report_winner_seat: int | None = None


class RoundFormatIn(BaseModel):
    format: str | None = Field(default=None, max_length=80)


class RoundOut(BaseModel):
    id: int
    tournament_id: int
    number: int
    phase: str
    # Nullo = il formato del torneo. Valorizzato sui segmenti a formato diverso.
    format: str | None = None
    is_published: bool
    starts_at: datetime | None
    ends_at: datetime | None
    # Abbinato prima della correzione di un risultato: gli incontri possono essere sbagliati.
    outdated: bool = False
    pairings: list[PairingOut]


class PairingResultIn(BaseModel):
    match_wins_a: int = Field(default=0, ge=0, le=2)
    match_wins_b: int = Field(default=0, ge=0, le=2)
    draws: int = Field(default=0, ge=0, le=0)
    # Ai tavoli da tre o quattro basta questo: il posto di chi ha vinto, 0 se è patta.
    winner_seat: int | None = Field(default=None, ge=0, le=4)

    @model_validator(mode="after")
    def _a_whole_result(self):
        if self.winner_seat is None and not {"match_wins_a", "match_wins_b"} <= self.model_fields_set:
            raise ValueError("Risultato non ammesso")
        return self


class PairingResultRejectIn(BaseModel):
    note: str = ""


class StandingOut(BaseModel):
    position: int
    registration_id: int
    name: str
    # Chi si è ritirato resta in classifica con quello che ha fatto, ma dal
    # turno dopo non viene più abbinato: va detto, o sembra un errore.
    dropped: bool = False
    pod: int = 1
    points: int
    record: str
    match_win_percentage: float
    opponent_match_win_percentage: float
    # Non tutti i giochi le usano: One Piece e Pokémon non guardano i giochi.
    game_win_percentage: float = 0.0
    opponent_game_win_percentage: float = 0.0
    opponent_opponent_win_percentage: float = 0.0   # solo Pokémon


# Risolve la forward reference "StandingOut" usata in PublicDisplayOut
PublicDisplayOut.model_rebuild()


class LegalOut(BaseModel):
    """Chi gestisce il sito: nome, email, indirizzo e partita IVA, per privacy e termini."""
    name: str = ""
    email: str = ""
    address: str = ""
    vat_id: str = ""
    complete: bool = False


class PageHitIn(BaseModel):
    """Una pagina vista: dove, da dove, e quanto è largo lo schermo (per mobile/desktop)."""
    path: str = Field(max_length=300)
    referrer: str = Field(default="", max_length=1000)
    width: int = Field(default=0, ge=0, le=20000)
    # Da un link del negozio (`&da=instagram`): il canale, e il torneo o il negozio della pagina.
    channel: str = Field(default="", max_length=300)
    ref: str = Field(default="", max_length=300)


class AnalyticsDayOut(BaseModel):
    day: date
    views: int
    entries: int
    visitors: int = 0


class AnalyticsCountOut(BaseModel):
    label: str
    count: int


class AnalyticsOut(BaseModel):
    enabled: bool
    total_views: int
    total_entries: int
    total_visitors: int = 0
    days: list[AnalyticsDayOut]
    pages: list[AnalyticsCountOut]
    referrers: list[AnalyticsCountOut]
    devices: list[AnalyticsCountOut]


# ── Segnalazioni ──────────────────────────────────────────
class TicketCreate(BaseModel):
    """Chi apre sceglie a chi: l'organizzatore del torneo, o chi tiene il sito."""
    scope: Literal["organizer", "admin"] = "admin"
    tournament_id: int | None = None
    subject: OneLine = Field(min_length=3, max_length=180)
    body: Prose = Field(min_length=3, max_length=4000)


class OrganizerRequestIn(BaseModel):
    """Il modulo con cui un giocatore chiede di organizzare tornei."""
    store_name: OneLine = Field(min_length=2, max_length=120)
    city: OneLine = Field(min_length=2, max_length=120)
    message: Prose = Field(default="", max_length=2000)


class TicketMessageIn(BaseModel):
    body: Prose = Field(min_length=1, max_length=4000)


class TicketMessageOut(BaseModel):
    id: int
    author_id: int
    author_name: str
    body: str
    created_at: datetime
    model_config = {"from_attributes": True}


class TicketKeepIn(BaseModel):
    keep: bool


class TicketOut(BaseModel):
    id: int
    scope: str
    kind: str = "general"
    status: str
    subject: str
    tournament_id: int | None = None
    tournament_name: str | None = None
    opened_by_id: int
    opened_by_name: str
    created_at: datetime
    updated_at: datetime
    keep: bool = False
    expires_on: date | None = None   # quando si cancella da sola, se è chiusa
    messages: list[TicketMessageOut] = []
    model_config = {"from_attributes": True}


class BulkRegistrationsIn(BaseModel):
    """Un'azione su più iscritti insieme, scelti dalla scheda Giocatori."""
    registration_ids: list[int] = Field(min_length=1, max_length=500)


class BulkResultOut(BaseModel):
    """Quanti ne ha presi e chi è rimasto fuori, con il motivo."""
    done: int
    skipped: list[str] = []
