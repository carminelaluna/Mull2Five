"""
Router liste — le liste salvate del giocatore, il controllo di una lista e la
ricerca carte per il costruttore.

Le regole e le carte vengono da services/decklists.py, un gioco alla volta: per
ora solo Magic. Per un gioco senza strumenti la ricerca risponde 501, il
controllo conta le carte senza giudicarle.
"""
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.limiter import limiter
from backend.app.core.problems import Problem
from backend.app.db import get_db
from backend.app.games import GAMES, is_enabled
from backend.app.models import SavedDeck, User, now_utc
from backend.app.schemas import (
    CardLookupIn,
    CardOut,
    DeckNamesOut,
    DeckValidateIn,
    DeckValidateOut,
    SavedDeckIn,
    SavedDeckOut,
)
from backend.app.security import account_or_ip, get_current_user
from backend.app.services.card_names import RenamedCard
from backend.app.services.deck_check import finish_later, finish_saved_deck, read_deck
from backend.app.services.deck_names import deck_names
from backend.app.services.decklists import (
    CARD_SOURCES,
    LEGALITY_UNKNOWN,
    CardSource,
    validate_decklist,
)

router = APIRouter(tags=["decks"])

MAX_SAVED_DECKS = 200


def saved_deck_out(deck: SavedDeck, renamed: list[RenamedCard] | None = None) -> SavedDeckOut:
    validation = validate_decklist(deck.raw_text, deck.format, deck.game)
    return SavedDeckOut(
        id=deck.id, name=deck.name, game=deck.game, format=deck.format, archetype=deck.archetype,
        raw_text=deck.raw_text, main_count=validation.main_count, side_count=validation.side_count,
        errors=validation.errors if deck.raw_text.strip() else [], updated_at=deck.updated_at,
        renamed=renamed or [],
    )


def _own_deck(deck_id: int, user: User, db: Session) -> SavedDeck:
    deck = db.get(SavedDeck, deck_id)
    if not deck or deck.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Lista non trovata")
    return deck


def _check_game(code: str) -> None:
    if code not in GAMES or not is_enabled(code):
        raise HTTPException(status_code=422, detail="Gioco non disponibile")


@router.get("/decks", response_model=list[SavedDeckOut])
def my_decks(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[SavedDeckOut]:
    decks = db.scalars(
        select(SavedDeck).where(SavedDeck.owner_id == user.id)
        .order_by(SavedDeck.updated_at.desc(), SavedDeck.id.desc())
    ).all()
    return [saved_deck_out(deck) for deck in decks]


@router.get("/decks/names", response_model=DeckNamesOut)
@limiter.limit("120/minute", key_func=account_or_ip)
def names_to_pick(
    request: Request,
    game: str = Query(default="mtg", max_length=20),
    fmt: str = Query(default="", alias="format", max_length=80),
    db: Session = Depends(get_db),
) -> DeckNamesOut:
    """I nomi dei mazzi di un formato, da scegliere caricando una lista."""
    return DeckNamesOut(names=deck_names(game, fmt, db))


@router.post("/decks", response_model=SavedDeckOut, status_code=201)
def create_deck(
    payload: SavedDeckIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> SavedDeckOut:
    _check_game(payload.game)
    count = db.scalar(select(func.count(SavedDeck.id)).where(SavedDeck.owner_id == user.id)) or 0
    if count >= MAX_SAVED_DECKS:
        raise Problem(409, "Puoi salvare al massimo {n} liste.", n=MAX_SAVED_DECKS)
    owner_id = user.id
    db.commit()      # la connessione non aspetta Scryfall
    check = read_deck(payload.raw_text, payload.format, payload.game)
    deck = SavedDeck(owner_id=owner_id, **payload.model_dump(exclude={"raw_text"}), raw_text=check.raw_text,
                     names_pending=check.pending)
    db.add(deck)
    db.commit()
    db.refresh(deck)
    if not check.finished:
        finish_later(finish_saved_deck, deck.id, deck.raw_text)
    return saved_deck_out(deck, check.renamed)


@router.put("/decks/{deck_id}", response_model=SavedDeckOut)
def update_deck(
    deck_id: int, payload: SavedDeckIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> SavedDeckOut:
    _own_deck(deck_id, user, db)
    _check_game(payload.game)
    db.commit()      # la connessione non aspetta Scryfall
    check = read_deck(payload.raw_text, payload.format, payload.game)
    deck = _own_deck(deck_id, user, db)
    for field, value in payload.model_dump().items():
        setattr(deck, field, value)
    deck.raw_text = check.raw_text
    deck.names_pending = check.pending
    deck.updated_at = now_utc()
    db.commit()
    db.refresh(deck)
    if not check.finished:
        finish_later(finish_saved_deck, deck.id, deck.raw_text)
    return saved_deck_out(deck, check.renamed)


@router.delete("/decks/{deck_id}", status_code=204)
def delete_deck(deck_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Response:
    db.delete(_own_deck(deck_id, user, db))
    db.commit()
    return Response(status_code=204)


@router.post("/decks/validate", response_model=DeckValidateOut)
@limiter.limit("60/minute", key_func=account_or_ip)
def check_deck(
    request: Request, payload: DeckValidateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> DeckValidateOut:
    """Le regole del formato; con legality=true anche le carte bandite o non legali."""
    if not payload.legality:
        rules = validate_decklist(payload.raw_text, payload.format, payload.game)
        return DeckValidateOut(main_count=rules.main_count, side_count=rules.side_count,
                               status=rules.status, errors=rules.errors)
    db.commit()      # la connessione non aspetta Scryfall
    # Sui nomi con cui la lista si salverà: "Fulmine" è legale.
    check = read_deck(payload.raw_text, payload.format, payload.game, legality=True)
    errors = check.errors if check.finished else [*check.errors, LEGALITY_UNKNOWN]
    return DeckValidateOut(main_count=check.main_count, side_count=check.side_count,
                           status="invalid" if errors else "valid", errors=errors)


def _card_source(game: str) -> CardSource:
    source = CARD_SOURCES.get(game)
    if not source:
        raise HTTPException(status_code=501, detail="Ricerca carte non ancora disponibile per questo gioco")
    return source


@router.get("/cards/search")
@limiter.limit("120/minute", key_func=account_or_ip)
def search_cards(
    request: Request,
    q: str = Query(default="", max_length=80),
    game: str = Query(default="mtg", max_length=20),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, list[str]]:
    """I nomi di carta che iniziano (o quasi) con q, per l'autocompletamento."""
    source = _card_source(game)
    query = q.strip()
    if len(query) < 2:
        return {"names": []}
    db.commit()      # la connessione non aspetta Scryfall
    try:
        return {"names": source.search(query)}
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Ricerca carte non disponibile: riprova più tardi") from exc


@router.post("/cards/lookup", response_model=list[CardOut])
@limiter.limit("60/minute", key_func=account_or_ip)
def lookup_cards(request: Request, payload: CardLookupIn) -> list[dict]:
    """Costo, tipo e immagine delle carte di una lista: il costruttore le raggruppa
    per tipo, la vista grafica (deck-view.js) le mostra. Senza accesso: le liste
    dell'archivio sono pubbliche, e il browser non può chiedere a Scryfall da sé
    (la CSP lascia chiamare solo il sito)."""
    source = _card_source(payload.game)
    names = [name.strip() for name in dict.fromkeys(payload.names) if name.strip()]
    if not names:
        return []
    try:
        return source.lookup(names)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Carte non disponibili: riprova più tardi") from exc
