"""
deck_check.py — Controllare una lista quando si salva: i nomi delle carte in
inglese (card_names.py), le regole del formato, le carte che non si possono giocare.

Nomi e legalità li dice Scryfall, e le sue ricerche vanno in fila, due al secondo.
Prima della chiusura delle liste arrivano tutte insieme: ognuna aspettava il suo
turno tenendo occupata una connessione al database, e con sedici liste il sito si
fermava per tutti (17/12/2026). Da qui le tre regole:

1. chi chiama `read_deck` fa prima `db.commit()`, che restituisce la connessione;
2. a Scryfall chiedono al massimo AT_ONCE liste insieme, così restano sempre dei
   thread per le altre pagine; le altre si salvano subito, com'erano scritte;
3. quello che non si è fatto in tempo a cercare lo finisce `finish_decklist` (o
   `finish_saved_deck`) dopo la risposta, una lista alla volta.

Una lista da finire ha `names_pending` nel database. Il thread che la finisce muore
con un riavvio, e ogni deploy è un riavvio: allora la riprende `finish_pending`, dal
giro di main.py, un minuto dopo l'avvio e poi ogni dieci. Lo stesso per una lista
salvata mentre Scryfall non rispondeva: prima restava com'era scritta per sempre.
"""
import logging
import threading
from collections.abc import Callable
from datetime import timedelta
from typing import NamedTuple

from sqlalchemy import select

from backend.app.core.cache import cache_invalidate
from backend.app.core.clock import local_today
from backend.app.db import SessionLocal
from backend.app.models import (
    Decklist,
    DecklistStatus,
    Registration,
    SavedDeck,
    Tournament,
    now_utc,
)
from backend.app.services import card_names
from backend.app.services.card_names import RenamedCard, english_deck
from backend.app.services.decklists import validate_card_legality, validate_decklist

logger = logging.getLogger(__name__)

AT_ONCE = 10            # i thread del server sono 40: gli altri servono le pagine
LATER_SECONDS = 60.0    # dopo la risposta non aspetta più nessuno
RETRY_DAYS = 7          # una lista più vecchia (o di un torneo di più di 7 giorni fa) non si riprova
PER_ROUND = 30          # quante liste riprende un giro al massimo

_asking = threading.BoundedSemaphore(AT_ONCE)
_one_at_a_time = threading.Lock()


class DeckCheck(NamedTuple):
    raw_text: str
    renamed: list[RenamedCard]
    main_count: int
    side_count: int
    errors: list[str]
    finished: bool      # falso: il tempo è finito, e nomi e legalità sono ancora da controllare
    pending: bool       # da finire più tardi: il tempo è finito, o Scryfall non ha risposto

    @property
    def status(self) -> str:
        return DecklistStatus.INVALID if self.errors else DecklistStatus.VALID


def read_deck(raw_text: str, deck_format: str, game: str, legality: bool = False, *, later: bool = False) -> DeckCheck:
    """La lista come si salva, e cosa non va. `later`: la si sta finendo dopo la
    risposta, quindi si aspetta il proprio turno invece di lasciar perdere."""
    renamed: list[RenamedCard] = []
    finished, illegal = False, []
    outages = card_names.outages
    if _asking.acquire(blocking=later):
        try:
            raw_text, renamed, finished = english_deck(raw_text, game, LATER_SECONDS if later else None)
            # Con dei nomi ancora da tradurre direbbe "Carta non trovata: Fulmine".
            if legality and (finished or later):
                illegal = validate_card_legality(raw_text, deck_format, game)
        finally:
            _asking.release()
    rules = validate_decklist(raw_text, deck_format, game, names_known=finished or later)
    # Un guasto di un'altra lista intanto fa solo riprovare anche questa: niente di male.
    pending = not finished or card_names.outages != outages
    return DeckCheck(raw_text, renamed, rules.main_count, rules.side_count, rules.errors + illegal, finished,
                     pending)


def finish_later(finish: Callable[[int, str], None], row_id: int, raw_text: str) -> None:
    """Finisce una lista dopo la risposta. Il thread è `daemon`: un riavvio non lo
    aspetta, e la lista la riprende `finish_pending`."""
    def run() -> None:
        try:
            with _one_at_a_time:
                finish(row_id, raw_text)
        except Exception:  # noqa: BLE001 — la lista è già salvata
            logger.exception("Nomi delle carte non finiti per la lista %d", row_id)

    threading.Thread(target=run, daemon=True, name="liste").start()


def finish_decklist(decklist_id: int, raw_text: str) -> None:
    """Nomi e legalità di una lista già mandata. Se intanto è cambiata non si tocca."""
    with SessionLocal() as db:
        decklist = db.get(Decklist, decklist_id)
        if not decklist:
            return
        tournament = db.get(Registration, decklist.registration_id).tournament
        deck_format = decklist.format or tournament.format
        game, legality = tournament.game, tournament.legal_validation_enabled
        db.commit()
        check = read_deck(raw_text, deck_format, game, legality, later=True)
        decklist = db.scalar(select(Decklist).where(Decklist.id == decklist_id).with_for_update())
        if not decklist or decklist.raw_text != raw_text:
            return
        decklist.raw_text = check.raw_text
        decklist.main_count, decklist.side_count = check.main_count, check.side_count
        decklist.status, decklist.validation_errors = check.status, "\n".join(check.errors)
        decklist.names_pending = check.pending
        registration = db.get(Registration, decklist.registration_id)
        tournament_id, player_id = registration.tournament_id, registration.player_id
        db.commit()
    cache_invalidate(f"my-reg:{tournament_id}:{player_id}")
    cache_invalidate(f"registrations:{tournament_id}")


def finish_saved_deck(deck_id: int, raw_text: str) -> None:
    """Come `finish_decklist`, per una lista salvata dal giocatore."""
    with SessionLocal() as db:
        deck = db.get(SavedDeck, deck_id)
        if not deck:
            return
        deck_format, game = deck.format, deck.game
        db.commit()
        check = read_deck(raw_text, deck_format, game, later=True)
        deck = db.scalar(select(SavedDeck).where(SavedDeck.id == deck_id).with_for_update())
        if deck and deck.raw_text == raw_text:
            deck.raw_text = check.raw_text
            deck.names_pending = check.pending
            db.commit()


def pending_decks() -> list[tuple[Callable[[int, str], None], int, str]]:
    """Le liste coi nomi da finire, le più vecchie prima. Quelle di un torneo
    passato da più di RETRY_DAYS, e quelle salvate più di RETRY_DAYS fa, no: un
    nome che Scryfall non trova mai non deve occupare il giro per sempre."""
    with SessionLocal() as db:
        decklists = db.execute(
            select(Decklist.id, Decklist.raw_text)
            .join(Registration, Registration.id == Decklist.registration_id)
            .join(Tournament, Tournament.id == Registration.tournament_id)
            .where(Decklist.names_pending.is_(True),
                   Tournament.starts_on >= local_today() - timedelta(days=RETRY_DAYS))
            .order_by(Decklist.id)
            .limit(PER_ROUND)
        ).all()
        saved = db.execute(
            select(SavedDeck.id, SavedDeck.raw_text)
            .where(SavedDeck.names_pending.is_(True), SavedDeck.updated_at >= now_utc() - timedelta(days=RETRY_DAYS))
            .order_by(SavedDeck.id)
            .limit(PER_ROUND)
        ).all()
    return ([(finish_decklist, row_id, text) for row_id, text in decklists]
            + [(finish_saved_deck, row_id, text) for row_id, text in saved])


def finish_pending() -> int:
    """Riprende le liste rimaste a metà: dal giro di main.py, su un thread suo.
    Ritorna quante ne ha provate."""
    jobs = pending_decks()
    for finish, row_id, raw_text in jobs:
        try:
            with _one_at_a_time:
                finish(row_id, raw_text)
        except Exception:  # noqa: BLE001 — una lista non ferma le altre
            logger.exception("Nomi delle carte non finiti per la lista %d", row_id)
    return len(jobs)
