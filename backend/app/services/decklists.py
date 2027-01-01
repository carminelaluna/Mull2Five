"""
Liste dei giocatori: lettura del testo, regole di mazzo e carte da Scryfall.

Le regole sono per gioco. Per ora c'è solo Magic (ENABLED_GAMES): per gli altri
giochi la lista si legge e si conta, ma non si controlla. Le loro regole e la loro
ricerca carte vanno in RULES, LEGALITY e CARD_SOURCES in fondo al file.

I nomi scritti in un'altra lingua o con un errore li sistema services/card_names.py.
"""
import re
import unicodedata
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from backend.app.core.ttl_cache import TtlCache
from backend.app.models import DecklistStatus

SCRYFALL = "https://api.scryfall.com"
SCRYFALL_BATCH = 75                      # limite di /cards/collection
# Scryfall chiede di presentarsi: senza User-Agent e Accept risponde 400.
SCRYFALL_HEADERS = {"User-Agent": "Mull2Five/1.0", "Accept": "application/json"}


@dataclass(frozen=True)
class DeckEntry:
    section: str          # "main" o "side"
    quantity: int
    name: str


@dataclass(frozen=True)
class DeckValidation:
    main_count: int
    side_count: int
    status: str
    errors: list[str]


LEGALITY_UNKNOWN = "Validazione Scryfall non disponibile: riprova più tardi."

# "4 Lightning Bolt", "4x Lightning Bolt", "SB: 2 Pyroblast" (MTGO).
_CARD_LINE = re.compile(r"^(?:(sb)\s*:\s*)?(\d+)\s*x?\s+(.+)$", re.IGNORECASE)
# "(2XM) 141" dell'export di Arena e "*F*" delle foil di MTGO: Scryfall cerca per nome.
_SET_SUFFIX = re.compile(r"\s+\([A-Za-z0-9]{2,6}\)(?:\s+\S+)?$")
_FOIL = re.compile(r"\s*\*[A-Za-z]+\*$")
# "#Ramp #!Card Draw": le etichette di Moxfield, in fondo alla riga. Nessuna carta ha " #" nel nome.
_TAGS = re.compile(r"\s#.*$")
_SIDE_HEADER = re.compile(r"^(?://\s*)?(sideboard|side|sb|companion|compagno)\b", re.IGNORECASE)
# Le intestazioni che riportano al main, anche dopo la riga vuota: "Deck" di Arena,
# "Commander", e i gruppi per tipo delle esportazioni testuali ("Creatures (12)").
_MAIN_HEADER = re.compile(
    r"^(?://\s*)?(deck|main|maindeck|mazzo|commander|comandante|creatures?|creature|lands?|terre|"
    r"instants?|istantanei|sorcery|sorceries|stregonerie|artifacts?|artefatti|enchantments?|incantesimi|"
    r"planeswalkers?|battles?|battaglie|other|altro)\b",
    re.IGNORECASE,
)


def _without_printing(raw: str) -> str:
    return _SET_SUFFIX.sub("", _FOIL.sub("", _TAGS.sub("", raw).strip()))


def clean_card_name(raw: str) -> str:
    name = _without_printing(raw)
    if "//" in name:
        name = " // ".join(part.strip() for part in name.split("//"))
    return re.sub(r"\s+", " ", name).strip()


_LIGATURES = str.maketrans({"æ": "ae", "œ": "oe"})


def plain_letters(text: str) -> str:
    """Minuscolo e senza accenti: "Nazgûl" e "nazgul" diventano lo stesso testo."""
    decomposed = unicodedata.normalize("NFKD", text.casefold().translate(_LIGATURES))
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def card_key(name: str) -> str:
    """Il nome ridotto a lettere e cifre: "thought knot seer" e "Thought-Knot Seer"
    sono la stessa carta."""
    return "".join(char for char in plain_letters(name) if char.isalnum())


def parse_decklist(raw_text: str) -> list[DeckEntry]:
    entries: list[DeckEntry] = []
    section = "main"
    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            # Una riga vuota dopo il main: il resto è sideboard (formato MTGO/Arena).
            if section == "main" and any(entry.section == "main" for entry in entries):
                section = "side"
            continue
        card = _CARD_LINE.match(line)
        if card:
            sideboard_prefix, quantity, name = card.groups()
            name = clean_card_name(name)
            if name and int(quantity) > 0:
                entries.append(DeckEntry("side" if sideboard_prefix else section, int(quantity), name))
            continue
        if _SIDE_HEADER.match(line):
            section = "side"
        elif _MAIN_HEADER.match(line):
            section = "main"
    return entries


def rename_cards(raw_text: str, names: dict[str, str]) -> str:
    """La lista con i nomi cambiati, e nient'altro: quantità, ordine, intestazioni,
    righe vuote, set e foil restano come sono scritti. Le chiavi di `names` sono i
    nomi di parse_decklist in minuscolo."""
    lines = []
    for raw_line in raw_text.splitlines(keepends=True):
        line = raw_line.strip()
        card = _CARD_LINE.match(line)
        new_name = names.get(clean_card_name(card.group(3)).lower()) if card else None
        if card and new_name:
            written = card.group(3)
            printing = written[len(_without_printing(written)):]
            raw_line = raw_line.replace(line, line[:card.start(3)] + new_name + printing, 1)
        lines.append(raw_line)
    return "".join(lines)


def validate_decklist(
    raw_text: str, tournament_format: str, game: str = "mtg", names_known: bool = True,
) -> DeckValidation:
    """Le regole del formato. Con i nomi ancora da tradurre si contano solo le carte:
    56 "Montagna" sembrerebbero troppe copie della stessa."""
    entries = parse_decklist(raw_text)
    main_count = sum(entry.quantity for entry in entries if entry.section == "main")
    side_count = sum(entry.quantity for entry in entries if entry.section == "side")
    if not entries:
        errors = ["Nessuna carta riconosciuta. Usa righe come '4 Lightning Bolt'."]
    else:
        rules = RULES.get(game)
        errors = rules(entries if names_known else [], main_count, side_count, tournament_format) if rules else []
    return DeckValidation(
        main_count=main_count,
        side_count=side_count,
        status=DecklistStatus.INVALID if errors else DecklistStatus.VALID,
        errors=errors,
    )


def validate_card_legality(raw_text: str, tournament_format: str, game: str = "mtg") -> list[str]:
    """Le carte che non si possono giocare nel formato, secondo l'editore.
    Serve la rete: si chiama solo se il torneo ha il controllo attivo."""
    check = LEGALITY.get(game)
    return check(parse_decklist(raw_text), tournament_format) if check else []


# ── Magic: The Gathering ─────────────────────────────────────────────────

MTG_BASIC_LANDS = frozenset(
    name.lower()
    for base in ("Plains", "Island", "Swamp", "Mountain", "Forest", "Wastes")
    for name in (base, f"Snow-Covered {base}")
)
# "Un mazzo può contenere un numero qualsiasi di carte chiamate…"
MTG_ANY_NUMBER = frozenset(name.lower() for name in (
    "Relentless Rats", "Shadowborn Apostle", "Rat Colony", "Persistent Petitioners",
    "Dragon's Approach", "Slime Against Humanity", "Hare Apparent", "Templar Knight",
    "Cid, Timeless Artificer", "Tempest Hawk",
))
# "…fino a sette/nove carte chiamate…"
MTG_MAX_COPIES = {"seven dwarves": 7, "nazgûl": 9, "nazgul": 9}

# Le chiavi delle legalità di Scryfall.
MTG_LEGALITY_KEYS = frozenset({
    "standard", "future", "historic", "timeless", "gladiator", "pioneer", "explorer", "modern",
    "legacy", "pauper", "vintage", "penny", "commander", "oathbreaker", "standardbrawl", "brawl",
    "alchemy", "paupercommander", "duel", "oldschool", "premodern", "predh",
})
_MTG_FORMAT_ALIASES = {
    "edh": "commander", "duelcommander": "duel", "pennydreadful": "penny", "historicbrawl": "brawl",
}


def mtg_format_kind(tournament_format: str) -> str:
    """"limited", "commander" o "constructed": decide quante carte e quante copie."""
    normalized = tournament_format.lower().strip()
    if "commander" in normalized or normalized in {"edh", "cedh"}:
        return "commander"
    if any(word in normalized for word in ("draft", "sealed", "prerelease", "pre-release", "cube", "limited")):
        return "limited"
    return "constructed"


def mtg_legality_key(tournament_format: str) -> str | None:
    key = re.sub(r"[^a-z]", "", tournament_format.lower())
    key = _MTG_FORMAT_ALIASES.get(key, key)
    return key if key in MTG_LEGALITY_KEYS else None


def _mtg_copy_limit(lowered_name: str, singleton: bool) -> int | None:
    if lowered_name in MTG_BASIC_LANDS or lowered_name in MTG_ANY_NUMBER:
        return None
    return MTG_MAX_COPIES.get(lowered_name, 1 if singleton else 4)


def _totals(entries: list[DeckEntry]) -> tuple[Counter[str], dict[str, str]]:
    """Copie per nome (minuscolo, main e sideboard insieme) e il nome come è scritto."""
    totals: Counter[str] = Counter()
    spelled: dict[str, str] = {}
    for entry in entries:
        totals[entry.name.lower()] += entry.quantity
        spelled.setdefault(entry.name.lower(), entry.name)
    return totals, spelled


def _mtg_rules(entries: list[DeckEntry], main_count: int, side_count: int, tournament_format: str) -> list[str]:
    kind = mtg_format_kind(tournament_format)
    errors: list[str] = []
    if kind == "limited":
        # Il pool è del giocatore: niente limite di copie né di sideboard.
        if main_count < 40:
            errors.append("Nel limited il mazzo deve contenere almeno 40 carte.")
        return errors
    if kind == "commander":
        if main_count + side_count != 100:
            errors.append("Commander richiede esattamente 100 carte totali, comandante compreso.")
    else:
        if main_count < 60:
            errors.append("Il main deck deve contenere almeno 60 carte.")
        if side_count > 15:
            errors.append("Il sideboard non può superare 15 carte.")
    totals, spelled = _totals(entries)
    for lowered, total in totals.items():
        limit = _mtg_copy_limit(lowered, singleton=kind == "commander")
        if limit is not None and total > limit:
            where = "fra main e sideboard" if kind == "constructed" else "nel mazzo"
            errors.append(f"{spelled[lowered]}: {total} copie {where}, al massimo {limit}.")
    return errors


def _mtg_legality(entries: list[DeckEntry], tournament_format: str) -> list[str]:
    key = mtg_legality_key(tournament_format)
    if key is None:            # limited o formato che Scryfall non conosce: niente da controllare
        return []
    totals, spelled = _totals(entries)
    if not totals:
        return []
    try:
        cards = scryfall_cards(list(spelled.values()))
    except httpx.HTTPError:
        return [LEGALITY_UNKNOWN]
    errors: list[str] = []
    for lowered, name in spelled.items():
        card = cards.get(lowered)
        if card is None:
            errors.append(f"Carta non trovata: {name}")
            continue
        status = card.get("legalities", {}).get(key)
        if status == "banned":
            errors.append(f"{name} è bandita in {tournament_format}.")
        elif status == "restricted" and totals[lowered] > 1:
            errors.append(f"{name} è ristretta in {tournament_format}: al massimo 1 copia.")
        elif status == "not_legal":
            errors.append(f"{name} non è legale in {tournament_format}.")
    return errors


# Le carte cambiano di rado (le legalità al massimo una volta al mese) e Scryfall
# chiede di non ripetere le stesse domande.
_cards_cache = TtlCache(ttl=12 * 3600, size=20_000)
_search_cache = TtlCache(ttl=12 * 3600, size=5_000)


def names_of(card: dict) -> list[str]:
    """Tutti i nomi con cui si può scrivere la carta: intero, facce, metà delle split."""
    full = card.get("name", "")
    faces = [face.get("name", "") for face in card.get("card_faces") or []]
    return [name for name in dict.fromkeys([full, *full.split(" // "), *faces]) if name]


def scryfall_cards(names: list[str]) -> dict[str, dict | None]:
    """Le carte per nome (minuscolo): None se Scryfall non la conosce.
    Solleva httpx.HTTPError se Scryfall non risponde."""
    result: dict[str, dict | None] = {}
    missing: list[str] = []
    for name in dict.fromkeys(names):
        hit, card = _cards_cache.get(name.lower())
        if hit:
            result[name.lower()] = card
        else:
            missing.append(name)
    for start in range(0, len(missing), SCRYFALL_BATCH):
        batch = missing[start:start + SCRYFALL_BATCH]
        response = httpx.post(
            f"{SCRYFALL}/cards/collection",
            # Solo la prima metà: "Fire // Ice" intero qui non lo trova, "Fire" sì.
            json={"identifiers": [{"name": name.split(" // ")[0]} for name in batch]},
            headers=SCRYFALL_HEADERS, timeout=8,
        )
        response.raise_for_status()
        index: dict[str, dict] = {}
        for card in response.json().get("data", []):
            for alias in names_of(card):
                index.setdefault(card_key(alias), card)
        for name in batch:
            card = index.get(card_key(name))
            _cards_cache.set(name.lower(), card)
            result[name.lower()] = card
    return result


def _mtg_search(query: str) -> list[str]:
    hit, names = _search_cache.get(query.lower())
    if hit:
        return names
    response = httpx.get(f"{SCRYFALL}/cards/autocomplete", params={"q": query},
                         headers=SCRYFALL_HEADERS, timeout=6)
    response.raise_for_status()
    names = response.json().get("data", [])[:20]
    _search_cache.set(query.lower(), names)
    return names


# In che ordine si raggruppano le carte, come nelle liste stampate.
MTG_CATEGORIES = ("creature", "planeswalker", "battle", "instant", "sorcery", "artifact", "enchantment", "land")


def _mtg_card_info(name: str, card: dict | None) -> dict:
    if card is None:
        return {"query": name, "found": False, "name": name, "mana_cost": "", "type_line": "",
                "category": "other", "image": "", "cmc": 0}
    faces = card.get("card_faces") or []
    front = faces[0] if faces else card
    type_line = card.get("type_line") or front.get("type_line", "")
    front_type = type_line.split(" // ")[0].lower()
    category = next((word for word in MTG_CATEGORIES if word in front_type), "other")
    images = card.get("image_uris") or front.get("image_uris") or {}
    return {
        "query": name, "found": True, "name": card.get("name", name),
        "mana_cost": card.get("mana_cost") or front.get("mana_cost", ""),
        "type_line": type_line, "category": category,
        "image": images.get("normal") or images.get("small") or "",
        # 146 px invece di 488, un sesto del peso: basta per le caselle della
        # griglia (deck-view.js le sceglie con srcset) e per l'anteprima piccola.
        "image_small": images.get("small") or "",
        "url": card.get("scryfall_uri") or "",
        # Il costo totale ordina le carte dentro un gruppo, come nelle liste stampate.
        "cmc": card.get("cmc") or 0,
    }


def _mtg_lookup(names: list[str]) -> list[dict]:
    cards = scryfall_cards(names)
    return [_mtg_card_info(name, cards.get(name.lower())) for name in names]


@dataclass(frozen=True)
class CardSource:
    search: Callable[[str], list[str]]
    lookup: Callable[[list[str]], list[dict]]


RULES: dict[str, Callable[[list[DeckEntry], int, int, str], list[str]]] = {"mtg": _mtg_rules}
LEGALITY: dict[str, Callable[[list[DeckEntry], str], list[str]]] = {"mtg": _mtg_legality}
CARD_SOURCES: dict[str, CardSource] = {"mtg": CardSource(search=_mtg_search, lookup=_mtg_lookup)}
