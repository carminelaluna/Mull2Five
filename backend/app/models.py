import secrets
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    or_,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.core.clock import local_zone
from backend.app.db import Base, UtcDateTime


class UserRole(StrEnum):
    PLAYER = "player"
    ORGANIZER = "organizer"
    ADMIN = "admin"


class StaffRole(StrEnum):
    """Incarico sul singolo torneo, indipendente dal ruolo dell'account: lo stesso
    utente può essere capojudge a un torneo, judge a un altro e giocatore a un terzo.

    Lo **scorekeeper** tiene il tabellone: un judge riporta il risultato dal
    tavolo, lui lo conferma prima che entri in classifica. Dove non c'è, i
    judge scrivono direttamente, come prima.
    """
    HEAD_JUDGE = "head_judge"
    SCOREKEEPER = "scorekeeper"
    JUDGE = "judge"


class StoreRole(StrEnum):
    """Ruolo nello staff del negozio. Il titolare decide chi ne fa parte; gli
    organizzatori creano e gestiscono tutti i tornei del negozio."""
    OWNER = "owner"
    ORGANIZER = "organizer"


class TournamentStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    RUNNING = "running"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class EventType(StrEnum):
    """Tassonomia con cui il giocatore filtra: risponde a "che serata e?", non
    a "che formato si gioca?" (quello resta il campo format)."""
    LOCALS = "locals"
    PRERELEASE = "prerelease"
    RCQ = "rcq"
    STORE_CHAMPIONSHIP = "store_championship"
    PREMIER = "premier"
    OTHER = "other"


class RulesEnforcementLevel(StrEnum):
    REGULAR = "Regular"
    COMPETITIVE = "Competitive"
    PROFESSIONAL = "Professional"


class TournamentStructure(StrEnum):
    SWISS = "swiss"
    SINGLE_ELIMINATION = "single_elimination"
    SWISS_TOPCUT = "swiss_topcut"
    # Tutti contro tutti, da 3 a 8 giocatori (services/round_robin.py). I suoi turni hanno fase "swiss".
    ROUND_ROBIN = "round_robin"
    # Si raccolgono iscrizioni, pagamenti e presenze, senza turni né classifica:
    # una serata casual, un draft tra amici, una presentazione.
    REGISTRATION_ONLY = "registration_only"


class RegistrationMode(StrEnum):
    OPEN = "open"
    INVITE_ONLY = "invite_only"
    CLOSED = "closed"


class PaymentStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"   # pagato con un metodo lento: i soldi arrivano fra giorni, o non arrivano
    PAID = "paid"
    FAILED = "failed"
    REFUNDED = "refunded"
    REFUND_REQUESTED = "refund_requested"


class DecklistStatus(StrEnum):
    MISSING = "missing"
    SUBMITTED = "submitted"
    VALID = "valid"
    INVALID = "invalid"


class TableStatus(StrEnum):
    """Stato che il judge imposta a mano sul tavolo. Quello che si puo dedurre
    dai dati (risultato presente, tempo extra, referto in conflitto) resta
    dedotto: qui ci va solo cio che il software non puo sapere da solo."""
    PLAYING = "playing"
    CALLED = "called"        # chiamato a referto
    ATTENTION = "attention"  # richiede un judge


class DeckCheckResult(StrEnum):
    OK = "ok"
    MINOR = "minor"          # discrepanza lieve, lista corretta
    MAJOR = "major"          # errore che comporta penalita
    NOT_FOUND = "not_found"  # lista non consegnata


class ResultReportStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    CONFLICT = "conflict"
    SUPERSEDED = "superseded"   # ne è arrivata un'altra, o il risultato c'è già


DECKLIST_LOCK_MINUTES = 30   # default: liste chiuse 30 minuti prima dell'inizio


def now_utc() -> datetime:
    return datetime.now(UTC)


class Event(Base):
    """Contenitore di tornei che si svolgono insieme: un weekend con main event
    e side event, una convention. Chi ha un ruolo qui ce l'ha su tutti i tornei
    dentro, cosi lo staff si nomina una volta sola per tutto il fine settimana."""
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    organizer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    slug: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(180))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    venue: Mapped[str] = mapped_column(String(180), default="", server_default="")
    city: Mapped[str] = mapped_column(String(120), default="", server_default="")
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_public: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)

    organizer: Mapped["User"] = relationship()
    tournaments: Mapped[list["Tournament"]] = relationship(back_populates="event")


class EventStaff(Base):
    """Staff nominato sull'intero evento. Vale su ogni torneo che contiene:
    a un weekend non si rinomina lo stesso capojudge dieci volte."""
    __tablename__ = "event_staff"
    __table_args__ = (UniqueConstraint("event_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(32), default=StaffRole.JUDGE)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)

    user: Mapped["User"] = relationship()
    event: Mapped[Event] = relationship()


class Organization(Base):
    """Tenant: il negozio/organizzazione che ospita i tornei. Ogni organizer e
    torneo appartiene a un'organizzazione; il listing pubblico può essere filtrato
    per tenant (header X-Mull2Five-Org o slug). Esiste sempre un'org di default."""
    __tablename__ = "organizations"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    # Profilo pubblico del negozio: senza questi la pagina store non ha nulla da dire.
    # server_default perché la riga di default nasce da una INSERT grezza in db.py.
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    city: Mapped[str] = mapped_column(String(120), default="", server_default="")
    address: Mapped[str] = mapped_column(String(240), default="", server_default="")
    website: Mapped[str] = mapped_column(String(240), default="", server_default="")
    logo_url: Mapped[str] = mapped_column(String(400), default="", server_default="")
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_premium: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    # Incassi online al negozio: l'account Stripe collegato (Connect Express) e se
    # può già incassare; l'email PayPal che riceve gli ordini.
    stripe_account_id: Mapped[str] = mapped_column(String(64), default="", server_default="")
    stripe_charges_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    paypal_email: Mapped[str] = mapped_column(String(254), default="", server_default="")
    # Il webhook del suo canale Discord ("id/token"): un segreto, vedi services/discord.py.
    discord_webhook: Mapped[str] = mapped_column(String(200), default="", server_default="")
    # Negozi importati (source "wizards"): l'id della scheda sul Wizards Store Locator.
    source: Mapped[str] = mapped_column(String(20), default="", server_default="")
    external_id: Mapped[str] = mapped_column(String(40), default="", server_default="", index=True)
    # Chiuso perché chi lo gestiva da solo ha eliminato l'account (`close_store`):
    # resta per lo storico dei tornei, senza nome né indirizzo, e non è fra i negozi.
    closed_at: Mapped[datetime | None] = mapped_column(UtcDateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)


class Location(Base):
    """Una sede del negozio: dove si gioca. Un negozio con due punti vendita, o che
    affitta una sala per gli eventi grandi, ne ha più d'una; il torneo sceglie la
    sua e ne eredita indirizzo e coordinate (per la ricerca per distanza)."""
    __tablename__ = "locations"

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    address: Mapped[str] = mapped_column(String(240), default="", server_default="")
    city: Mapped[str] = mapped_column(String(120), default="", server_default="")
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Accessibilità, parcheggio, piano: quello che serve sapere prima di arrivare.
    notes: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)

    @property
    def label(self) -> str:
        """Come si scrive la sede sotto il nome del torneo."""
        return ", ".join(part for part in (self.name, self.address, self.city) if part)


class StoreMember(Base):
    """Chi lavora per il negozio: più account sugli stessi tornei."""
    __tablename__ = "store_members"
    __table_args__ = (UniqueConstraint("organization_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(32), default=StoreRole.ORGANIZER)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)

    user: Mapped["User"] = relationship()


class StoreFollow(Base):
    """Chi segue un negozio: riceve l'avviso dei suoi tornei nuovi. Al negozio si dice
    quanti sono, mai chi (services/store_follows.py)."""
    __tablename__ = "store_follows"
    __table_args__ = (UniqueConstraint("user_id", "organization_id", name="uq_store_follows_user_store"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)


class Suspension(Base):
    """Un giocatore escluso dagli eventi di un negozio: il motivo e fino a quando.
    Non si cancella: revocarla lascia scritto chi l'ha tolta e quando."""
    __tablename__ = "suspensions"

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    reason: Mapped[str] = mapped_column(Text)
    # Vuota: vale finché qualcuno non la revoca.
    ends_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)
    lifted_at: Mapped[datetime | None] = mapped_column(UtcDateTime(timezone=True), nullable=True)
    lifted_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    user: Mapped["User"] = relationship(foreign_keys=[user_id])
    created_by: Mapped["User | None"] = relationship(foreign_keys=[created_by_id])

    def is_active(self, today: date) -> bool:
        return self.lifted_at is None and (self.ends_on is None or self.ends_on >= today)


class TournamentSeries(Base):
    """Tornei che si ripetono (il venerdì sera, il primo sabato del mese): ogni
    data resta un torneo a sé, la serie serve a crearli e a modificarli insieme."""
    __tablename__ = "tournament_series"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(180))
    frequency: Mapped[str] = mapped_column(String(20))
    organizer_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    organization_id: Mapped[int | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)


class DiscountCode(Base):
    """Uno sconto sulla quota, legato a un torneo.

    Serve al negozio per riempire un evento: il gruppo che porta quattro amici,
    il buono dato a chi è arrivato primo il mese scorso. Il codice si scrive
    all'iscrizione e resta attaccato a quell'iscritto, perché il conto va rifatto
    uguale al pagamento — anche settimane dopo, anche se intanto il codice è
    stato esaurito o tolto.

    O una percentuale o un importo, mai tutt'e due: "20% e anche 5 euro" non
    vuol dire niente, e chi lo scrive non sa cosa sta scontando.
    """
    __tablename__ = "discount_codes"
    __table_args__ = (UniqueConstraint("tournament_id", "code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(
        ForeignKey("tournaments.id", ondelete="CASCADE"), index=True
    )
    code: Mapped[str] = mapped_column(String(32))
    percent_off: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    cents_off: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # 0 = senza limite. `uses` cresce a ogni iscrizione che lo usa.
    max_uses: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    uses: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)


class EntryOption(Base):
    """Un tipo di biglietto, al posto della quota: «Torneo e cena, 30 €».

    La quota del torneo resta il biglietto di base, di chi non ha scelto. Il prezzo
    non si cambia: chi l'ha preso lo paga quanto gli era stato detto. Nel codice non
    si chiama «ticket», perché quelli sono le segnalazioni.
    """
    __tablename__ = "entry_options"
    __table_args__ = (UniqueConstraint("tournament_id", "name", name="uq_entry_options_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey("tournaments.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    price_cents: Mapped[int] = mapped_column(Integer)
    places: Mapped[int] = mapped_column(Integer, default=0, server_default="0")   # 0 = senza limite
    closed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")


class TournamentTemplate(Base):
    """Le impostazioni di un torneo, messe da parte col loro nome.

    "Duplica" serve il venerdì dopo; un modello serve a settembre, quando il
    torneo di giugno da copiare non si trova più. Dentro c'è la stessa roba che
    manda il modulo "Nuovo evento" — formato, posti, quota, pagamenti, sede —
    tranne la data, che un modello non può avere.
    """
    __tablename__ = "tournament_templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    # I campi di TournamentCreate in JSON: il modulo li rilegge così com'erano.
    # Una tabella con una colonna per impostazione andrebbe cambiata a ogni
    # impostazione nuova, e nessuno se ne ricorderebbe.
    payload: Mapped[str] = mapped_column(Text, default="{}")
    organization_id: Mapped[int | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)


class RegistrationField(Base):
    """Una domanda in più all'iscrizione, decisa dall'organizzatore: la taglia
    della maglietta, l'archetipo del mazzo, "accetto il regolamento"."""
    __tablename__ = "registration_fields"

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey("tournaments.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(20), default="text")    # text | choice | checkbox
    # Le scelte possibili, una per riga (solo per "choice").
    options: Mapped[str] = mapped_column(Text, default="", server_default="")
    required: Mapped[bool] = mapped_column(Boolean, default=False)
    position: Mapped[int] = mapped_column(Integer, default=0)

    @property
    def option_list(self) -> list[str]:
        return [line for line in self.options.splitlines() if line.strip()]


class RegistrationAnswer(Base):
    __tablename__ = "registration_answers"
    __table_args__ = (UniqueConstraint("registration_id", "field_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    registration_id: Mapped[int] = mapped_column(
        ForeignKey("registrations.id", ondelete="CASCADE"), index=True
    )
    field_id: Mapped[int] = mapped_column(ForeignKey("registration_fields.id", ondelete="CASCADE"))
    value: Mapped[str] = mapped_column(Text, default="")


class Team(Base):
    """Una squadra di un torneo a squadre: i giocatori siedono ai posti A, B, C
    e a ogni turno giocano contro il posto corrispondente della squadra avversaria."""
    __tablename__ = "teams"

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey("tournaments.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)


class ApiKey(Base):
    """Una chiave dell'API pubblica del negozio (routers/public_api.py). Nel
    database resta solo l'hash: la chiave in chiaro si vede una volta."""
    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(80))
    prefix: Mapped[str] = mapped_column(String(16))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)
    last_used_at: Mapped[datetime | None] = mapped_column(UtcDateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(UtcDateTime(timezone=True), nullable=True)


class SavedDeck(Base):
    """Una lista salvata dal giocatore: la ritrova quando si iscrive a un torneo."""
    __tablename__ = "saved_decks"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    game: Mapped[str] = mapped_column(String(20), default="mtg", server_default="mtg")
    name: Mapped[str] = mapped_column(String(120))
    format: Mapped[str] = mapped_column(String(80), default="")
    archetype: Mapped[str] = mapped_column(String(120), default="")
    raw_text: Mapped[str] = mapped_column(Text, default="")
    # Dei nomi sono ancora da portare in inglese: li finisce services/deck_check.py.
    names_pending: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)


def new_public_id() -> str:
    """L'identificativo del profilo pubblico: dodici caratteri casuali."""
    return secrets.token_urlsafe(9)[:12]


# Senza i caratteri che si scambiano a leggerli o a dettarli: 0 e o, 1, i e l.
_CODE_LETTERS = "abcdefghjkmnpqrstuvwxyz"


def new_tournament_code() -> str:
    """Il codice di un torneo nei link: dieci caratteri casuali. Comincia con una
    lettera, così non si confonde mai con il numero dei link più vecchi."""
    rest = (secrets.choice(_CODE_LETTERS + "23456789") for _ in range(9))
    return secrets.choice(_CODE_LETTERS) + "".join(rest)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    # L'indirizzo del profilo pubblico: casuale, così un link condiviso non
    # rivela l'email e non si possono cercare le persone per indirizzo.
    public_id: Mapped[str] = mapped_column(String(16), unique=True, index=True, default=new_public_id)
    display_name: Mapped[str] = mapped_column(String(160))
    role: Mapped[str] = mapped_column(String(32), default=UserRole.PLAYER)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Aumenta quando cambia la password o si esce da tutti i dispositivi: i token
    # emessi prima (che portano la versione vecchia) smettono di valere.
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Quando ha accettato termini e informativa privacy alla registrazione.
    terms_accepted_at: Mapped[datetime | None] = mapped_column(UtcDateTime(timezone=True), nullable=True)
    # Quando ha dimostrato che l'email è sua (services/email_confirmation.py). Vuoto:
    # il sito non gli scrive dei tornei.
    email_confirmed_at: Mapped[datetime | None] = mapped_column(UtcDateTime(timezone=True), nullable=True)
    # In che lingua scrivergli (services/email_texts.py). Vuota: non l'ha ancora detta, e vale l'italiano.
    language: Mapped[str | None] = mapped_column(String(5), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)
    # Profilo gestito (un minore): niente email né password, lo iscrive e lo segue
    # l'account del genitore.
    guardian_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # Ospite iscritto al banco senza email: gioca, ma non ha un account.
    is_guest: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")

    guardian: Mapped["User | None"] = relationship(remote_side="User.id", foreign_keys=[guardian_id])
    tournaments: Mapped[list["Tournament"]] = relationship(back_populates="organizer")
    registrations: Mapped[list["Registration"]] = relationship(
        back_populates="player", foreign_keys="Registration.player_id"
    )
    push_subscriptions: Mapped[list["PushSubscription"]] = relationship(back_populates="user")

    @property
    def kind(self) -> str:
        """account, profilo gestito da un genitore, o ospite senza account."""
        return "guest" if self.is_guest else "profile" if self.guardian_id else "account"

    @property
    def email_confirmed(self) -> bool:
        return self.email_confirmed_at is not None


class UserIdentity(Base):
    """Un modo di entrare che non è la password: oggi l'account Google.

    `subject` è l'identificativo che Google dà alla persona (il `sub` dell'id_token):
    non cambia se cambia l'email, quindi è lui a dire chi entra. Un account Google
    vale per un solo utente, e un utente ha al più un account per fornitore.
    """
    __tablename__ = "user_identities"
    __table_args__ = (
        UniqueConstraint("provider", "subject", name="uq_user_identities_provider_subject"),
        UniqueConstraint("user_id", "provider", name="uq_user_identities_user_provider"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(32))
    subject: Mapped[str] = mapped_column(String(255))
    # L'email dell'account Google quando è stato collegato: per mostrarla nel profilo.
    email: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)


class PushSubscription(Base):
    """Un browser con le notifiche accese (services/browser_push.py).

    `lang` è la lingua della pagina quando si è iscritto: la notifica arriva a
    pagina chiusa, e la frase la scrive il server. `token_version` fa come in
    `DeviceToken`: "Esci da tutti i dispositivi" o un cambio di password lo
    spengono finché non si rientra."""
    __tablename__ = "push_subscriptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = mapped_column(Text, unique=True)
    p256dh: Mapped[str] = mapped_column(String(255))
    auth: Mapped[str] = mapped_column(String(255))
    lang: Mapped[str] = mapped_column(String(5), default="it", server_default="it")
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)

    user: Mapped[User] = relationship(back_populates="push_subscriptions")


class Notification(Base):
    """Una riga dello storico della campanella (services/inbox.py).

    La frase non si salva: si salva il tipo (`kind`) e i pezzi che la frase
    contiene — il torneo, il turno, la cifra — e la scrive chi la mostra, nella
    lingua di chi legge. `title` e `body` sono testo libero scritto da qualcuno
    (un annuncio, una segnalazione), e quello resta com'è."""
    __tablename__ = "notifications"
    __table_args__ = (Index("idx_notifications_user_created", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(32))
    context: Mapped[str] = mapped_column(String(200), default="")   # di solito il nome del torneo
    title: Mapped[str] = mapped_column(String(200), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    detail: Mapped[str] = mapped_column(String(64), default="")     # il turno, la cifra
    url: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)
    read_at: Mapped[datetime | None] = mapped_column(UtcDateTime(timezone=True), nullable=True)


class DeviceToken(Base):
    """Un telefono con l'app, da svegliare con Firebase quando arriva una
    notifica nuova (services/fcm.py). `token` è quello che Firebase dà all'app.

    `token_version` è quella dell'account quando il telefono si è registrato:
    "Esci da tutti i dispositivi", un reset della password o Google che prende
    il posto della password la cambiano, e quel telefono non si sveglia più
    finché non si rientra."""
    __tablename__ = "device_tokens"
    __table_args__ = (UniqueConstraint("token", name="uq_device_tokens_token"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token: Mapped[str] = mapped_column(String(512))
    platform: Mapped[str] = mapped_column(String(16), default="android")
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)
    last_seen_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)


def new_draw_seed() -> int:
    return secrets.randbits(62)


class Tournament(Base):
    __tablename__ = "tournaments"
    __table_args__ = (Index("idx_tournaments_event_type", "event_type"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # Il torneo nei link (`ref`). Può mancare: durante un deploy la versione
    # vecchia del sito crea ancora tornei, e non sa di doverlo scrivere.
    public_id: Mapped[str | None] = mapped_column(
        String(16), unique=True, index=True, nullable=True, default=new_tournament_code
    )
    organizer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    organization_id: Mapped[int | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(180), index=True)
    format: Mapped[str] = mapped_column(String(80))
    event_type: Mapped[str] = mapped_column(String(40), default=EventType.LOCALS, index=True)
    # Il gioco decide formati, spareggi e regole di mazzo: vedi backend/app/games.py.
    game: Mapped[str] = mapped_column(String(20), default="mtg", server_default="mtg", index=True)
    # Match in svizzera al meglio di 1, 2 o 3 (i playoff sono sempre al meglio di 3).
    best_of: Mapped[int] = mapped_column(Integer, default=3, server_default="3")
    # Spento, il pulsante della patta intenzionale sparisce; le patte a tempo restano.
    allow_intentional_draws: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    rules_enforcement_level: Mapped[str] = mapped_column(String(40), default="Competitive")
    venue: Mapped[str] = mapped_column(String(180), default="")
    city: Mapped[str] = mapped_column(String(120), default="", server_default="")
    # Coordinate del luogo: se assenti vale la posizione del negozio.
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    starts_on: Mapped[date] = mapped_column(Date)
    start_time: Mapped[str | None] = mapped_column(String(5), nullable=True)  # "HH:MM"
    capacity: Mapped[int] = mapped_column(Integer)
    entry_fee_cents: Mapped[int] = mapped_column(Integer, default=0)
    currency: Mapped[str] = mapped_column(String(3), default="EUR")
    status: Mapped[str] = mapped_column(String(32), default=TournamentStatus.DRAFT)
    structure: Mapped[str] = mapped_column(String(32), default=TournamentStructure.SWISS)
    swiss_rounds: Mapped[int] = mapped_column(Integer, default=0)
    # 0 = automatica, secondo quanti giocano (top_cut_for in services/bracket.py).
    top_cut_size: Mapped[int] = mapped_column(Integer, default=0)
    decklist_required: Mapped[bool] = mapped_column(Boolean, default=True)
    decklist_deadline: Mapped[datetime | None] = mapped_column(UtcDateTime(timezone=True), nullable=True)
    check_in_required: Mapped[bool] = mapped_column(Boolean, default=False)
    self_check_in_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    late_registration_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    registration_mode: Mapped[str] = mapped_column(String(32), default=RegistrationMode.OPEN)
    pairings_public: Mapped[bool] = mapped_column(Boolean, default=False)
    standings_public: Mapped[bool] = mapped_column(Boolean, default=True)
    decklists_public: Mapped[bool] = mapped_column(Boolean, default=True)
    round_timer_minutes: Mapped[int] = mapped_column(Integer, default=50)
    refund_policy: Mapped[str] = mapped_column(Text, default="")
    invite_code_required: Mapped[bool] = mapped_column(Boolean, default=False)
    email_notifications_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    legal_validation_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    description: Mapped[str] = mapped_column(Text, default="")
    # Metodi di pagamento accettati per l'iscrizione
    pay_at_event: Mapped[bool] = mapped_column(Boolean, default=True)   # al banco, in loco
    pay_stripe: Mapped[bool] = mapped_column(Boolean, default=False)    # online via Stripe
    pay_paypal: Mapped[bool] = mapped_column(Boolean, default=False)    # online via PayPal
    season_id: Mapped[int | None] = mapped_column(
        ForeignKey("seasons.id", ondelete="SET NULL"), nullable=True, index=True
    )
    event_id: Mapped[int | None] = mapped_column(
        ForeignKey("events.id", ondelete="SET NULL"), nullable=True, index=True
    )
    location_id: Mapped[int | None] = mapped_column(
        ForeignKey("locations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    series_id: Mapped[int | None] = mapped_column(
        ForeignKey("tournament_series.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # Giocatori per pod di draft; 0 = niente pod.
    pod_size: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Quanti giocano allo stesso tavolo: 2, o 4 in Commander (services/multiplayer.py).
    table_size: Mapped[int] = mapped_column(Integer, default=2, server_default="2")
    points_win: Mapped[int] = mapped_column(Integer, default=3, server_default="3")
    points_draw: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    points_loss: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # 1: individuale; 2 o 3: a squadre (Team Sealed, Team Constructed).
    team_size: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    # Torneo online: dove si gioca (games.py, online_platforms) e il link della
    # stanza o del server Discord, che vedono solo gli iscritti e lo staff.
    is_online: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    online_platform: Mapped[str] = mapped_column(String(30), default="", server_default="")
    online_link: Mapped[str] = mapped_column(String(300), default="", server_default="")
    # Programmi ufficiali: l'ID dell'evento presso l'editore (EventLink per Magic)
    # e quanti dei primi in classifica ricevono un invito (1 in un RCQ).
    sanction_id: Mapped[str] = mapped_column(String(60), default="", server_default="")
    invites: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Tornei "vetrina" importati (source "wizards"): l'iscrizione si fa presso il
    # negozio, dalla pagina dell'evento sul Wizards Event Locator.
    source: Mapped[str] = mapped_column(String(20), default="", server_default="")
    external_id: Mapped[str] = mapped_column(String(40), default="", server_default="", index=True)
    external_url: Mapped[str] = mapped_column(String(400), default="", server_default="")
    # Quando è partito il promemoria del giorno prima. Serve scritto, non dedotto:
    # il compito che lo manda gira ogni ora, e senza questa data ogni passaggio
    # rimanderebbe la stessa email a tutti gli iscritti.
    reminder_sent_at: Mapped[datetime | None] = mapped_column(UtcDateTime(timezone=True), nullable=True)
    # Quando l'abbiamo detto a chi segue il negozio (services/store_follows.py): una volta sola.
    followers_told_at: Mapped[datetime | None] = mapped_column(UtcDateTime(timezone=True), nullable=True)
    # Il seme dei sorteggi (`draw` in services/pairings.py). Non esce mai dal
    # server: chi lo sa calcola gli abbinamenti prima degli altri. Vuoto sui
    # tornei nati prima, che tengono il sorteggio di allora.
    draw_seed: Mapped[int | None] = mapped_column(BigInteger, nullable=True, default=new_draw_seed)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)

    location: Mapped["Location | None"] = relationship()

    @property
    def ref(self) -> str:
        """Cosa scrivere in un link: il codice, o il numero se il torneo non ce l'ha."""
        return self.public_id or str(self.id)

    @property
    def place(self) -> str:
        """Dove si gioca: il luogo scritto a mano vince, altrimenti la sede scelta."""
        return self.venue or (self.location.label if self.location else "")

    @property
    def place_city(self) -> str:
        """La città: quella del torneo, o quella della sede scelta."""
        return self.city or (self.location.city if self.location else "")

    @property
    def starts_at(self) -> datetime | None:
        """Data e ora di inizio. None senza un orario valido: la sola data non
        basta a dire quando si comincia."""
        if not self.start_time:
            return None
        try:
            hh, mm = (int(part) for part in self.start_time.split(":"))
        except (ValueError, TypeError):
            return None
        return datetime.combine(self.starts_on, time(hh, mm), tzinfo=local_zone())

    @property
    def entered_afterwards(self) -> bool:
        """Creato dopo il giorno in cui si è giocato: un torneo di carta, o di un
        altro programma, riportato qui."""
        return bool(self.created_at and self.created_at.astimezone(local_zone()).date() > self.starts_on)

    @property
    def decklist_locks_at(self) -> datetime | None:
        """Istante in cui le liste si chiudono: la deadline esplicita, altrimenti 30
        minuti prima dell'orario di inizio. None se l'organizzatore non ha fissato
        nulla, o se il torneo è inserito a cose fatte (le liste nascerebbero
        chiuse): in quel caso a chiudere è solo l'avvio del torneo."""
        if self.decklist_deadline:
            deadline = self.decklist_deadline
            return deadline if deadline.tzinfo else deadline.replace(tzinfo=UTC)
        if self.entered_afterwards:
            return None
        start = self.starts_at
        return start - timedelta(minutes=DECKLIST_LOCK_MINUTES) if start else None

    @property
    def decklist_locked(self) -> bool:
        """A torneo avviato o concluso le liste sono sempre chiuse."""
        if self.status in {TournamentStatus.RUNNING, TournamentStatus.COMPLETED, TournamentStatus.CANCELLED}:
            return True
        locks_at = self.decklist_locks_at
        return bool(locks_at and datetime.now(UTC) > locks_at)

    organizer: Mapped[User] = relationship(back_populates="tournaments")
    event: Mapped[Event | None] = relationship(back_populates="tournaments")
    store: Mapped[Organization | None] = relationship()
    registrations: Mapped[list["Registration"]] = relationship(back_populates="tournament")
    rounds: Mapped[list["Round"]] = relationship(back_populates="tournament")
    announcements: Mapped[list["Announcement"]] = relationship(back_populates="tournament")
    invite_codes: Mapped[list["InviteCode"]] = relationship(back_populates="tournament")


class Registration(Base):
    __tablename__ = "registrations"
    __table_args__ = (
        UniqueConstraint("tournament_id", "player_id"),
        Index("idx_registrations_tournament", "tournament_id"),
        Index("idx_registrations_player", "player_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey("tournaments.id", ondelete="CASCADE"))
    player_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    archetype: Mapped[str] = mapped_column(String(120), default="")
    wizards_account: Mapped[str] = mapped_column(String(80), default="")
    # Bye assegnati prima del torneo (a chi ha vinto una qualificazione, per
    # esempio): salta i primi turni della svizzera e li vince.
    byes: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Tavolo fisso (accessibilità, scelta del judge): i suoi match si giocano lì.
    fixed_table: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Pod di draft e posto al tavolo del draft.
    pod: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pod_seat: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Nei tornei a squadre: la squadra e il posto (1 = A, 2 = B, 3 = C).
    team_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id", ondelete="SET NULL"), nullable=True, index=True)
    team_seat: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Nei tornei online: il nome con cui l'avversario lo trova (l'Arena ID, per esempio).
    game_handle: Mapped[str] = mapped_column(String(80), default="", server_default="")
    # Il premio consegnato a fine torneo: cosa, quando e da chi. Ogni consegna e
    # ogni annullamento finiscono anche nel registro del torneo.
    prize_note: Mapped[str] = mapped_column(String(240), default="", server_default="")
    prize_given_at: Mapped[datetime | None] = mapped_column(UtcDateTime(timezone=True), nullable=True)
    prize_given_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    checked_in: Mapped[bool] = mapped_column(Boolean, default=False)
    dropped: Mapped[bool] = mapped_column(Boolean, default=False)
    waitlisted: Mapped[bool] = mapped_column(Boolean, default=False)
    # Quando è entrato dalla lista d'attesa e deve pagare online: da qui partono
    # le WAITLIST_PAY_HOURS. Su chi è di nuovo in lista vuol dire che il posto
    # l'ha già avuto e non l'ha pagato: la coda lo mette dietro agli altri.
    promoted_at: Mapped[datetime | None] = mapped_column(UtcDateTime(timezone=True), nullable=True)
    # Chi ha scelto di pagare online non è iscritto finché non paga: il posto è
    # suo fino a quest'ora, poi l'iscrizione sparisce (release_unpaid_holds).
    # Nulla per chi paga al banco, per i tornei gratuiti e dopo il pagamento.
    payment_due_by: Mapped[datetime | None] = mapped_column(UtcDateTime(timezone=True), nullable=True)
    # Il codice sconto usato all'iscrizione: resta qui, così il conto al
    # pagamento è lo stesso che il giocatore ha visto iscrivendosi.
    discount_code_id: Mapped[int | None] = mapped_column(
        ForeignKey("discount_codes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # Il tipo di biglietto scelto. Vuoto: la quota del torneo.
    entry_option_id: Mapped[int | None] = mapped_column(
        ForeignKey("entry_options.id", ondelete="SET NULL"), nullable=True, index=True
    )
    day2: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)

    tournament: Mapped[Tournament] = relationship(back_populates="registrations")
    team: Mapped["Team | None"] = relationship()
    discount_code: Mapped["DiscountCode | None"] = relationship()
    entry_option: Mapped["EntryOption | None"] = relationship()
    # player_id, non prize_given_by_id: anche chi consegna il premio è un utente.
    player: Mapped[User] = relationship(back_populates="registrations", foreign_keys=[player_id])
    decklists: Mapped[list["Decklist"]] = relationship(
        back_populates="registration", cascade="all, delete-orphan"
    )

    @property
    def decklist(self) -> "Decklist | None":
        """La lista principale. Tutto il codice che non sa nulla di segmenti
        continua a leggere `registration.decklist` e trova quella giusta."""
        return next((d for d in self.decklists if not d.format), None)

    def decklist_for(self, fmt: str) -> "Decklist | None":
        return next((d for d in self.decklists if d.format == (fmt or "")), None)
    decklist_revisions: Mapped[list["DecklistRevision"]] = relationship(back_populates="registration")
    payment: Mapped["Payment"] = relationship(back_populates="registration", uselist=False)


class Decklist(Base):
    """Una lista per segmento di formato.

    `format` vuoto e la lista principale, il caso normale di un torneo a formato
    unico. In un evento misto ce n'e una per porzione ("Booster Draft", "Modern").
    Vuoto e non NULL di proposito: in SQL NULL != NULL, quindi con NULL il vincolo
    di unicita non impedirebbe due liste principali sulla stessa iscrizione.
    """
    __tablename__ = "decklists"
    __table_args__ = (
        UniqueConstraint("registration_id", "format"),
        Index("idx_decklists_registration", "registration_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    registration_id: Mapped[int] = mapped_column(
        ForeignKey("registrations.id", ondelete="CASCADE"), index=True
    )
    format: Mapped[str] = mapped_column(String(80), default="", server_default="")
    raw_text: Mapped[str] = mapped_column(Text)
    main_count: Mapped[int] = mapped_column(Integer, default=0)
    side_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(32), default=DecklistStatus.SUBMITTED)
    validation_errors: Mapped[str] = mapped_column(Text, default="")
    submitted_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)
    # Dei nomi sono ancora da portare in inglese: li finisce services/deck_check.py.
    names_pending: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")

    registration: Mapped[Registration] = relationship(back_populates="decklists")

    @property
    def archetype(self) -> str:
        return self.registration.archetype


class DecklistRevision(Base):
    __tablename__ = "decklist_revisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    registration_id: Mapped[int] = mapped_column(ForeignKey("registrations.id", ondelete="CASCADE"), index=True)
    edited_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    raw_text: Mapped[str] = mapped_column(Text)
    main_count: Mapped[int] = mapped_column(Integer, default=0)
    side_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(32), default=DecklistStatus.SUBMITTED)
    validation_errors: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)

    registration: Mapped[Registration] = relationship(back_populates="decklist_revisions")
    edited_by: Mapped[User] = relationship()


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (Index("idx_payments_registration", "registration_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    registration_id: Mapped[int] = mapped_column(
        ForeignKey("registrations.id", ondelete="CASCADE"), unique=True
    )
    provider: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), default=PaymentStatus.PENDING)
    amount_cents: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="EUR")
    provider_checkout_id: Mapped[str] = mapped_column(String(255), default="")
    provider_payment_id: Mapped[str] = mapped_column(String(255), default="")
    checkout_url: Mapped[str] = mapped_column(Text, default="")
    refund_reason: Mapped[str] = mapped_column(Text, default="")
    refund_requested_at: Mapped[datetime | None] = mapped_column(UtcDateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)
    paid_at: Mapped[datetime | None] = mapped_column(UtcDateTime(timezone=True), nullable=True)
    # Chi riceve l'incasso: "stripe:acct_…" o "paypal:email" per il negozio, vuoto per la piattaforma.
    payee: Mapped[str] = mapped_column(String(300), default="", server_default="")

    registration: Mapped[Registration] = relationship(back_populates="payment")


class Round(Base):
    __tablename__ = "rounds"
    __table_args__ = (
        UniqueConstraint("tournament_id", "number"),
        Index("idx_rounds_tournament", "tournament_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey("tournaments.id", ondelete="CASCADE"))
    number: Mapped[int] = mapped_column(Integer)
    phase: Mapped[str] = mapped_column(String(32), default="swiss")
    # Segmento a formato diverso (draft ai primi turni, constructed dopo).
    # Nullo significa: il formato del torneo.
    format: Mapped[str | None] = mapped_column(String(80), nullable=True)
    is_published: Mapped[bool] = mapped_column(Boolean, default=True)
    starts_at: Mapped[datetime | None] = mapped_column(UtcDateTime(timezone=True), nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(UtcDateTime(timezone=True), nullable=True)
    # Un risultato di prima è stato corretto quando questo turno era già
    # abbinato: in Regia compare l'avviso, finché il turno non si rifà.
    outdated: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)

    tournament: Mapped[Tournament] = relationship(back_populates="rounds")
    pairings: Mapped[list["Pairing"]] = relationship(back_populates="round")


class Pairing(Base):
    __tablename__ = "pairings"
    __table_args__ = (Index("idx_pairings_round", "round_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(ForeignKey("rounds.id", ondelete="CASCADE"))
    table_number: Mapped[int] = mapped_column(Integer)
    player_a_registration_id: Mapped[int] = mapped_column(ForeignKey("registrations.id"), index=True)
    player_b_registration_id: Mapped[int | None] = mapped_column(
        ForeignKey("registrations.id"), nullable=True, index=True
    )
    # Terzo e quarto posto: solo ai tavoli da quattro.
    player_c_registration_id: Mapped[int | None] = mapped_column(
        ForeignKey("registrations.id"), nullable=True, index=True
    )
    player_d_registration_id: Mapped[int | None] = mapped_column(
        ForeignKey("registrations.id"), nullable=True, index=True
    )
    # Da 1 a 4, solo ai tavoli da quattro: chi ha vinto. Lì `result` è "W", o "D" se è patta.
    winner_seat: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # I posti di chi ha perso a tavolino mentre gli altri continuano: "13" sono il primo e il terzo.
    lost_seats: Mapped[str] = mapped_column(String(4), default="", server_default="")
    result: Mapped[str] = mapped_column(String(20), default="")
    match_wins_a: Mapped[int] = mapped_column(Integer, default=0)
    match_wins_b: Mapped[int] = mapped_column(Integer, default=0)
    draws: Mapped[int] = mapped_column(Integer, default=0)
    # Secondi extra concessi a questo tavolo (es. ruling del judge): si sommano
    # alla scadenza del round per ottenere la fine effettiva del singolo tavolo.
    extra_seconds: Mapped[int] = mapped_column(Integer, default=0)
    # Chi segue questo tavolo a fine round: il team vede la sala coperta a
    # colpo d'occhio invece di chiedersi chi sta guardando cosa.
    assigned_judge_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    table_status: Mapped[str] = mapped_column(
        String(20), default=TableStatus.PLAYING, server_default="playing"
    )

    round: Mapped[Round] = relationship(back_populates="pairings")
    assigned_judge: Mapped["User | None"] = relationship(foreign_keys=[assigned_judge_id])
    player_a: Mapped[Registration] = relationship(foreign_keys=[player_a_registration_id])
    player_b: Mapped[Registration | None] = relationship(foreign_keys=[player_b_registration_id])
    player_c: Mapped[Registration | None] = relationship(foreign_keys=[player_c_registration_id])
    player_d: Mapped[Registration | None] = relationship(foreign_keys=[player_d_registration_id])

    # Chi siede a un tavolo si chiede solo qui: a mano ci si scorda il terzo e il quarto.
    @property
    def seated(self) -> list[Registration]:
        """Chi gioca a questo tavolo, in ordine di posto. Uno solo: è un bye."""
        return [r for r in (self.player_a, self.player_b, self.player_c, self.player_d) if r]

    @property
    def seated_ids(self) -> list[int]:
        return [rid for column in self.seat_columns() if (rid := getattr(self, column.key))]

    @property
    def is_multiplayer(self) -> bool:
        """Un tavolo da tre o da quattro: si segna chi ha vinto, non un punteggio."""
        return self.player_c_registration_id is not None

    @property
    def lost_ids(self) -> list[int]:
        """Chi ha perso a tavolino a un tavolo che continua."""
        return [self.seated_ids[int(seat) - 1] for seat in self.lost_seats or ""]

    @property
    def is_decided(self) -> bool:
        """C'è già un risultato, o qualcuno ha perso a tavolino: gli abbinamenti non si toccano più."""
        return bool(self.player_b_registration_id and (self.result or self.lost_seats))

    @property
    def winner_id(self) -> int | None:
        """L'iscrizione che ha vinto. Nessuno se è patta, o se si gioca ancora."""
        if self.result == "W":
            return self.seated_ids[self.winner_seat - 1]
        return {"A": self.player_a_registration_id, "B": self.player_b_registration_id}.get(self.result)

    @property
    def outcomes(self) -> dict[int, str]:
        """Com'è andata a ognuno: "win", "loss" o "draw". Vuoto finché si gioca; un bye è vinto."""
        if self.player_b_registration_id is None:
            return {self.player_a_registration_id: "win"}
        if not self.result:
            return {}
        won, lost = self.winner_id, self.lost_ids
        return {rid: "win" if rid == won else "loss" if won or rid in lost else "draw" for rid in self.seated_ids}

    @classmethod
    def seat_columns(cls) -> tuple:
        return (cls.player_a_registration_id, cls.player_b_registration_id,
                cls.player_c_registration_id, cls.player_d_registration_id)

    @classmethod
    def has_seat(cls, registration_id):
        """La condizione SQL: questa iscrizione gioca a questo tavolo."""
        return or_(*(column == registration_id for column in cls.seat_columns()))


class PairingResultReport(Base):
    __tablename__ = "pairing_result_reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    pairing_id: Mapped[int] = mapped_column(ForeignKey("pairings.id", ondelete="CASCADE"), index=True)
    # Chi propone il risultato: un giocatore (la sua iscrizione) oppure un
    # judge (il suo utente). Uno dei due, mai tutti e due.
    reporter_registration_id: Mapped[int | None] = mapped_column(
        ForeignKey("registrations.id", ondelete="CASCADE"), nullable=True
    )
    reported_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    match_wins_a: Mapped[int] = mapped_column(Integer, default=0)
    match_wins_b: Mapped[int] = mapped_column(Integer, default=0)
    draws: Mapped[int] = mapped_column(Integer, default=0)
    # Ai tavoli da quattro: il posto di chi ha vinto, 0 se è patta.
    winner_seat: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default=ResultReportStatus.PENDING)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)
    resolved_at: Mapped[datetime | None] = mapped_column(UtcDateTime(timezone=True), nullable=True)

    pairing: Mapped[Pairing] = relationship()
    reporter: Mapped["Registration | None"] = relationship()
    reported_by: Mapped["User | None"] = relationship()


class Announcement(Base):
    __tablename__ = "announcements"

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey("tournaments.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(180))
    body: Mapped[str] = mapped_column(Text)
    send_email: Mapped[bool] = mapped_column(Boolean, default=False)
    # Mirato o no: e questo a decidere chi legge, non il numero di destinatari.
    # Un annuncio mandato a un tag che nessuno porta ha zero destinatari e resta
    # privato; se lo si deducesse dalle righe, diventerebbe pubblico.
    targeted: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    # I nomi dei tag destinatari, congelati al momento dell'invio. E una riga di
    # storia, non una chiave: se il tag viene rinominato o cancellato, resta
    # scritto a chi era stato mandato.
    audience: Mapped[str] = mapped_column(String(240), default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)

    tournament: Mapped[Tournament] = relationship(back_populates="announcements")
    author: Mapped[User] = relationship()
    recipients: Mapped[list["AnnouncementRecipient"]] = relationship(
        back_populates="announcement", cascade="all, delete-orphan"
    )


class AnnouncementRecipient(Base):
    """Chi doveva ricevere un annuncio mirato. Esiste solo per gli annunci con
    destinatari scelti: senza righe, l'annuncio e per tutti gli iscritti, e chi si
    iscrive dopo lo vede comunque.

    La platea si fissa all'invio invece di ricalcolarla dai tag a ogni lettura,
    altrimenti togliere un tag nasconderebbe a un giocatore un messaggio che ha
    gia ricevuto per email, e cancellarlo renderebbe pubblico un annuncio che
    pubblico non era."""
    __tablename__ = "announcement_recipients"
    __table_args__ = (
        UniqueConstraint("announcement_id", "user_id"),
        Index("idx_announcement_recipients_user", "user_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    announcement_id: Mapped[int] = mapped_column(
        ForeignKey("announcements.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)

    announcement: Mapped[Announcement] = relationship(back_populates="recipients")


class Penalty(Base):
    __tablename__ = "penalties"

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey("tournaments.id", ondelete="CASCADE"), index=True)
    registration_id: Mapped[int] = mapped_column(ForeignKey("registrations.id", ondelete="CASCADE"), index=True)
    judge_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    round_id: Mapped[int | None] = mapped_column(ForeignKey("rounds.id", ondelete="SET NULL"), nullable=True)
    kind: Mapped[str] = mapped_column(String(40), default="warning")
    note: Mapped[str] = mapped_column(Text, default="")
    is_private: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)

    registration: Mapped[Registration] = relationship()
    judge: Mapped[User] = relationship()
    round: Mapped[Round | None] = relationship()


class DeckCheck(Base):
    """Esito di un controllo lista. Sopravvive alla rigenerazione di un round:
    e un atto del torneo, non uno stato del turno."""
    __tablename__ = "deck_checks"

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey("tournaments.id", ondelete="CASCADE"), index=True)
    registration_id: Mapped[int] = mapped_column(ForeignKey("registrations.id", ondelete="CASCADE"), index=True)
    round_id: Mapped[int | None] = mapped_column(ForeignKey("rounds.id", ondelete="SET NULL"), nullable=True)
    judge_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    result: Mapped[str] = mapped_column(String(20), default=DeckCheckResult.OK)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)

    registration: Mapped[Registration] = relationship()
    judge: Mapped[User] = relationship()


class Season(Base):
    """Circuito del negozio: raggruppa tornei e somma i punti per la leaderboard.

    Nato come "stagione" interna, ha ora una pagina pubblica propria (slug) con
    periodo, descrizione e soglia di qualificazione.
    """
    __tablename__ = "seasons"

    id: Mapped[int] = mapped_column(primary_key=True)
    organizer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    organization_id: Mapped[int | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str | None] = mapped_column(String(120), unique=True, index=True, nullable=True)
    description: Mapped[str] = mapped_column(Text, default="")
    starts_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    ends_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    points_win: Mapped[int] = mapped_column(Integer, default=3)
    points_draw: Mapped[int] = mapped_column(Integer, default=1)
    # Punti bonus a chi vince il torneo, e soglia sopra cui si e qualificati.
    points_participation: Mapped[int] = mapped_column(Integer, default=0)
    points_champion_bonus: Mapped[int] = mapped_column(Integer, default=0)
    # Bonus a chi vince tutti i match di un torneo concluso (i bye contano come vittorie).
    points_undefeated_bonus: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Scarti: con più di `drop_above_tournaments` tornei giocati nel circuito, a
    # ognuno si tolgono i suoi `drop_worst_scores` punteggi di tappa peggiori
    # (una tappa saltata vale 0). Zero scarti: si somma tutto.
    drop_worst_scores: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    drop_above_tournaments: Mapped[int] = mapped_column(Integer, default=4, server_default="4")
    qualification_threshold: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_public: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)

    organizer: Mapped[User] = relationship()
    tournaments: Mapped[list[Tournament]] = relationship()


class PlayerTag(Base):
    """Etichetta che il negozio applica ai propri giocatori (es. "Commander",
    "Nuovo", "Judge"): serve a filtrare gli iscritti e a mandare annunci mirati."""
    __tablename__ = "player_tags"
    __table_args__ = (UniqueConstraint("organization_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    color: Mapped[str] = mapped_column(String(9), default="#d8b465")
    description: Mapped[str] = mapped_column(String(240), default="")
    # Chi l'ha creato. Conta per i tag nati nel negozio di default, prima che
    # servisse un negozio per usarli: chi li ha creati se li porta nel suo.
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)

    assignments: Mapped[list["PlayerTagAssignment"]] = relationship(
        back_populates="tag", cascade="all, delete-orphan"
    )


class PlayerTagAssignment(Base):
    """Un tag su un giocatore. L'etichetta vale dentro il negozio che l'ha creata:
    lo stesso utente puo essere "Habitue" da un tenant e sconosciuto da un altro."""
    __tablename__ = "player_tag_assignments"
    __table_args__ = (UniqueConstraint("tag_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tag_id: Mapped[int] = mapped_column(ForeignKey("player_tags.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    assigned_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)

    tag: Mapped[PlayerTag] = relationship(back_populates="assignments")
    user: Mapped[User] = relationship(foreign_keys=[user_id])


class TournamentStaff(Base):
    """Staff giudicante di un singolo torneo. Sia il capojudge sia il judge possono
    inserire risultati, dare penalità ed estendere il tempo di un tavolo; nessuno dei
    due può eliminare il torneo o vedere i pagamenti (restano a load_owned_tournament).
    In più il capojudge nomina e rimuove i judge sotto di lui: è l'organizzatore a
    nominare lui, e ce n'è al massimo uno per torneo."""
    __tablename__ = "tournament_staff"
    __table_args__ = (
        UniqueConstraint("tournament_id", "user_id"),
        Index("idx_tournament_staff_user", "user_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey("tournaments.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(32), default=StaffRole.JUDGE)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)

    user: Mapped[User] = relationship()
    tournament: Mapped[Tournament] = relationship()


class AuditLog(Base):
    """Traccia azioni sensibili dell'organizzatore (es. correzione risultati a
    torneo concluso): chi, quando, cosa."""
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey("tournaments.id", ondelete="CASCADE"), index=True)
    editor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(64))
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)

    editor: Mapped[User] = relationship()


class InviteCode(Base):
    __tablename__ = "invite_codes"
    __table_args__ = (UniqueConstraint("tournament_id", "code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey("tournaments.id", ondelete="CASCADE"))
    code: Mapped[str] = mapped_column(String(80))
    max_uses: Mapped[int] = mapped_column(Integer, default=1)
    used_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)

    tournament: Mapped[Tournament] = relationship(back_populates="invite_codes")


class PageView(Base):
    """Le visite al sito, contate per giorno, pagina, sito di provenienza e tipo
    di schermo. Niente cookie, niente IP, niente utenti: solo numeri aggregati,
    così non serve il consenso (vedi routers/site.py e cookie.html)."""
    __tablename__ = "page_views"
    __table_args__ = (UniqueConstraint("day", "path", "referrer", "device", name="uq_page_views"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    path: Mapped[str] = mapped_column(String(120))
    # Solo il dominio da cui si arriva ("google.com"); vuoto: diretto o dal sito stesso.
    referrer: Mapped[str] = mapped_column(String(120), default="", server_default="")
    device: Mapped[str] = mapped_column(String(10), default="desktop", server_default="desktop")
    views: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Le pagine da cui si entra nel sito: una per visita.
    entries: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class StoreChannelDay(Base):
    """Le visite e le iscrizioni arrivate a un negozio da un canale (Instagram, il volantino…),
    contate per giorno. Mai chi: services/store_channels.py."""
    __tablename__ = "store_channel_days"
    __table_args__ = (UniqueConstraint("organization_id", "day", "channel", name="uq_store_channel_days"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    day: Mapped[date] = mapped_column(Date)
    channel: Mapped[str] = mapped_column(String(20))
    visits: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    signups: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class AnalyticsDay(Base):
    """Il giorno delle statistiche: il segreto con cui si calcolano i codici dei
    visitatori e quanti ne sono arrivati. Il segreto si cancella il giorno dopo,
    così i codici rimasti non riportano più a nessuno."""
    __tablename__ = "analytics_days"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    salt: Mapped[str] = mapped_column(String(64), default="", server_default="")
    visitors: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class VisitorDay(Base):
    """Un codice per visitatore e per giorno, per non contarlo due volte.
    Non contiene IP né user agent: solo l'impronta con il segreto del giorno."""
    __tablename__ = "visitor_days"
    __table_args__ = (UniqueConstraint("day", "code", name="uq_visitor_days"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    code: Mapped[str] = mapped_column(String(32))

class TicketScope(StrEnum):
    """A chi va la segnalazione: al negozio che organizza, o a chi tiene il sito."""
    ORGANIZER = "organizer"
    ADMIN = "admin"


class TicketKind(StrEnum):
    """Una segnalazione scritta a mano, o il modulo "Chiedi di organizzare" del
    profilo, che l'admin accetta con un pulsante (services/organizer_requests.py)."""
    GENERAL = "general"
    ORGANIZER = "organizer"


class TicketStatus(StrEnum):
    OPEN = "open"          # aperta, nessuno ha ancora risposto
    ANSWERED = "answered"  # risposta data, si aspetta il giocatore
    CLOSED = "closed"


class Ticket(Base):
    """Una segnalazione aperta da un giocatore.

    Due livelli, e non uno solo: quello che riguarda un torneo (un risultato
    sbagliato, un pagamento, un compagno da aggiungere) lo risolve chi lo
    organizza; quello che riguarda il sito (un account, una cosa rotta) arriva
    a noi. Il giocatore sceglie il destinatario aprendola.
    """

    __tablename__ = "tickets"
    __table_args__ = (Index("idx_tickets_opened_by", "opened_by_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    opened_by_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    scope: Mapped[str] = mapped_column(String(20), default=TicketScope.ADMIN, server_default="admin")
    kind: Mapped[str] = mapped_column(String(20), default=TicketKind.GENERAL, server_default="general")
    # Il torneo di cui si parla: decide anche quale organizzatore la legge.
    tournament_id: Mapped[int | None] = mapped_column(
        ForeignKey("tournaments.id", ondelete="SET NULL"), nullable=True, index=True
    )
    subject: Mapped[str] = mapped_column(String(180))
    status: Mapped[str] = mapped_column(String(20), default=TicketStatus.OPEN, server_default="open")
    # Messa da parte da chi la riceve (una contestazione, un rimborso): non si cancella da sola.
    keep: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)

    opened_by: Mapped[User] = relationship()
    tournament: Mapped["Tournament | None"] = relationship()
    messages: Mapped[list["TicketMessage"]] = relationship(
        back_populates="ticket", cascade="all, delete-orphan", order_by="TicketMessage.created_at"
    )


class TicketMessage(Base):
    """Un intervento nella conversazione: la segnalazione e le risposte."""

    __tablename__ = "ticket_messages"
    __table_args__ = (Index("idx_ticket_messages_ticket", "ticket_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(timezone=True), default=now_utc)

    ticket: Mapped[Ticket] = relationship(back_populates="messages")
    author: Mapped[User] = relationship()
