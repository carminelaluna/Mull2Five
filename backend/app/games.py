"""
Giochi supportati: formati, formato dei match e sistema di spareggi.

Un solo elenco, servito anche al frontend da GET /api/games: la lista dei
formati o le colonne della classifica non vanno ricopiate in JavaScript, dove
finirebbero per non corrispondere più.

Gli spareggi seguono i regolamenti ufficiali (le fonti in TODO.md, "Parità con
Melee"): Magic, Lorcana e Star Wars Unlimited usano lo schema del Magic Tournament
Rules; One Piece e Pokémon hanno il loro.
"""
from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class OnlinePlatform:
    """Dove si gioca un torneo online, e come si chiama lì il giocatore."""
    code: str
    name: str
    handle_label: str           # "Arena ID": il nome con cui l'avversario ti trova
    handle_hint: str = ""       # un esempio da mostrare a chi lo scrive
    handle_pattern: str = ""    # regex del nome valido; vuota = qualsiasi


OTHER_PLATFORM = OnlinePlatform("other", "Altra piattaforma", "nome utente")


@dataclass(frozen=True)
class Game:
    code: str
    name: str
    formats: tuple[str, ...]
    # Formato dei match in svizzera secondo il regolamento: al meglio di 1, 2 o 3.
    default_best_of: int
    # "mtr" (Magic e affini), "onepiece" o "pokemon": vedi services/standings.py.
    tiebreakers: str
    # Formati limited: la lista si costruisce al tavolo, con regole di mazzo diverse.
    limited_formats: tuple[str, ...] = field(default_factory=tuple)
    # Come si chiama l'identificativo del giocatore presso l'editore.
    publisher_id_label: str = ""
    # Come si chiama l'identificativo del torneo presso l'editore (evento sanzionato).
    sanction_label: str = "ID evento"
    # Ricerca carte, regole di mazzo e costruttore di liste: services/decklists.py.
    deck_tools: bool = False
    # Dove si possono giocare i suoi tornei online.
    online_platforms: tuple[OnlinePlatform, ...] = (OTHER_PLATFORM,)


GAMES: dict[str, Game] = {
    game.code: game
    for game in (
        Game(
            code="mtg",
            name="Magic: The Gathering",
            formats=("Standard", "Pioneer", "Modern", "Legacy", "Vintage", "Pauper",
                     "Premodern", "Commander", "Sealed", "Draft"),
            limited_formats=("Sealed", "Draft"),
            default_best_of=3,
            tiebreakers="mtr",
            publisher_id_label="Wizards Account",
            sanction_label="ID evento EventLink",
            deck_tools=True,
            online_platforms=(
                # L'Arena ID ha sempre il numero a cinque cifre dopo il cancelletto.
                OnlinePlatform("arena", "MTG Arena", "Arena ID", "Nome#12345", r".{1,40}#\d{5}"),
                OnlinePlatform("mtgo", "Magic Online", "nome utente MTGO", "", r"\S.{0,39}"),
                OnlinePlatform("spelltable", "SpellTable", "nome su SpellTable"),
                OTHER_PLATFORM,
            ),
        ),
        Game(
            code="lorcana",
            name="Disney Lorcana",
            formats=("Core Constructed", "Infinity Constructed", "Sealed", "Draft"),
            limited_formats=("Sealed", "Draft"),
            default_best_of=3,
            tiebreakers="mtr",
            publisher_id_label="Ravensburger Play Hub",
            sanction_label="ID evento Play Hub",
        ),
        Game(
            code="swu",
            name="Star Wars: Unlimited",
            formats=("Premier", "Twin Suns", "Sealed", "Draft"),
            limited_formats=("Sealed", "Draft"),
            default_best_of=3,
            tiebreakers="mtr",
            publisher_id_label="SWU ID",
        ),
        Game(
            code="onepiece",
            name="One Piece Card Game",
            formats=("Standard", "Sealed"),
            limited_formats=("Sealed",),
            # Svizzera al meglio di 1, top cut al meglio di 3 (Tournament Rules Manual 3.5).
            default_best_of=1,
            tiebreakers="onepiece",
            publisher_id_label="Bandai Card Games+",
            sanction_label="ID evento Bandai Card Games+",
        ),
        Game(
            code="pokemon",
            name="Pokémon TCG",
            formats=("Standard", "Expanded", "Gym Leader Challenge", "Prerelease"),
            limited_formats=("Prerelease",),
            default_best_of=3,
            tiebreakers="pokemon",
            publisher_id_label="Play! Pokémon ID",
            sanction_label="Sanction ID Play! Pokémon",
        ),
    )
}

DEFAULT_GAME = "mtg"

# I programmi ufficiali dell'editore: chi gioca deve avere l'ID del giocatore, e
# un RCQ dà al vincitore l'invito al Regional Championship.
OFFICIAL_EVENT_TYPES = frozenset({"rcq", "store_championship", "premier"})


def get_game(code: str | None) -> Game:
    """Il gioco del torneo; un codice sconosciuto (dati vecchi) vale come Magic."""
    return GAMES.get(code or DEFAULT_GAME, GAMES[DEFAULT_GAME])


# Punteggi ammessi, come (vittorie di A, vittorie di B). 0-0 è la patta, anche
# intenzionale; 1-1 in un al meglio di 2 o 3 è la patta a tempo scaduto.
ALLOWED_SCORES: dict[int, frozenset[tuple[int, int]]] = {
    1: frozenset({(1, 0), (0, 1), (0, 0)}),
    2: frozenset({(2, 0), (1, 0), (1, 1), (0, 1), (0, 2), (0, 0)}),
    3: frozenset({(2, 0), (2, 1), (1, 0), (1, 1), (0, 1), (1, 2), (0, 2), (0, 0)}),
}


def online_platform(game_code: str | None, code: str) -> OnlinePlatform | None:
    return next((p for p in get_game(game_code).online_platforms if p.code == code), None)


# I punti di vittoria, patta e sconfitta secondo quanti si siedono a un tavolo.
TABLE_POINTS = {2: (3, 1, 0), 4: (5, 1, 0)}
POINT_FIELDS = ("points_win", "points_draw", "points_loss")


def tables_problem(settings) -> str | None:
    """Perché un torneo a tavoli da quattro non si può fare con queste impostazioni."""
    from backend.app.core.config import get_settings

    if not get_settings().commander_tables_enabled:
        return "I tavoli da quattro non sono ancora disponibili"
    if settings.team_size > 1:
        return "A squadre si gioca in due per tavolo"
    if settings.structure in ("single_elimination", "round_robin"):
        return "A tavoli da quattro si gioca in svizzera, con o senza finale"
    if settings.structure == "swiss_topcut" and settings.top_cut_size not in (0, 4, 16):
        return "A tavoli da quattro la finale è per i primi 4 o per i primi 16"
    if not settings.points_win > settings.points_draw >= settings.points_loss:
        return "La vittoria deve valere più della patta, e la patta almeno quanto la sconfitta"
    return None


def enabled_games() -> list[Game]:
    """I giochi che si possono scegliere per un torneo nuovo (ENABLED_GAMES).
    Quelli spenti restano nel codice e nei tornei che li usano già."""
    from backend.app.core.config import get_settings

    wanted = get_settings().enabled_games.strip().lower()
    if wanted == "all":
        return list(GAMES.values())
    codes = {code.strip() for code in wanted.split(",") if code.strip()}
    return [game for game in GAMES.values() if game.code in codes] or [GAMES[DEFAULT_GAME]]


def is_enabled(code: str) -> bool:
    return any(game.code == code for game in enabled_games())


def games_catalog() -> list[dict]:
    """Quello che il frontend deve sapere dei giochi che si possono scegliere."""
    from backend.app.core.config import get_settings

    return [
        {
            "code": game.code,
            "name": game.name,
            "formats": list(game.formats),
            "limited_formats": list(game.limited_formats),
            "default_best_of": game.default_best_of,
            "tiebreakers": game.tiebreakers,
            "publisher_id_label": game.publisher_id_label,
            "sanction_label": game.sanction_label,
            "deck_tools": game.deck_tools,
            "tables_of_four": game.code == "mtg" and get_settings().commander_tables_enabled,
            "online_platforms": [asdict(platform) for platform in game.online_platforms],
        }
        for game in enabled_games()
    ]
