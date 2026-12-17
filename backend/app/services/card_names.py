"""
I nomi delle carte riportati a quello inglese, quando si carica una lista.

Chi gioca con carte italiane incolla "4 Fulmine", e chi scrive a mano sbaglia una
lettera: il sito non trovava la carta, e restavano vuoti l'immagine, il tipo, la
legalità e il metagame. `english_deck` lavora sul testo prima che si salvi, per il
sito e per l'app insieme. I passi, dal più sicuro:

1. il nome inglese, anche senza maiuscole, accenti e punteggiatura;
2. il nome stampato in un'altra lingua, uguale;
3. un nome inglese con un errore di battitura, cercato fra tutti i nomi di Magic;
4. un nome italiano con un errore di battitura.

L'ordine conta: "Isola" è Island, ma assomiglia anche a "Isolate". Se le carte
possibili sono due la riga resta com'è scritta: una carta sbagliata in una lista
è peggio di un nome da correggere a mano. E se Scryfall non risponde la lista si
salva lo stesso, con i nomi trovati fin lì.

Chi salva una lista passa da services/deck_check.py, che chiama `english_deck`
senza tenere occupato il database e finisce dopo i nomi per cui non c'è stato tempo.
"""
import logging
import re
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from typing import NamedTuple

import httpx

from backend.app.core.ttl_cache import TtlCache
from backend.app.services.decklists import (
    SCRYFALL,
    SCRYFALL_HEADERS,
    card_key,
    names_of,
    parse_decklist,
    plain_letters,
    rename_cards,
    scryfall_cards,
)

logger = logging.getLogger(__name__)

MAX_NAMES = 250             # oltre non è una lista: non si chiede niente a nessuno
MAX_NAME_LENGTH = 150
MAX_MISSPELLED = 8          # nomi italiani sbagliati da cercare in una lista
TIME_LIMIT = 5.0            # secondi per cominciare le ricerche: chi carica la lista sta aspettando
SEARCH_PAUSE = 0.5          # /cards/search accetta due richieste al secondo
# Scryfall tronca le ricerche oltre i mille caratteri, e risponde con un errore.
MAX_QUERY = 900

# Le terre base si scrivono al plurale ("2 foreste"), e al plurale non sono il nome
# di nessuna carta.
LAND_PLURALS = {
    "pianure": "Plains", "isole": "Island", "paludi": "Swamp", "montagne": "Mountain", "foreste": "Forest",
}
# "Sylex di filigrana" è "Il Sylex di Filigrana": l'articolo iniziale non conta.
ARTICLES = frozenset({
    "the", "a", "an", "il", "lo", "la", "l", "i", "gli", "le", "un", "uno", "una",
    "el", "los", "las", "les", "der", "die", "das",
})

# Solo i nomi trovati, card_key(scritto) → nome inglese: uno non trovato si richiede,
# perché la volta dopo la risposta può essere un'altra.
_names_cache = TtlCache(ttl=12 * 3600, size=20_000)
_catalog_cache = TtlCache(ttl=24 * 3600, size=1)
_turn = threading.Lock()
_next_search = 0.0
# Quante volte Scryfall non ha risposto: deck_check.py lo guarda prima e dopo una
# lista, e se è cresciuto la segna da riprovare più tardi.
outages = 0


class RenamedCard(NamedTuple):
    typed: str
    name: str


class EnglishDeck(NamedTuple):
    text: str
    renamed: list[RenamedCard]
    finished: bool    # falso: il tempo è finito con dei nomi ancora da cercare


class OutOfTime(httpx.TimeoutException):
    """Non è Scryfall che non risponde: ci sono troppe ricerche in fila prima di questa."""


class Spelling(NamedTuple):
    key: str          # solo lettere e cifre, senza l'articolo iniziale
    spelled: str      # il nome da confrontare con quello scritto
    name: str         # il nome inglese da mettere nella lista


def english_deck(raw_text: str, game: str = "mtg", seconds: float | None = None) -> EnglishDeck:
    """Il testo della lista con i nomi inglesi, e le carte che hanno cambiato nome.
    Maiuscole e punteggiatura si sistemano senza dirlo: la carta scritta era quella.
    `seconds`: quanto si può aspettare il proprio turno, TIME_LIMIT se non lo si dice."""
    to_english = TRANSLATORS.get(game)
    typed = list({entry.name.lower(): entry.name for entry in parse_decklist(raw_text)}.values())
    if not to_english or not typed or len(typed) > MAX_NAMES:
        return EnglishDeck(raw_text, [], True)
    english, finished = to_english([name for name in typed if len(name) <= MAX_NAME_LENGTH],
                                   TIME_LIMIT if seconds is None else seconds)
    changed = {typed_name.lower(): name for typed_name, name in english.items() if name != typed_name}
    if not changed:
        return EnglishDeck(raw_text, [], finished)
    renamed = [RenamedCard(typed_name, name) for typed_name, name in english.items()
               if card_key(typed_name) != card_key(name)]
    return EnglishDeck(rename_cards(raw_text, changed), renamed, finished)


# ── Magic: The Gathering ─────────────────────────────────────────────────


def _mtg_english(typed: list[str], seconds: float) -> tuple[dict[str, str], bool]:
    found: dict[str, str] = {}
    finished = True
    stop_at = time.monotonic() + seconds
    try:
        for lowered, card in scryfall_cards(typed).items():
            if card:
                found[lowered] = next(alias for alias in names_of(card) if card_key(alias) == card_key(lowered))
        left = []
        for name in (name for name in typed if name.lower() not in found):
            hit, english = _names_cache.get(card_key(name))
            if hit:
                found[name.lower()] = english
            else:
                left.append(name)
        for step in (_land_plurals, _printed_names, _misspelled_english, _misspelled_italian):
            if not left:
                break
            for name, english in step(left, stop_at):
                found[name.lower()] = english
                _names_cache.set(card_key(name), english)
            left = [name for name in left if name.lower() not in found]
    except OutOfTime:
        finished = False
    except (httpx.HTTPError, ValueError) as exc:     # ValueError: una risposta che non è JSON
        global outages
        outages += 1
        logger.warning("Nomi delle carte non controllati fino in fondo: %s", type(exc).__name__)
    return {name: found[name.lower()] for name in typed if name.lower() in found}, finished


# Ogni passo dà le coppie (nome scritto, nome inglese) man mano che le trova: se a
# metà Scryfall smette di rispondere, quelle già date restano.
Found = Iterator[tuple[str, str]]


def _land_plurals(typed: list[str], stop_at: float) -> Found:
    yield from ((name, LAND_PLURALS[name.lower()]) for name in typed if name.lower() in LAND_PLURALS)


def _printed_names(typed: list[str], stop_at: float) -> Found:
    """I nomi stampati in un'altra lingua, uguali a quelli scritti. Scryfall da sé
    ignora maiuscole, accenti e punteggiatura."""
    languages: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for exact_names in _batches([f'!"{_searchable(name.split(" // ")[0])}"' for name in typed]):
        for card in _search(f"lang:any ({' or '.join(exact_names)})", stop_at)[0]:
            for printed in _printed_of(card):
                languages[card_key(printed)][_deck_name(card)].add(card.get("lang", ""))
    for name in typed:
        cards = languages.get(card_key(name), {})
        # Lo stesso nome su carte diverse in lingue diverse: qui si legge in italiano.
        sure = list(cards) if len(cards) == 1 else [card for card, langs in cards.items() if "it" in langs]
        if len(sure) == 1:
            yield name, sure[0]


def _misspelled_english(typed: list[str], stop_at: float) -> Found:
    yield from _closest_of(typed, _catalog())


def _misspelled_italian(typed: list[str], stop_at: float) -> Found:
    """Si cercano le parole del nome togliendone una alla volta: in "sovrani delle
    sette morti" l'errore sta in una parola sola, e le altre trovano la carta."""
    terms = {}
    for name in typed:
        words = [word for word in _words(name) if len(word) > 2]
        if len(words) > 1 and len(terms) < MAX_MISSPELLED:
            terms[name] = " or ".join(f"({' '.join(words[:i] + words[i + 1:])})" for i in range(len(words)))
    # Tutti con una richiesta sola; se le carte sono troppe per una risposta, uno per uno.
    together = list(terms)
    for names in [together, *([name] for name in together if len(together) > 1)]:
        query = f"lang:it ({' or '.join(terms[name] for name in names)})"
        if not names or len(query) > MAX_QUERY:
            continue
        cards, complete = _search(query, stop_at)
        if not complete:     # nelle pagine dopo potrebbe esserci una carta più vicina
            continue
        yield from _closest_of(names, [
            _spelling(printed, _deck_name(card)) for card in cards for printed in _printed_of(card)])
        if names is together:
            return


def _deck_name(card: dict) -> str:
    """Il nome che si scrive in una lista: intero per le split ("Fire // Ice"), la
    faccia davanti per tutte le altre a due facce."""
    name = card.get("name", "")
    return name if card.get("layout") == "split" else name.split(" // ")[0]


def _printed_of(card: dict) -> list[str]:
    faces = [face.get("printed_name") for face in card.get("card_faces") or []]
    names = [card.get("printed_name"), *faces]
    if len(faces) == 2 and all(faces):
        names.append(" // ".join(faces))
    return [name for name in names if name]


# ── Errori di battitura ──────────────────────────────────────────────────


def _words(name: str) -> list[str]:
    words = re.findall(r"[^\W_]+", plain_letters(name))
    return words[1:] if len(words) > 1 and words[0] in ARTICLES else words


def _spelling(spelled: str, name: str) -> Spelling:
    return Spelling("".join(_words(spelled)), spelled, name)


def _allowed_typos(key: str) -> int:
    """Quante lettere possono essere sbagliate. Di più no: con due su quattordici
    "Carta Inventata" diventava "Carta Incantata", che esiste."""
    if len(key) <= 4:
        return 0
    return 1 if len(key) <= 14 else 2


def _closest_of(typed: list[str], spellings: list[Spelling]) -> Found:
    for name in typed:
        closest = _closest(name, spellings)
        if closest:
            yield name, closest


def _closest(typed: str, spellings: Iterable[Spelling]) -> str | None:
    """La carta il cui nome è più vicino a quello scritto, o None se sono più d'una.
    Le stesse parole in un altro ordine ("Sylex Filigree") sono lo stesso nome."""
    words = _words(typed)
    key = "".join(words)
    if not key:
        return None
    best = _allowed_typos(key)
    # Confrontare 37.000 nomi lettera per lettera è lento. Con pochi errori qualche
    # pezzo del nome scritto è giusto: si guardano solo i nomi che ne hanno uno.
    pieces = _split(key, best + 2)
    names: set[str] = set()
    for spelling in spellings:
        if all(word in spelling.key for word in words) and sorted(words) == sorted(_words(spelling.spelled)):
            distance = 0
        elif abs(len(spelling.key) - len(key)) <= best and any(piece in spelling.key for piece in pieces):
            distance = _typos(key, spelling.key)
        else:
            continue
        if distance < best:
            best, names = distance, {spelling.name}
        elif distance == best:
            names.add(spelling.name)
    return names.pop() if len(names) == 1 else None


def _split(key: str, parts: int) -> list[str]:
    cuts = [len(key) * i // parts for i in range(parts + 1)]
    return [key[start:end] for start, end in zip(cuts, cuts[1:], strict=False) if start < end]


def _typos(one: str, other: str) -> int:
    """Lettere in più, in meno, sbagliate o scambiate con la vicina."""
    before: list[int] = []
    row = list(range(len(other) + 1))
    for i, letter in enumerate(one, 1):
        two_before, before, row = before, row, [i]
        for j, wanted in enumerate(other, 1):
            cost = min(before[j] + 1, row[j - 1] + 1, before[j - 1] + (letter != wanted))
            if i > 1 and j > 1 and letter == other[j - 2] and one[i - 2] == wanted:
                cost = min(cost, two_before[j - 2] + 1)
            row.append(cost)
    return row[-1]


# ── Le richieste a Scryfall ──────────────────────────────────────────────


def _catalog() -> list[Spelling]:
    """Tutti i nomi inglesi di Magic, interi e a metà: una richiesta al giorno."""
    hit, spellings = _catalog_cache.get("mtg")
    if hit:
        return spellings
    response = httpx.get(f"{SCRYFALL}/catalog/card-names", params={}, headers=SCRYFALL_HEADERS, timeout=8)
    response.raise_for_status()
    names = dict.fromkeys(
        part for name in response.json().get("data", []) for part in (name, *name.split(" // ")))
    spellings = [_spelling(name, name) for name in names]
    _catalog_cache.set("mtg", spellings)
    return spellings


def _searchable(name: str) -> str:
    return re.sub(r'["\\]', " ", name)


def _batches(terms: list[str]) -> Iterable[list[str]]:
    batch: list[str] = []
    for term in terms:
        if batch and sum(len(other) + len(" or ") for other in [*batch, term]) > MAX_QUERY:
            yield batch
            batch = []
        batch.append(term)
    if batch:
        yield batch


def _search(query: str, stop_at: float) -> tuple[list[dict], bool]:
    """Le carte trovate, e se sono tutte (Scryfall ne dà 175 per pagina).
    Solleva httpx.HTTPError se Scryfall non risponde, OutOfTime se il tempo è finito."""
    global _next_search
    with _turn:
        start = max(time.monotonic(), _next_search)
        if start > stop_at:
            raise OutOfTime("Il tempo per controllare i nomi è finito")
        _next_search = start + SEARCH_PAUSE
    time.sleep(max(0.0, start - time.monotonic()))
    response = httpx.get(f"{SCRYFALL}/cards/search", params={"q": query, "unique": "cards"},
                         headers=SCRYFALL_HEADERS, timeout=5)
    if response.status_code == 404:          # nessuna carta: per Scryfall è un 404
        return [], True
    response.raise_for_status()
    found = response.json()
    return found.get("data", []), not found.get("has_more")


TRANSLATORS: dict[str, Callable[[list[str], float], tuple[dict[str, str], bool]]] = {"mtg": _mtg_english}
