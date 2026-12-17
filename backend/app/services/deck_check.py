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
"""
import logging
import threading
from collections.abc import Callable
from typing import NamedTuple

from sqlalchemy import select

from backend.app.core.cache import cache_invalidate
from backend.app.db import SessionLocal
from backend.app.models import Decklist, DecklistStatus, Registration, SavedDeck
from backend.app.services.card_names import RenamedCard, english_deck
from backend.app.services.decklists import validate_card_legality, validate_decklist

logger = logging.getLogger(__name__)

AT_ONCE = 10            # i thread del server sono 40: gli altri servono le pagine
LATER_SECONDS = 60.0    # dopo la risposta non aspetta più nessuno

_asking = threading.BoundedSemaphore(AT_ONCE)
_one_at_a_time = threading.Lock()


class DeckCheck(NamedTuple):
    raw_text: str
    renamed: list[RenamedCard]
    main_count: int
    side_count: int
    errors: list[str]
    finished: bool      # falso: nomi e legalità sono ancora da controllare

    @property
    def status(self) -> str:
        return DecklistStatus.INVALID if self.errors else DecklistStatus.VALID


def read_deck(raw_text: str, deck_format: str, game: str, legality: bool = False, *, later: bool = False) -> DeckCheck:
    """La lista come si salva, e cosa non va. `later`: la si sta finendo dopo la
    risposta, quindi si aspetta il proprio turno invece di lasciar perdere."""
    renamed: list[RenamedCard] = []
    finished, illegal = False, []
    if _asking.acquire(blocking=later):
        try:
            raw_text, renamed, finished = english_deck(raw_text, game, LATER_SECONDS if later else None)
            # Con dei nomi ancora da tradurre direbbe "Carta non trovata: Fulmine".
            if legality and (finished or later):
                illegal = validate_card_legality(raw_text, deck_format, game)
        finally:
            _asking.release()
    rules = validate_decklist(raw_text, deck_format, game, names_known=finished or later)
    return DeckCheck(raw_text, renamed, rules.main_count, rules.side_count, rules.errors + illegal, finished)


def finish_later(finish: Callable[[int, str], None], row_id: int, raw_text: str) -> None:
    """Finisce una lista dopo la risposta. Il thread è `daemon`: un riavvio non lo
    aspetta, e la lista resta com'è, come quando Scryfall non risponde."""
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
            db.commit()
