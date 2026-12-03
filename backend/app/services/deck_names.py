"""
I nomi dei mazzi fra cui si sceglie caricando una lista.

Un nome scritto a mano finisce scritto in tre modi ("Burn", "burn", "Mono red
burn"), e il metagame conta tre mazzi diversi. Qui ci sono i nomi di base di ogni
formato, più quelli già usati nell'archivio pubblico. Chi gioca altro lo scrive.

I nomi di base invecchiano, soprattutto in Standard: si aggiornano qui.
"""
from collections import Counter

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from backend.app.games import DEFAULT_GAME
from backend.app.models import Decklist, Registration, Tournament, TournamentStatus

# Un nome scritto una volta sola può essere una svista: si propone dalla seconda.
MIN_USES = 2
MAX_NAMES = 200

_LIMITED = (
    "Azorius", "Boros", "Dimir", "Golgari", "Gruul", "Izzet", "Orzhov", "Rakdos", "Selesnya", "Simic",
    "Mono-White", "Mono-Blue", "Mono-Black", "Mono-Red", "Mono-Green",
    "Abzan", "Bant", "Esper", "Grixis", "Jeskai", "Jund", "Mardu", "Naya", "Sultai", "Temur", "Five-Color",
)

BASE_NAMES: dict[str, tuple[str, ...]] = {
    "standard": (
        "Azorius Control", "Azorius Tempo", "Boros Aggro", "Boros Dragons", "Boros Dwarves", "Dimir Control",
        "Dimir Midrange", "Esper Midrange", "Five-Color Ramp", "Golgari Midrange", "Grixis Midrange", "Gruul Aggro",
        "Izzet Lessons", "Izzet Prowess", "Izzet Spellementals", "Jeskai Control", "Jund Sacrifice", "Lifegain",
        "Mono-Black Midrange", "Mono-Green Landfall", "Mono-Red Aggro", "Mono-White Aggro", "Naya Aggro",
        "Orzhov Midrange", "Rakdos Midrange", "Reanimator", "Selesnya Aggro", "Simic Ramp", "Sultai Midrange",
        "Temur Ramp",
    ),
    "pioneer": (
        "Abzan Greasefang", "Azorius Control", "Azorius Spirits", "Bant Spirits", "Boros Convoke", "Boros Heroic",
        "Dimir Control", "Gruul Aggro", "Izzet Ensoul", "Izzet Phoenix", "Izzet Prowess", "Jund Sacrifice",
        "Lotus Field Combo", "Mono-Black Midrange", "Mono-Green Devotion", "Mono-Red Aggro", "Mono-White Humans",
        "Niv to Light", "Quintorius Combo", "Rakdos Midrange", "Rakdos Sacrifice", "Rakdos Vampires",
        "Selesnya Angels", "Waste Not",
    ),
    "modern": (
        "Affinity", "Amulet Titan", "Azorius Control", "Belcher", "Boros Energy", "Burn", "Death's Shadow",
        "Dimir Frogtide", "Dimir Murktide", "Domain Zoo", "Dredge", "Eldrazi Ramp", "Eldrazi Tron", "Esper Blink",
        "Esper Goryo's", "Golgari Yawgmoth", "Hammer Time", "Hardened Scales", "Hollow One", "Humans",
        "Izzet Murktide", "Izzet Prowess", "Jeskai Blink", "Jeskai Control", "Jund Creativity", "Jund Midrange",
        "Living End", "Merfolk", "Mill", "Mono-Black Necro", "Neobrand", "Rakdos Midrange", "Ruby Storm",
        "Sultai Midrange", "Temur Breach", "Tron",
    ),
    "legacy": (
        "Affinity", "Aluren", "Artifacts Blue", "Beanstalk Control", "Burn", "Cephalid Breakfast", "Cradle Control",
        "Death & Taxes", "Dimir Reanimator", "Dimir Tempo", "Doomsday", "Eldrazi Aggro", "Elves", "Goblins",
        "Grixis Tempo", "Infect", "Izzet Delver", "Jeskai Control", "Lands", "Mono-Black Aggro", "Mono-Red Prison",
        "Mystic Forge Combo", "Nadu", "Oops! All Spells", "Painter", "Sneak and Show", "Storm", "Sultai Midrange",
    ),
    "vintage": (
        "Bazaar Aggro", "Breach", "Dimir Lurrus", "Doomsday", "Dredge", "Eldrazi", "Esper Lurrus", "Initiative",
        "Jewel Shops", "Oath of Druids", "Paradoxical Outcome", "Prison Shops", "Sphere Shops", "Tinker",
    ),
    "pauper": (
        "Affinity", "Altar Tron", "Bogles", "Caw-Gates", "Cycle Storm", "Dimir Faeries", "Dimir Terror", "Elves",
        "Familiars", "Flicker Tron", "Gates", "Goblins Combo", "Golgari Gardens", "Grixis Affinity", "Grixis Terror",
        "Gruul Ramp", "High Tide", "Izzet Faeries", "Jund Broodscale", "Jund Wildfire", "Madness Burn",
        "Mono-Blue Faeries", "Mono-Blue Terror", "Mono-Red Burn", "Mono-Red Rally", "Mono-White Weenie",
        "Poison Storm", "Walls Combo",
    ),
    "premodern": (
        "Aluren", "Burn", "Deadguy Ale", "Devourer Combo", "Dreadnought", "Elves", "Enchantress", "Goblins", "Gro",
        "Landstill", "Madness", "Mono-Black Control", "Oath", "Parallax Replenish", "Psychatog", "Reanimator",
        "Sligh", "Stasis", "Stiflenought", "Survival", "Terrageddon", "The Rock", "Tide Control", "White Weenie",
    ),
    "sealed": _LIMITED,
    "draft": _LIMITED,
}


def deck_names(game: str, fmt: str, db: Session) -> list[str]:
    """I nomi da proporre per quel gioco e formato, in ordine alfabetico. Quelli
    usati arrivano solo dai tornei conclusi con liste pubbliche: un nome non deve
    dire che cosa si gioca in un torneo che non è ancora finito."""
    key = fmt.strip().lower()
    if not key:
        return []
    names = {name.lower(): name for name in (BASE_NAMES.get(key, ()) if game == DEFAULT_GAME else ())}
    rows = db.execute(
        select(Registration.archetype, func.count(Registration.id))
        .join(Decklist, and_(Decklist.registration_id == Registration.id, Decklist.format == ""))
        .join(Tournament, Tournament.id == Registration.tournament_id)
        .where(
            Tournament.status == TournamentStatus.COMPLETED,
            Tournament.standings_public.is_(True),
            Tournament.decklists_public.is_(True),
            Tournament.game == game,
            func.lower(Tournament.format) == key,
            Registration.archetype != "",
        )
        .group_by(Registration.archetype)
    ).all()
    uses: Counter[str] = Counter()
    spellings: dict[str, Counter[str]] = {}
    for raw, count in rows:
        name = raw.strip()
        if name:
            uses[name.lower()] += count
            spellings.setdefault(name.lower(), Counter())[name] += count
    for lowered, count in uses.most_common(MAX_NAMES):
        if count >= MIN_USES and lowered not in names:
            names[lowered] = spellings[lowered].most_common(1)[0][0]
    return sorted(names.values(), key=str.lower)
