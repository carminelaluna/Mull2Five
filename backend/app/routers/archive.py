"""
Router archivio — le liste dei tornei conclusi, cercabili da tutti.

In archivio entra solo quello che il torneo ha già reso pubblico: a torneo
concluso, con classifica e liste visibili (standings_public e decklists_public).
Si cerca per formato, archetipo, carta, negozio e periodo; /meta riassume il
metagame delle stesse liste: archetipi e carte più giocate; /matchups incrocia
gli archetipi con i match che si sono giocati fra loro.
"""
from collections import Counter
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from backend.app.core.clock import local_today
from backend.app.core.ttl_cache import TtlCache
from backend.app.db import get_db
from backend.app.games import get_game
from backend.app.models import (
    Decklist,
    Organization,
    Pairing,
    Registration,
    Round,
    Tournament,
    TournamentStatus,
    User,
)
from backend.app.schemas import (
    ArchiveDeckDetailOut,
    ArchiveDeckOut,
    ArchiveMatchupsOut,
    ArchiveMetaOut,
    ArchivePageOut,
)
from backend.app.services.decklists import MTG_BASIC_LANDS, parse_decklist
from backend.app.services.pairings import calculate_standings

router = APIRouter(prefix="/decklists", tags=["archive"])

# Le liste più recenti su cui si filtra: un anno abbondante di tornei di negozio.
MAX_CANDIDATES = 2000
# Gli archetipi della matrice dei matchup: oltre, le caselle sono quasi tutte vuote.
MATCHUP_ARCHETYPES = 10
# I tornei delle barre del mosaico: gli ultimi del periodo. Con tutti, in un anno
# di serate le barre diventerebbero righe.
SPARK_STAGES = 8
# Le classifiche dei tornei conclusi cambiano solo se lo staff corregge un risultato.
_standings_cache = TtlCache(ttl=600, size=2000)


def _placements(tournament_id: int, db: Session) -> dict[int, tuple[int, str, int, str]]:
    """registration_id → (posizione, record, punti, nome in classifica)."""
    hit, value = _standings_cache.get(tournament_id)
    if hit:
        return value
    value = {
        row.registration_id: (row.position, row.record, row.points, row.name)
        for row in calculate_standings(tournament_id, db)
    }
    _standings_cache.set(tournament_id, value)
    return value


def _public_lists() -> Select:
    return (
        select(Decklist, Registration, Tournament, Organization, User)
        .join(Registration, Registration.id == Decklist.registration_id)
        .join(User, User.id == Registration.player_id)
        .join(Tournament, Tournament.id == Registration.tournament_id)
        .outerjoin(Organization, Organization.id == Tournament.organization_id)
        .where(
            Tournament.status == TournamentStatus.COMPLETED,
            Tournament.standings_public.is_(True),
            Tournament.decklists_public.is_(True),
            Registration.waitlisted.is_(False),
        )
    )


def _filtered(game: str, fmt: str, archetype: str, card: str, store: str, days: int) -> Select:
    # La lista di un segmento ha il suo formato; quella principale quello del torneo.
    list_format = func.lower(func.coalesce(func.nullif(Decklist.format, ""), Tournament.format, ""))
    stmt = _public_lists().where(Tournament.game == game)
    limited = [name.lower() for name in get_game(game).limited_formats]
    if limited:
        # Sealed e Draft: il mazzo si costruisce al tavolo e la lista quasi mai
        # si carica, quindi nel metagame conterebbero solo archetipi vuoti.
        stmt = stmt.where(list_format.not_in(limited))
    if fmt:
        stmt = stmt.where(list_format == fmt.lower())
    if archetype:
        stmt = stmt.where(func.lower(Registration.archetype).contains(archetype.lower(), autoescape=True))
    if card:
        # Primo taglio in SQL; il nome esatto si controlla dopo, riga per riga.
        stmt = stmt.where(func.lower(Decklist.raw_text).contains(card.lower(), autoescape=True))
    if store:
        stmt = stmt.where(Organization.slug == store)
    if days:
        stmt = stmt.where(Tournament.starts_on >= local_today() - timedelta(days=days))
    return stmt.order_by(Tournament.starts_on.desc(), Tournament.id.desc()).limit(MAX_CANDIDATES)


def _entries(rows, db: Session, card: str = "", top: int = 0, deck: str | None = None) -> list[dict]:
    wanted = card.lower()
    out = []
    for decklist, registration, tournament, store, player in rows:
        if deck is not None and (registration.archetype or "").strip().lower() != deck.strip().lower():
            continue
        if wanted and not any(entry.name.lower() == wanted for entry in parse_decklist(decklist.raw_text)):
            continue
        placements = _placements(tournament.id, db)
        placement = placements.get(registration.id)
        if not placement:            # iscritto ma mai in classifica: la lista non è stata giocata
            continue
        position, record, points, name = placement
        if top and position > top:
            continue
        out.append({
            "decklist_id": decklist.id, "registration_id": registration.id,
            "tournament_id": tournament.id, "tournament_name": tournament.name, "starts_on": tournament.starts_on,
            "store_name": store.name if store else None, "store_slug": store.slug if store else None,
            "format": decklist.format or tournament.format, "position": position, "players": len(placements),
            # Il profilo pubblico (player.html) l'ha chi ha un account: un ospite
            # iscritto al banco esiste solo in quel torneo.
            "player_name": name, "player_public_id": None if player.is_guest else player.public_id,
            "archetype": registration.archetype or "", "record": record, "points": points,
            "main_count": decklist.main_count, "side_count": decklist.side_count, "raw_text": decklist.raw_text,
        })
    out.sort(key=lambda e: (-e["starts_on"].toordinal(), -e["tournament_id"], e["position"]))
    return out


def _label_of(spellings: Counter[str]) -> str:
    """"tron" e "Tron" sono lo stesso archetipo: vince la grafia più usata, a
    parità quella con le maiuscole."""
    return max(spellings.items(), key=lambda item: (item[1], sum(c.isupper() for c in item[0])))[0]


@router.get("", response_model=ArchivePageOut)
def search_archive(
    fmt: str = Query(default="", alias="format", max_length=80),
    archetype: str = Query(default="", max_length=120),
    # Il mazzo del mosaico, per nome intero come lo conta /meta: "Burn" non prende
    # "Rakdos Burn". Vuoto sono le liste senza archetipo.
    deck: str | None = Query(default=None, max_length=120),
    card: str = Query(default="", max_length=150),
    store: str = Query(default="", max_length=120),
    days: int = Query(default=90, ge=0, le=3650),       # 0 = da sempre
    top: int = Query(default=0, ge=0, le=64),           # 0 = tutte le posizioni
    game: str = Query(default="mtg", max_length=20),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
) -> ArchivePageOut:
    rows = db.execute(_filtered(game, fmt.strip(), archetype.strip(), card.strip(), store.strip(), days)).all()
    entries = _entries(rows, db, card.strip(), top, deck)
    start = (page - 1) * per_page
    return ArchivePageOut(
        total=len(entries), page=page, per_page=per_page,
        items=[ArchiveDeckOut(**entry) for entry in entries[start:start + per_page]],
    )


@router.get("/meta", response_model=ArchiveMetaOut)
def archive_meta(
    fmt: str = Query(default="", alias="format", max_length=80),
    store: str = Query(default="", max_length=120),
    days: int = Query(default=90, ge=0, le=3650),
    game: str = Query(default="mtg", max_length=20),
    db: Session = Depends(get_db),
) -> ArchiveMetaOut:
    """Il metagame delle liste in archivio: quanto si gioca ogni archetipo e le
    carte che compaiono in più liste (terre base escluse)."""
    entries = _entries(db.execute(_filtered(game, fmt.strip(), "", "", store.strip(), days)).all(), db)
    total = len(entries)
    groups: dict[str, dict] = {}
    spellings: dict[str, Counter[str]] = {}
    for entry in entries:
        label = entry["archetype"].strip()
        group = groups.setdefault(label.lower(), {"lists": 0, "top8": 0, "wins": 0})
        spellings.setdefault(label.lower(), Counter())[label] += 1
        group["lists"] += 1
        group["top8"] += entry["position"] <= 8
        group["wins"] += entry["position"] == 1
    for key, group in groups.items():
        label = _label_of(spellings[key])
        group["archetype"] = label or "Non indicato"
        group["share"] = round(100 * group["lists"] / total, 1)
    archetypes = sorted(groups.values(), key=lambda g: (-g["lists"], g["archetype"].lower()))

    in_lists: Counter[str] = Counter()
    copies: Counter[str] = Counter()
    spelled: dict[str, str] = {}
    in_main: Counter[str] = Counter()                     # liste che la giocano nel main
    main_by_archetype: dict[str, Counter[str]] = {}
    for entry in entries:
        seen: set[str] = set()
        seen_main: set[str] = set()
        for card in parse_decklist(entry["raw_text"]):
            key = card.name.lower()
            if key in MTG_BASIC_LANDS:
                continue
            copies[key] += card.quantity
            spelled.setdefault(key, card.name)
            if key not in seen:
                seen.add(key)
                in_lists[key] += 1
            if card.section == "main":
                seen_main.add(key)
        in_main.update(seen_main)
        main_by_archetype.setdefault(entry["archetype"].strip().lower(), Counter()).update(seen_main)
    top_cards = [
        {"name": spelled[key], "lists": count, "share": round(100 * count / total, 1),
         "copies": round(copies[key] / count, 1)}
        for key, count in in_lists.most_common(20)
    ]

    stages = sorted({(e["starts_on"], e["tournament_id"], e["tournament_name"]) for e in entries})[-SPARK_STAGES:]
    stage_of = {tournament_id: i for i, (_, tournament_id, _) in enumerate(stages)}
    for key, group in groups.items():
        group["signature"] = _signature(main_by_archetype.get(key, Counter()), group["lists"], in_main, total, spelled)
        group["spark"] = [0] * len(stages)
    for entry in entries:
        if entry["position"] <= 8 and entry["tournament_id"] in stage_of:
            groups[entry["archetype"].strip().lower()]["spark"][stage_of[entry["tournament_id"]]] += 1
    # "Modern" e "modern" sono lo stesso formato, come gli archetipi.
    format_spellings: dict[str, Counter[str]] = {}
    for entry in entries:
        name = (entry["format"] or "").strip()
        if name:
            format_spellings.setdefault(name.lower(), Counter())[name] += 1
    formats = sorted(
        ({"format": _label_of(spelled_as), "lists": sum(spelled_as.values())} for spelled_as in format_spellings.values()),
        key=lambda f: (-f["lists"], f["format"].lower()),
    )
    return ArchiveMetaOut(
        total_lists=total, archetypes=archetypes, top_cards=top_cards,
        stages=[{"tournament_id": tid, "name": name, "starts_on": day} for day, tid, name in stages],
        formats=formats,
    )


def _signature(cards: Counter[str], lists: int, everywhere: Counter[str], total: int, spelled: dict[str, str]) -> str:
    """La carta firma di un archetipo: fra quelle nel main di almeno metà delle
    sue liste, quella che vi compare più spesso che nel resto del metagame.
    Urza's Saga in mezzo meta non distingue nessuno; Ancient Stirrings sì."""
    if not lists:
        return ""
    candidates = [(key, count) for key, count in cards.items() if 2 * count >= lists]
    if not candidates:
        return ""
    others = max(total - lists, 1)
    key, _ = max(candidates, key=lambda kc: (kc[1] / lists - (everywhere[kc[0]] - kc[1]) / others, kc[1], kc[0]))
    return spelled[key]


@router.get("/matchups", response_model=ArchiveMatchupsOut)
def archive_matchups(
    fmt: str = Query(default="", alias="format", max_length=80),
    store: str = Query(default="", max_length=120),
    days: int = Query(default=90, ge=0, le=3650),
    game: str = Query(default="mtg", max_length=20),
    db: Session = Depends(get_db),
) -> ArchiveMatchupsOut:
    """La matrice dei matchup, come su MTGTop8: per ogni coppia degli archetipi
    più giocati, come sono andati i match fra liste dell'archivio. Contano solo
    i match fra due liste con l'archetipo indicato; i mirror e i bye no."""
    entries = _entries(db.execute(_filtered(game, fmt.strip(), "", "", store.strip(), days)).all(), db)
    archetype_of: dict[int, str] = {}
    spellings: dict[str, Counter[str]] = {}
    for entry in entries:
        key = entry["archetype"].strip().lower()
        if not key:
            continue
        archetype_of[entry["registration_id"]] = key
        spellings.setdefault(key, Counter())[entry["archetype"].strip()] += 1
    ranked = sorted(spellings, key=lambda k: (-sum(spellings[k].values()), k))[:MATCHUP_ARCHETYPES]
    chosen = set(ranked)

    tournament_ids = {entry["tournament_id"] for entry in entries}
    limited = [name.lower() for name in get_game(game).limited_formats]
    # Un'unica query per tutti i tornei; i turni di un segmento limited (il
    # draft prima del constructed) si giocano con un altro mazzo e non contano.
    pairings = db.execute(
        select(Pairing.player_a_registration_id, Pairing.player_b_registration_id, Pairing.result)
        .join(Round, Round.id == Pairing.round_id)
        .where(
            Round.tournament_id.in_(tournament_ids),
            Pairing.player_b_registration_id.is_not(None),
            Pairing.result.in_(("A", "B", "D")),
            func.lower(func.coalesce(Round.format, "")).not_in(limited),
        )
    ).all() if tournament_ids else []

    # cells[(a, b)] = [vittorie di a, sconfitte, pareggi]
    cells: dict[tuple[str, str], list[int]] = {}
    matches = 0
    for reg_a, reg_b, result in pairings:
        a, b = archetype_of.get(reg_a), archetype_of.get(reg_b)
        if a not in chosen or b not in chosen or a == b:
            continue
        matches += 1
        outcome_a = {"A": 0, "B": 1, "D": 2}[result]
        outcome_b = {"A": 1, "B": 0, "D": 2}[result]
        cells.setdefault((a, b), [0, 0, 0])[outcome_a] += 1
        cells.setdefault((b, a), [0, 0, 0])[outcome_b] += 1

    labels = {key: _label_of(spellings[key]) for key in ranked}
    return ArchiveMatchupsOut(
        archetypes=[labels[key] for key in ranked],
        matches=matches,
        cells=[
            {"archetype": labels[a], "opponent": labels[b], "wins": w, "losses": lo, "draws": d,
             "win_rate": round(100 * (w + d / 2) / (w + lo + d), 1)}
            for (a, b), (w, lo, d) in sorted(cells.items())
        ],
    )


@router.get("/{decklist_id}", response_model=ArchiveDeckDetailOut)
def archive_deck(decklist_id: int, db: Session = Depends(get_db)) -> ArchiveDeckDetailOut:
    entries = _entries(db.execute(_public_lists().where(Decklist.id == decklist_id)).all(), db)
    if not entries:
        raise HTTPException(status_code=404, detail="Lista non pubblica o inesistente")
    return ArchiveDeckDetailOut(**entries[0])
