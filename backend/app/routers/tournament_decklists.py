"""
tournament_decklists.py — La lista del mazzo consegnata per un torneo, dal giocatore o dal banco.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from backend.app.core.cache import cache_invalidate
from backend.app.db import get_db
from backend.app.models import (
    Decklist,
    DecklistRevision,
    Registration,
    Tournament,
    TournamentStatus,
    User,
)
from backend.app.schemas import (
    DecklistCreate,
    DecklistOut,
    RenamedCardOut,
)
from backend.app.security import (
    get_current_user,
)
from backend.app.services.deck_check import finish_decklist, finish_later, read_deck
from backend.app.services.pairings import (
    decklists_locked,
)
from backend.app.services.tournament_access import (
    JUDGES,
    ensure_tournament_live,
    load_registration_for_tournament,
    load_tournament_for_staff,
    owns_tournament,
    staff_role,
)

router = APIRouter(prefix="/tournaments", tags=["tournaments"])


@router.get("/{tournament_id}/decklist", response_model=DecklistOut)
def my_decklist(
    tournament_id: int,
    format: str = "",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Decklist:
    """La lista che il giocatore ha inviato per questo torneo. Senza questa non
    poteva né rileggerla né correggerla: il client aveva solo lo stato."""
    registration = db.scalar(
        select(Registration)
        .where(Registration.tournament_id == tournament_id, Registration.player_id == user.id)
        .options(selectinload(Registration.decklists))
    )
    if not registration:
        raise HTTPException(status_code=404, detail="Iscrizione non trovata")
    decklist = registration.decklist_for(format)
    if not decklist:
        raise HTTPException(status_code=404, detail="Nessuna lista inviata")
    return decklist


@router.get("/{tournament_id}/registrations/{registration_id}/decklists", response_model=list[DecklistOut])
def player_decklists(
    tournament_id: int, registration_id: int,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> list[Decklist]:
    """Le liste di un giocatore, per il deck check al tavolo: chi organizza sempre, chi
    arbitra solo mentre si gioca. Lo scorekeeper conferma risultati, e non le legge."""
    tournament = load_tournament_for_staff(tournament_id, user, db)
    if not owns_tournament(tournament, user, db):
        if staff_role(tournament.id, user.id, db) not in JUDGES:
            raise HTTPException(status_code=403, detail="Le liste le legge solo chi arbitra")
        if tournament.status != TournamentStatus.RUNNING:
            raise HTTPException(status_code=409, detail="Le liste si leggono solo a torneo in corso")
    registration = load_registration_for_tournament(tournament.id, registration_id, db)
    return sorted(registration.decklists, key=lambda deck: deck.id)


def _store_decklist(
    registration: Registration, tournament: Tournament, payload: DecklistCreate, editor: User, db: Session,
) -> DecklistOut:
    """Salva una lista, mandata dal giocatore o caricata dallo staff. Le carte
    prendono il nome inglese; nello storico resta la lista com'era scritta."""
    registration_id, editor_id = registration.id, editor.id
    deck_format, game = payload.format or tournament.format, tournament.game
    legality = tournament.legal_validation_enabled
    db.commit()      # la connessione non aspetta Scryfall: vedi services/deck_check.py
    check = read_deck(payload.raw_text, deck_format, game, legality)
    registration = db.scalar(select(Registration).where(Registration.id == registration_id))
    if not registration:     # tolta mentre si controllavano le carte
        raise HTTPException(status_code=404, detail="Iscrizione non trovata")
    # Senza nome (l'app di prima) resta quello che c'era.
    registration.archetype = payload.archetype.strip() or registration.archetype
    fmt = (payload.format or "").strip()
    decklist = registration.decklist_for(fmt) or Decklist(
        registration_id=registration.id, format=fmt, raw_text=""
    )
    decklist.raw_text = check.raw_text
    decklist.main_count = check.main_count
    decklist.side_count = check.side_count
    decklist.status = check.status
    decklist.validation_errors = "\n".join(check.errors)
    decklist.names_pending = check.pending
    db.add(registration)
    db.add(decklist)
    db.add(DecklistRevision(
        registration_id=registration.id, edited_by_id=editor_id, raw_text=payload.raw_text,
        main_count=check.main_count, side_count=check.side_count,
        status=check.status, validation_errors="\n".join(check.errors),
    ))
    db.commit()
    db.refresh(decklist)
    # Chi ha appena mandato la lista e ricarica la pagina del torneo la deve
    # vedere; l'organizzatore pure, negli iscritti.
    cache_invalidate(f"my-reg:{tournament.id}:{registration.player_id}")
    cache_invalidate(f"registrations:{tournament.id}")
    saved = DecklistOut.model_validate(decklist)
    saved.renamed = [RenamedCardOut.model_validate(card) for card in check.renamed]
    if not check.finished:
        finish_later(finish_decklist, decklist.id, decklist.raw_text)
    return saved


@router.post("/{tournament_id}/decklist", response_model=DecklistOut)
def submit_decklist(
    tournament_id: int,
    payload: DecklistCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DecklistOut:
    registration = db.scalar(
        select(Registration)
        .where(Registration.tournament_id == tournament_id, Registration.player_id == user.id)
        .options(selectinload(Registration.tournament), selectinload(Registration.decklists))
    )
    if not registration:
        raise HTTPException(status_code=404, detail="Iscrizione non trovata")
    if decklists_locked(registration.tournament):
        raise HTTPException(status_code=409, detail="Le liste sono chiuse: chiedi all'organizzatore di riaprirle")
    return _store_decklist(registration, registration.tournament, payload, user, db)


@router.post("/{tournament_id}/registrations/{registration_id}/decklist", response_model=DecklistOut)
def submit_decklist_for_registration(
    tournament_id: int,
    registration_id: int,
    payload: DecklistCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DecklistOut:
    """L'organizzatore/staff carica la decklist per conto di un iscritto (deck check
    al banco). Non soggetto al lock delle liste, a differenza dell'invio del giocatore.

    A torneo chiuso si aggiunge solo una lista che manca, per l'archivio: quelle
    consegnate sono il verbale, e per cambiarle si riapre il torneo."""
    tournament = load_tournament_for_staff(tournament_id, user, db)
    registration = load_registration_for_tournament(tournament_id, registration_id, db)
    if registration.decklist_for((payload.format or "").strip()):
        ensure_tournament_live(tournament)
    return _store_decklist(registration, tournament, payload, user, db)
