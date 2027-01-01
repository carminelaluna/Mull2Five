"""
tournament_rounds.py — Il torneo mentre si gioca.

Turni e abbinamenti, risultati (dello staff e dei giocatori), correzioni,
timer, tabellone, classifica, schermi in sala, controlli delle liste e day 2.
Le rotte stanno sotto /tournaments come le altre: qui cambia solo il file,
perché tournaments.py era diventato illeggibile.
"""
from collections import Counter
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, joinedload, selectinload

from backend.app.core.cache import cache_get, cache_invalidate, cache_set
from backend.app.core.limiter import limiter
from backend.app.core.problems import Problem
from backend.app.db import get_db
from backend.app.models import (
    AuditLog,
    DeckCheck,
    Pairing,
    PairingResultReport,
    Penalty,
    Registration,
    ResultReportStatus,
    Round,
    StaffRole,
    TableStatus,
    Tournament,
    TournamentStaff,
    TournamentStatus,
    TournamentStructure,
    User,
)
from backend.app.schemas import (
    AuditLogOut,
    BoardPlayerOut,
    BracketMatchOut,
    Day2ConversionRow,
    Day2In,
    DeckCheckIn,
    DeckCheckOut,
    ManualPairingIn,
    ManualRoundIn,
    MetaStatRow,
    PairingResultIn,
    PairingResultRejectIn,
    PublicDisplayOut,
    PublicPairingOut,
    PublicResultsOut,
    PublicStandingRow,
    RegenerateRoundIn,
    RoundBoardOut,
    RoundFormatIn,
    RoundOut,
    StandingOut,
    TableAssignIn,
    TableExtendIn,
    TableStatusIn,
    TardinessIn,
    TimerExtendIn,
    TimerRestartIn,
)
from backend.app.security import (
    account_or_ip,
    get_current_user,
    get_optional_user,
    require_organizer,
)
from backend.app.services.audit import write_audit
from backend.app.services.notifications import (
    notify_judge_call,
    notify_pairings_ready,
    notify_result_to_confirm,
)
from backend.app.services.pairings import (
    BRACKET_PHASES,
    apply_pairing_result,
    bracket_in_order,
    bracket_is_over,
    bracket_matches_results,
    calculate_standings,
    close_open_reports,
    create_round_for_tournament,
    eligible_registrations,
    ensure_allowed_score,
    ensure_hand_pairings,
    ensure_latest_round_has_results,
    lose_seat,
    names_out,
    new_pairing,
    plan_round,
    planned_swiss_rounds,
    round_out,
    save_round,
    seats_by_hand,
    swiss_field_size,
    with_players,
    write_result,
)
from backend.app.services.stores import store_role
from backend.app.services.tournament_access import (
    ensure_tournament_live,
    is_tournament_staff,
    load_owned_tournament,
    load_registration_for_tournament,
    load_tournament_for_head_judge,
    load_tournament_for_staff,
    owns_tournament,
    staff_role,
    tournament_judges,
    tournament_managers,
    visible_tournament,
)

router = APIRouter(prefix="/tournaments", tags=["tournaments"])


@router.get("/{tournament_id}/standings", response_model=list[StandingOut])
def get_standings(
    tournament_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[StandingOut]:
    tournament = visible_tournament(tournament_id, user, db)
    if not tournament.standings_public and not owns_tournament(tournament, user, db):
        return []
    cache_key = f"standings:{tournament_id}"
    cached = cache_get(cache_key)
    if cached is not None:
        return cached
    result = calculate_standings(tournament_id, db)
    cache_set(cache_key, result, ttl=30.0)   # 30s — invalidata esplicitamente dopo ogni risultato
    return result


@router.get("/{tournament_id}/rounds", response_model=list[RoundOut])
def list_rounds(
    tournament_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RoundOut]:
    tournament = visible_tournament(tournament_id, user, db)
    is_staff = owns_tournament(tournament, user, db) or is_tournament_staff(tournament_id, user.id, db)
    rounds = db.scalars(
        select(Round)
        .where(Round.tournament_id == tournament_id)
        .options(
            *with_players(selectinload(Round.pairings)),
            selectinload(Round.pairings).selectinload(Pairing.assigned_judge),
        )
        .order_by(Round.number)
    ).all()
    report_map = latest_result_reports(tournament_id, db)
    if not is_staff:
        rounds = [round_obj for round_obj in rounds if round_obj.is_published and tournament.pairings_public]
    return [round_out(round_obj, report_map) for round_obj in rounds]


@router.get("/{tournament_id}/my-pairings", response_model=list[RoundOut])
def my_pairings(
    tournament_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RoundOut]:
    # Niente cache: dato live e per-giocatore. Con più worker Gunicorn la cache
    # in-memory è per-processo e l'invalidazione non si propaga: un avversario
    # potrebbe non vedere il risultato appena inserito (sezione conferma assente).
    # La query carica solo i 3 pairing del giocatore, è economica.
    registration = db.scalar(
        select(Registration).where(
            Registration.tournament_id == tournament_id,
            Registration.player_id == user.id,
        )
    )
    if not registration:
        raise HTTPException(status_code=404, detail="Iscrizione non trovata")

    # Carica SOLO i pairing di questo giocatore (3 righe), non tutti i 1500
    pairings = db.scalars(
        select(Pairing)
        .join(Round)
        .where(
            Round.tournament_id == tournament_id,
            Pairing.has_seat(registration.id),
        )
        .options(
            selectinload(Pairing.round),
            *with_players(),
        )
        .order_by(Round.number)
    ).all()

    # Raggruppa per round
    round_map: dict[int, tuple[Round, list[Pairing]]] = {}
    for pairing in pairings:
        rnd = pairing.round
        if rnd.id not in round_map:
            round_map[rnd.id] = (rnd, [])
        round_map[rnd.id][1].append(pairing)

    report_map = latest_result_reports(tournament_id, db)
    result = []
    for rnd, player_pairings in sorted(round_map.values(), key=lambda x: x[0].number):
        # NON mutare rnd.pairings: assegnare la relazione ORM dissocia gli altri
        # pairing dal round (UPDATE round_id=NULL al commit successivo)
        result.append(round_out(rnd, report_map, pairings=player_pairings))

    for rnd_out in result:
        for item in rnd_out.pairings:
            if item.table_status == TableStatus.ATTENTION and not item.result:
                item.judge_called_by_me = _judge_caller(
                    tournament_id, rnd_out.number, item.table_number, db) == user.id

    if registration.tournament.is_online:
        # Online l'avversario si cerca col suo nome in gioco: lo vede solo chi ci gioca.
        by_id = {pairing.id: pairing for pairing in pairings}
        for rnd_out in result:
            for item in rnd_out.pairings:
                pairing = by_id[item.id]
                item.player_a_handle = pairing.player_a.game_handle
                item.player_b_handle = pairing.player_b.game_handle if pairing.player_b else ""
                for seat, registration in zip(item.seats, pairing.seated, strict=False):
                    seat.handle = registration.game_handle
    return result


def _confirm_extra_round(tournament: Tournament, force: bool, db: Session) -> None:
    # Torneo svizzero "puro": i turni previsti sono ceil(log2(iscritti)). Generare
    # un turno oltre quel numero può ripetere gli abbinamenti → richiede conferma.
    if tournament.structure == TournamentStructure.SWISS and not force:
        field_size = swiss_field_size(tournament, eligible_registrations(tournament, db))
        planned = planned_swiss_rounds(tournament, field_size)
        next_number = len(tournament.rounds) + 1
        if next_number > planned:
            raise Problem(
                409,
                "EXTRA_SWISS_ROUND: i {turni} turni svizzeri previsti per {n} giocatori sono completati. "
                "Un turno aggiuntivo può ripetere gli abbinamenti: è sconsigliato.",
                turni=planned, n=field_size,
            )


@router.post("/{tournament_id}/rounds", response_model=RoundOut)
def create_round(
    tournament_id: int,
    force: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RoundOut:
    """Genera il round successivo. Organizzatore o capojudge: in sala è il capojudge
    a mandare avanti i turni, e se l'organizzatore esce dal negozio il torneo non
    deve fermarsi."""
    tournament, _ = load_tournament_for_head_judge(tournament_id, user, db)
    ensure_tournament_live(tournament)   # su torneo chiuso dà il messaggio giusto
    if tournament.status != TournamentStatus.RUNNING:
        raise HTTPException(status_code=409, detail="Avvia il torneo prima di creare i turni")
    ensure_latest_round_has_results(tournament_id, db)

    _confirm_extra_round(tournament, force, db)
    result = create_round_for_tournament(tournament, db)
    notify_pairings_ready(tournament, result.number, eligible_registrations(tournament, db))
    return result


# ── Abbinamenti a mano ────────────────────────────────────────

def _load_for_hand_pairings(tournament_id: int, user: User, db: Session) -> Tournament:
    tournament, _ = load_tournament_for_head_judge(tournament_id, user, db)
    ensure_tournament_live(tournament)
    if tournament.status != TournamentStatus.RUNNING:
        raise HTTPException(status_code=409, detail="Avvia il torneo prima di creare i turni")
    ensure_hand_pairings(tournament)
    return tournament


def _open_round(tournament_id: int, round_id: int, db: Session) -> Round:
    """Il turno da riscrivere: l'ultimo, e prima di qualunque risultato."""
    latest = db.scalar(
        select(Round).where(Round.tournament_id == tournament_id)
        .options(
            *with_players(selectinload(Round.pairings)),
        )
        .order_by(Round.number.desc())
    )
    if not latest or latest.id != round_id:
        raise HTTPException(status_code=409, detail="Turno bloccato: c'è già un turno successivo")
    if any(p.is_decided for p in latest.pairings):
        raise HTTPException(status_code=409, detail="Il turno ha già dei risultati: gli abbinamenti non si cambiano più")
    reported = db.scalar(
        select(func.count(PairingResultReport.id)).where(
            PairingResultReport.pairing_id.in_([p.id for p in latest.pairings]),
            PairingResultReport.status == ResultReportStatus.PENDING,
        )
    )
    if reported:
        raise HTTPException(status_code=409, detail="C'è un risultato da confermare: gli abbinamenti non si cambiano più")
    return latest


def _round_players(tournament: Tournament, round_obj: Round, db: Session) -> list[Registration]:
    """Chi gioca il turno: in svizzera chi oggi è idoneo, nel tabellone chi c'era già."""
    if round_obj.phase == "swiss":
        return eligible_registrations(tournament, db)
    return [player for p in round_obj.pairings for player in p.seated]


def _seats_of(pairings: list[Pairing]) -> dict[int, tuple[int, set[int]]]:
    """Per ogni iscrizione: il tavolo e chi ci gioca."""
    return {rid: (p.table_number, set(p.seated_ids)) for p in pairings for rid in p.seated_ids}


@router.get("/{tournament_id}/rounds/board", response_model=RoundBoardOut)
def round_board(
    tournament_id: int,
    round_id: int | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RoundBoardOut:
    """Il turno da scrivere a mano, senza salvare niente. Con `round_id` è quello
    in corso, senza è il prossimo, come lo abbinerebbe il sito."""
    tournament = _load_for_hand_pairings(tournament_id, user, db)
    if round_id:
        round_obj = _open_round(tournament_id, round_id, db)
        number, phase = round_obj.number, round_obj.phase
        players = _round_players(tournament, round_obj, db)
        known = {r.id for r in players}
        # Chi nel frattempo si è ritirato sparisce dal tavolo; gli altri restano.
        pairings = [ManualPairingIn.of(p.table_number, left)
                    for p in sorted(round_obj.pairings, key=lambda item: item.table_number)
                    if (left := [rid for rid in p.seated_ids if rid in known])]
    else:
        ensure_latest_round_has_results(tournament_id, db)
        number = len(tournament.rounds) + 1
        phase, seats = plan_round(tournament, db)
        if bracket_is_over(phase, seats):
            raise HTTPException(status_code=409, detail="Il tabellone è completo")
        players = [player for _, group in seats for player in group]
        pairings = [ManualPairingIn.of(table, [r.id for r in group]) for table, group in seats]
    return RoundBoardOut(
        round_id=round_id, number=number, phase=phase, pairings=pairings,
        players=[BoardPlayerOut(registration_id=r.id, name=r.player.display_name) for r in players],
    )


@router.post("/{tournament_id}/rounds/by-hand", response_model=RoundOut)
def create_round_by_hand(
    tournament_id: int,
    payload: ManualRoundIn,
    force: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RoundOut:
    """Il turno successivo con gli abbinamenti scritti a mano (per esempio quelli
    di EventLink). I giocatori lo vedono e ricevono l'avviso solo adesso."""
    tournament = _load_for_hand_pairings(tournament_id, user, db)
    if payload.number != len(tournament.rounds) + 1:
        raise HTTPException(status_code=409, detail="Il turno è già stato creato: riapri gli abbinamenti")
    ensure_latest_round_has_results(tournament_id, db)
    _confirm_extra_round(tournament, force, db)
    phase, planned = plan_round(tournament, db)
    if bracket_is_over(phase, planned):
        raise HTTPException(status_code=409, detail="Il tabellone è completo")
    players = [player for _, group in planned for player in group]
    seats = seats_by_hand(payload.pairings, players, tournament.table_size)
    write_audit(db, tournament_id, user.id, "manual_pairings",
                f"Turno {payload.number}: abbinamenti scritti a mano")
    result = save_round(tournament, phase, seats, db)
    _invalidate_round_caches(tournament_id)
    cache_invalidate(f"public-display:{tournament_id}")
    notify_pairings_ready(tournament, result.number, players)
    return result


@router.put("/{tournament_id}/rounds/{round_id}/pairings", response_model=RoundOut)
def replace_round_pairings(
    tournament_id: int,
    round_id: int,
    payload: ManualRoundIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RoundOut:
    """Riscrive gli abbinamenti del turno in corso, tutti insieme. Un tavolo con
    gli stessi giocatori resta com'è (judge, tempo extra); gli altri si rifanno.
    L'avviso arriva solo a chi cambia tavolo o avversario."""
    tournament = _load_for_hand_pairings(tournament_id, user, db)
    round_obj = _open_round(tournament_id, round_id, db)
    if payload.number != round_obj.number:
        raise HTTPException(status_code=409, detail="Il turno è cambiato: riapri gli abbinamenti")
    players = _round_players(tournament, round_obj, db)
    seats = seats_by_hand(payload.pairings, players, tournament.table_size)
    before = _seats_of(round_obj.pairings)
    # In quattro conta anche il posto: lì chi comincia l'ha deciso il sorteggio.
    same = tuple if tournament.table_size > 2 else frozenset
    kept = {same(p.seated_ids): p for p in round_obj.pairings}
    for table, group in seats:
        pairing = kept.pop(same(r.id for r in group), None)
        if pairing:
            pairing.table_number = table
        else:
            db.add(new_pairing(round_obj.id, table, group))
    db.execute(delete(PairingResultReport).where(
        PairingResultReport.pairing_id.in_([p.id for p in kept.values()])))
    for pairing in kept.values():
        db.delete(pairing)
    round_obj.outdated = False   # gli incontri li ha appena decisi chi sta in Regia
    write_audit(db, tournament_id, user.id, "manual_pairings",
                f"Turno {round_obj.number}: abbinamenti cambiati a mano")
    db.commit()
    db.refresh(round_obj)
    _invalidate_round_caches(tournament_id)
    cache_invalidate(f"public-display:{tournament_id}")
    after = _seats_of(round_obj.pairings)
    notify_pairings_ready(tournament, round_obj.number,
                          [r for r in players if before.get(r.id) != after.get(r.id)])
    return round_out(round_obj)


@router.get("/{tournament_id}/bracket", response_model=list[BracketMatchOut])
def get_bracket(
    tournament_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[BracketMatchOut]:
    tournament = visible_tournament(tournament_id, user, db)
    if not tournament.pairings_public and not owns_tournament(tournament, user, db):
        return []
    return _build_bracket(tournament, db)


def _build_bracket(tournament: Tournament, db: Session) -> list[BracketMatchOut]:
    """Il tabellone turno per turno, ogni turno dall'alto in basso."""
    matches: list[BracketMatchOut] = []
    for round_obj, pairings in bracket_in_order(tournament, db):
        for pairing in pairings:
            names = {r.id: r.player.display_name for r in pairing.seated}
            matches.append(
                BracketMatchOut(
                    pairing_id=pairing.id,
                    round_number=round_obj.number,
                    table_number=pairing.table_number,
                    player_a=pairing.player_a.player.display_name,
                    player_b=pairing.player_b.player.display_name if pairing.player_b else None,
                    match_wins_a=pairing.match_wins_a,
                    match_wins_b=pairing.match_wins_b,
                    winner=names.get(pairing.winner_id),
                    players=list(names.values()) if pairing.is_multiplayer else [],
                )
            )
    return matches


def tournament_has_scorekeeper(tournament_id: int, db: Session) -> bool:
    """Se qualcuno tiene il tabellone, i judge propongono invece di scrivere."""
    return bool(db.scalar(
        select(TournamentStaff.id).where(
            TournamentStaff.tournament_id == tournament_id,
            TournamentStaff.role == StaffRole.SCOREKEEPER,
        ).limit(1)
    ))


def _load_pairing_of_round(tournament_id: int, pairing_id: int, db: Session) -> Pairing:
    """Il tavolo, per scriverci: lo tocca una richiesta alla volta, fino al commit. Due insieme
    salvavano ognuna il numero che aveva cambiato, e da 2-0 e 0-2 usciva 2-2. Quello che ne
    dipende (le proposte aperte) si legge dopo."""
    pairing = db.scalar(
        select(Pairing)
        .join(Round)
        .where(Pairing.id == pairing_id, Round.tournament_id == tournament_id)
        .with_for_update(of=Pairing)
        .options(
            *with_players(selectinload(Pairing.round).selectinload(Round.pairings)),
        )
    )
    if not pairing:
        raise HTTPException(status_code=404, detail="Partita non trovata")
    return pairing


def _score(pairing: Pairing) -> str:
    """Il risultato com'è adesso, per il registro."""
    if not pairing.result:
        return "nessuno"
    if not pairing.is_multiplayer:
        return f"{pairing.match_wins_a}-{pairing.match_wins_b}"
    return next((f"vince {r.player.display_name}" for r in pairing.seated if r.id == pairing.winner_id), "patta")


def _ensure_open_or_owned(tournament: Tournament, user: User, db: Session) -> None:
    """A torneo chiuso i risultati sono il verbale: li tocca solo chi lo gestisce."""
    if tournament.status != TournamentStatus.RUNNING and not owns_tournament(tournament, user, db):
        raise HTTPException(status_code=409, detail="Il torneo è chiuso: il risultato lo corregge chi organizza")


def _invalidate_round_caches(tournament_id: int) -> None:
    cache_invalidate(f"standings:{tournament_id}")       # standings cambiano dopo ogni risultato
    cache_invalidate(f"result-reports:{tournament_id}")  # report map obsoleta
    cache_invalidate(f"my-pairings:{tournament_id}")     # card giocatori obsoleta
    cache_invalidate(f"public-display:{tournament_id}")  # schermi in sala: risultati e partite che mancano


@router.patch("/{tournament_id}/pairings/{pairing_id}/result", response_model=RoundOut)
def report_result(
    tournament_id: int,
    pairing_id: int,
    payload: PairingResultIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RoundOut:
    """Il risultato dal tavolo.

    Con uno scorekeeper nello staff il judge **propone**: il referto resta in
    attesa e in classifica ci va solo quando lo conferma chi tiene il
    tabellone. Senza scorekeeper, i judge scrivono direttamente come prima —
    non si aggiunge un passaggio a chi non l'ha chiesto.
    """
    tournament = load_tournament_for_staff(tournament_id, user, db)
    _ensure_open_or_owned(tournament, user, db)
    pairing = _load_pairing_of_round(tournament_id, pairing_id, db)

    if staff_role(tournament_id, user.id, db) == StaffRole.JUDGE             and not owns_tournament(tournament, user, db)             and tournament_has_scorekeeper(tournament_id, db):
        if not pairing.player_b_registration_id:
            raise HTTPException(status_code=409, detail="Il risultato di un bye è automatico")
        ensure_allowed_score(payload, pairing, db)
        close_open_reports(pairing.id, db)   # ne resta aperta una sola: questa
        db.add(PairingResultReport(
            pairing_id=pairing.id,
            reported_by_user_id=user.id,
            **payload.model_dump(),
        ))
        db.commit()
        db.refresh(pairing.round)
        _invalidate_round_caches(tournament_id)
        return round_out(pairing.round, latest_result_reports(tournament_id, db))

    before = _score(pairing)
    apply_pairing_result(tournament_id, pairing, payload, db)
    if tournament.status != TournamentStatus.RUNNING:
        write_audit(db, tournament_id, user.id, "correct_result",
                    f"Tavolo {pairing.table_number} round {pairing.round.number}, a torneo chiuso: "
                    f"{before} → {_score(pairing)}")
        db.commit()
    db.refresh(pairing.round)
    _invalidate_round_caches(tournament_id)
    return round_out(pairing.round)


@router.post("/{tournament_id}/pairings/{pairing_id}/confirm-report", response_model=RoundOut)
def confirm_staff_report(
    tournament_id: int,
    pairing_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RoundOut:
    """Conferma il referto proposto da un judge, e lo mette in classifica.

    Lo fa chi tiene il tabellone, il capojudge o l'organizzatore — non chi
    l'ha proposto: due paia di occhi, che è tutto il senso del ruolo.
    """
    tournament = load_tournament_for_staff(tournament_id, user, db)
    _ensure_open_or_owned(tournament, user, db)
    ruolo = staff_role(tournament_id, user.id, db)
    if not owns_tournament(tournament, user, db)             and ruolo not in {StaffRole.SCOREKEEPER, StaffRole.HEAD_JUDGE}:
        raise HTTPException(status_code=403, detail="Conferma chi tiene il tabellone")

    pairing = _load_pairing_of_round(tournament_id, pairing_id, db)
    report = latest_open_report(pairing_id, db)
    if not report:
        raise HTTPException(status_code=404, detail="Non c'è nessun referto da confermare")
    if report.reported_by_user_id == user.id:
        raise HTTPException(status_code=409, detail="Il referto lo conferma qualcun altro")

    apply_pairing_result(
        tournament_id,
        pairing,
        PairingResultIn.model_validate(report, from_attributes=True),
        db, confirmed=report,
    )
    db.refresh(pairing.round)
    _invalidate_round_caches(tournament_id)
    return round_out(pairing.round, latest_result_reports(tournament_id, db))


def _mark_outdated_round(corrected: Pairing, before: dict[int, str], old_score: str, db: Session) -> None:
    """Segna il turno che era già abbinato coi risultati di prima della correzione.

    In svizzera contano i punti di tutti i turni: è l'ultimo, se cambia chi ha
    vinto. Nel tabellone è il turno subito dopo (dalla svizzera, il primo della
    Top cut), e solo se gli incontri verrebbero diversi: rimettendo il risultato
    di prima il segno va via.
    """
    played = corrected.round
    if played.tournament.structure == TournamentStructure.ROUND_ROBIN:
        return   # il calendario non dipende dai risultati
    later = db.scalars(
        select(Round)
        .where(Round.tournament_id == played.tournament_id, Round.number > played.number)
        .order_by(Round.number)
    ).all()
    if not later:
        return
    new_winner = corrected.outcomes != before
    paired = next((r for r in later if r.phase in BRACKET_PHASES), None)
    if not paired:
        later[-1].outdated = later[-1].outdated or new_winner
    # Nella Top cut si entra per spareggi: dalla svizzera basta un punteggio diverso.
    elif new_winner or (played.phase not in BRACKET_PHASES
                        and _score(corrected) != old_score):
        db.flush()   # gli incontri si ricalcolano col risultato nuovo
        paired.outdated = not bracket_matches_results(played.tournament, paired, db)


# ── #39 Correzione risultato post-torneo + audit log ──────────
@router.patch("/{tournament_id}/pairings/{pairing_id}/correct", response_model=RoundOut)
def correct_pairing_result(
    tournament_id: int,
    pairing_id: int,
    payload: PairingResultIn,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> RoundOut:
    """Corregge il risultato di un tavolo anche a torneo concluso e ricalcola la
    classifica. L'azione viene tracciata nell'audit log (chi/quando/cosa). Un
    turno già abbinato col risultato di prima resta com'è, ma segnato `outdated`:
    rifarlo (`rounds/regenerate`) lo decide chi sta in Regia."""
    load_owned_tournament(tournament_id, organizer, db)
    pairing = db.scalar(
        select(Pairing).join(Round)
        .where(Pairing.id == pairing_id, Round.tournament_id == tournament_id)
        .with_for_update(of=Pairing)
        .options(
            *with_players(selectinload(Pairing.round).selectinload(Round.pairings)),
        )
    )
    if not pairing:
        raise HTTPException(status_code=404, detail="Partita non trovata")
    if not pairing.player_b_registration_id:
        raise HTTPException(status_code=409, detail="I BYE non si correggono")
    before, old = pairing.outcomes, _score(pairing)
    write_result(pairing, payload, db)
    _mark_outdated_round(pairing, before, old, db)
    write_audit(db, tournament_id, organizer.id, "correct_result",
                 f"Tavolo {pairing.table_number} round {pairing.round.number}: {old} → {_score(pairing)}")
    db.commit()
    db.refresh(pairing.round)
    _invalidate_round_caches(tournament_id)
    return round_out(pairing.round)


@router.get("/{tournament_id}/audit", response_model=list[AuditLogOut])
def list_audit(
    tournament_id: int,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> list[AuditLogOut]:
    load_owned_tournament(tournament_id, organizer, db)
    logs = db.scalars(
        select(AuditLog).where(AuditLog.tournament_id == tournament_id)
        .options(joinedload(AuditLog.editor)).order_by(AuditLog.created_at.desc())
    ).all()
    return [AuditLogOut(id=lg.id, action=lg.action, detail=lg.detail,
                        editor=(lg.editor.display_name if lg.editor else "?"),
                        created_at=lg.created_at) for lg in logs]


# ── #37 Rifare l'ultimo turno: dopo una correzione, o con degli assenti ──
@router.post("/{tournament_id}/rounds/regenerate", response_model=RoundOut)
def regenerate_round(
    tournament_id: int,
    payload: RegenerateRoundIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RoundOut:
    """Rifà da capo gli abbinamenti dell'ultimo turno, coi risultati e gli
    iscritti di adesso. Solo finché nessun tavolo ha un risultato: quelli solo
    segnati da un giocatore si perdono. Chi è in `drop_registration_ids` viene
    prima ritirato (no-show). L'avviso arriva solo a chi cambia tavolo o
    avversario. Organizzatore o capojudge, come la generazione."""
    tournament, _ = load_tournament_for_head_judge(tournament_id, user, db)
    if tournament.status != TournamentStatus.RUNNING:
        raise HTTPException(status_code=409, detail="Il torneo non è in corso")
    latest = db.scalar(
        select(Round).where(Round.tournament_id == tournament_id)
        .options(selectinload(Round.pairings)).order_by(Round.number.desc())
    )
    if not latest:
        raise HTTPException(status_code=409, detail="Nessun turno da rifare")
    if payload.round_id is not None and payload.round_id != latest.id:
        raise HTTPException(status_code=409, detail="Turno bloccato: c'è già un turno successivo")
    if any(p.is_decided for p in latest.pairings):
        raise HTTPException(status_code=409, detail="Il turno ha già dei risultati: non si può più rifare")
    # Marca assenti come ritirati
    for rid in set(payload.drop_registration_ids):
        reg = db.get(Registration, rid)
        if reg and reg.tournament_id == tournament_id:
            reg.dropped = True
            db.add(reg)
    if payload.drop_registration_ids:
        write_audit(db, tournament_id, user.id, "no_show",
                     f"Segnati assenti: {len(set(payload.drop_registration_ids))} giocatori, round {latest.number} rigenerato")
    else:
        write_audit(db, tournament_id, user.id, "regenerate_round", f"Round {latest.number} rigenerato")
    before, round_format = _seats_of(latest.pairings), latest.format
    # Il turno vecchio e quello nuovo in una transazione sola: se non si riesce a
    # riabbinare (giocatori rimasti in meno di due) resta quello di prima.
    for p in list(latest.pairings):
        db.delete(p)
    db.delete(latest)
    db.flush()
    db.expire(tournament, ["rounds"])
    result = create_round_for_tournament(tournament, db, seated=set(before))
    if round_format:
        db.get(Round, result.id).format = result.format = round_format
        db.commit()
    _invalidate_round_caches(tournament_id)
    cache_invalidate(f"public-display:{tournament_id}")
    after = _seats_of(db.get(Round, result.id).pairings)
    notify_pairings_ready(tournament, result.number,
                          [r for r in eligible_registrations(tournament, db)
                           if r.id in after and before.get(r.id) != after[r.id]])
    return result


# ── #41 Statistiche meta (archetipi + win rate) ───────────────
def compute_meta_stats(tournament_id: int, db: Session) -> list[MetaStatRow]:
    """Ripartizione per archetipo: quanti l'hanno giocato e come è andata.

    I bye non contano: sono punti in classifica, ma nessun mazzo li ha vinti."""
    standings = calculate_standings(tournament_id, db)
    byes = Counter(db.scalars(
        select(Pairing.player_a_registration_id).join(Round)
        .where(Round.tournament_id == tournament_id, Pairing.player_b_registration_id.is_(None))
    ).all())
    regs = db.scalars(select(Registration).where(Registration.tournament_id == tournament_id)).all()
    arch_by_reg = {r.id: (r.archetype.strip() or "Sconosciuto") for r in regs}
    agg: dict[str, dict] = {}
    for s in standings:
        arch = arch_by_reg.get(s.registration_id, "Sconosciuto")
        # calculate_standings scrive il record come "vittorie/sconfitte/pareggi":
        # leggerlo in un altro ordine gonfia il win rate (le sconfitte finivano
        # fra i pareggi e sparivano dal denominatore).
        try:
            w, ls, d = (int(x) for x in str(s.record).split("/"))
        except (ValueError, AttributeError):
            w = d = ls = 0
        a = agg.setdefault(arch, {"players": 0, "wins": 0, "draws": 0, "losses": 0})
        a["players"] += 1
        a["wins"] += max(0, w - byes[s.registration_id])
        a["draws"] += d
        a["losses"] += ls
    rows = []
    for arch, a in agg.items():
        games = a["wins"] + a["losses"]
        rows.append(MetaStatRow(
            archetype=arch, players=a["players"], wins=a["wins"], draws=a["draws"], losses=a["losses"],
            win_rate=round(a["wins"] / games * 100, 1) if games else 0.0,
        ))
    rows.sort(key=lambda r: (-r.players, -r.win_rate))
    return rows


@router.get("/{tournament_id}/meta-stats", response_model=list[MetaStatRow])
def meta_stats(
    tournament_id: int,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> list[MetaStatRow]:
    """Metagame a torneo in corso: solo per chi lo organizza."""
    load_owned_tournament(tournament_id, organizer, db)
    return compute_meta_stats(tournament_id, db)


@router.get("/{tournament_id}/public-meta", response_model=list[MetaStatRow])
def public_meta_stats(
    tournament_id: int, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db),
) -> list[MetaStatRow]:
    """Metagame di un torneo concluso, per la pagina coverage e lo storico.

    Vincolato alla classifica pubblica: gli archetipi compaiono già lì accanto
    ai nomi, quindi chi nasconde la classifica non se li vede uscire da qui.
    """
    tournament = visible_tournament(tournament_id, user, db)
    if tournament.status != TournamentStatus.COMPLETED or not tournament.standings_public:
        raise HTTPException(status_code=404, detail="Metagame non pubblico per questo torneo")
    return compute_meta_stats(tournament_id, db)


# ── #46 Bracket pubblico (SPA) ────────────────────────────────
@router.get("/{tournament_id}/public-bracket", response_model=list[BracketMatchOut])
def public_bracket(
    tournament_id: int, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db),
) -> list[BracketMatchOut]:
    tournament = visible_tournament(tournament_id, user, db)
    if not tournament.pairings_public:
        return []
    return _build_bracket(tournament, db)


@router.patch("/{tournament_id}/pairings/{pairing_id}/player-result", response_model=RoundOut)
def report_player_result(
    tournament_id: int,
    pairing_id: int,
    payload: PairingResultIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RoundOut:
    pairing = load_player_pairing(tournament_id, pairing_id, user, db)
    ensure_allowed_score(payload, pairing, db)
    if str(payload.winner_seat) in pairing.lost_seats:
        raise HTTPException(status_code=422, detail="Chi ha perso a tavolino non può vincere")
    reporter_id = player_registration_id_for_pairing(pairing, user)
    existing = latest_open_report(pairing.id, db)
    if existing and existing.reporter_registration_id != reporter_id:
        raise HTTPException(status_code=409, detail="C'è un risultato dell'avversario da confermare o rifiutare")
    if existing and existing.reporter_registration_id == reporter_id:
        for name, value in payload.model_dump().items():
            setattr(existing, name, value)
        # Dopo un rifiuto la proposta corretta torna da confermare.
        existing.status = ResultReportStatus.PENDING
        existing.note, existing.resolved_at = "", None
        existing.created_at = datetime.now(UTC)
        db.add(existing)
    else:
        db.add(
            PairingResultReport(
                pairing_id=pairing.id,
                reporter_registration_id=reporter_id,
                status=ResultReportStatus.PENDING,
                **payload.model_dump(),
            )
        )
    db.commit()
    db.refresh(pairing.round)
    notify_result_to_confirm(pairing, reporter_id)
    # Invalida PRIMA di ricostruire: così l'avversario vede subito il report e
    # gli compare la sezione "Conferma / Chiama Judge" (no attesa del TTL cache).
    cache_invalidate(f"result-reports:{tournament_id}")
    cache_invalidate(f"my-pairings:{tournament_id}")
    return round_out(pairing.round, latest_result_reports(tournament_id, db))


@router.post("/{tournament_id}/pairings/{pairing_id}/player-result/confirm", response_model=RoundOut)
def confirm_player_result(
    tournament_id: int,
    pairing_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RoundOut:
    pairing = load_player_pairing(tournament_id, pairing_id, user, db)
    reporter_id = player_registration_id_for_pairing(pairing, user)
    report = latest_open_report(pairing.id, db)
    if not report:
        raise HTTPException(status_code=404, detail="Non c'è nessun risultato da confermare")
    if report.reporter_registration_id == reporter_id:
        raise HTTPException(status_code=409, detail="Il risultato lo conferma l'avversario")
    apply_pairing_result(
        tournament_id,
        pairing,
        PairingResultIn.model_validate(report, from_attributes=True),
        db, confirmed=report,
    )
    db.refresh(pairing.round)
    _invalidate_round_caches(tournament_id)
    return round_out(pairing.round, latest_result_reports(tournament_id, db))


@router.post("/{tournament_id}/pairings/{pairing_id}/player-result/reject", response_model=RoundOut)
def reject_player_result(
    tournament_id: int,
    pairing_id: int,
    payload: PairingResultRejectIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RoundOut:
    pairing = load_player_pairing(tournament_id, pairing_id, user, db)
    reporter_id = player_registration_id_for_pairing(pairing, user)
    report = latest_open_report(pairing.id, db)
    if not report:
        raise HTTPException(status_code=404, detail="Non c'è nessun risultato da rifiutare")
    if report.reporter_registration_id == reporter_id:
        raise HTTPException(status_code=409, detail="Il risultato lo rifiuta l'avversario")
    report.status = ResultReportStatus.CONFLICT
    report.note = payload.note
    report.resolved_at = datetime.now(UTC)
    db.add(report)
    db.commit()
    db.refresh(pairing.round)
    cache_invalidate(f"result-reports:{tournament_id}")
    cache_invalidate(f"my-pairings:{tournament_id}")
    return round_out(pairing.round, latest_result_reports(tournament_id, db))


def _call_label(round_number: int, table_number: int) -> str:
    return f"Turno {round_number}, tavolo {table_number}"


def _judge_caller(tournament_id: int, round_number: int, table_number: int, db: Session) -> int | None:
    """Chi ha chiamato il judge per ultimo da questo tavolo: lo dice il registro."""
    return db.scalar(
        select(AuditLog.editor_id).where(
            AuditLog.tournament_id == tournament_id, AuditLog.action == "judge_call",
            AuditLog.detail == _call_label(round_number, table_number),
        ).order_by(AuditLog.id.desc()).limit(1)
    )


@router.post("/{tournament_id}/pairings/{pairing_id}/judge-call", status_code=204)
@limiter.limit("6/minute", key_func=account_or_ip)
def call_judge(
    request: Request,
    tournament_id: int,
    pairing_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Un giocatore chiama il judge al suo tavolo: in Regia il tavolo passa a «serve judge»."""
    pairing = load_player_pairing(tournament_id, pairing_id, user, db)
    tournament = pairing.round.tournament
    ensure_tournament_live(tournament)
    # Lo stato lo cambia una chiamata sola: due tocchi insieme fanno un avviso, non due.
    changed = db.execute(
        update(Pairing).where(Pairing.id == pairing_id, Pairing.table_status != TableStatus.ATTENTION)
        .values(table_status=TableStatus.ATTENTION)
    ).rowcount
    if not changed:
        return
    write_audit(db, tournament_id, user.id, "judge_call",
                _call_label(pairing.round.number, pairing.table_number))
    db.commit()
    notify_judge_call(pairing, tournament_judges(tournament, db)
                      or [manager.id for manager in tournament_managers(tournament, db)])


@router.delete("/{tournament_id}/pairings/{pairing_id}/judge-call", status_code=204)
def cancel_judge_call(
    tournament_id: int,
    pairing_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Il giocatore ritira la sua chiamata. Quella dell'avversario no: la chiude chi arbitra."""
    pairing = load_player_pairing(tournament_id, pairing_id, user, db)
    if pairing.table_status != TableStatus.ATTENTION:
        return
    if _judge_caller(tournament_id, pairing.round.number, pairing.table_number, db) != user.id:
        raise HTTPException(status_code=403, detail="La chiamata la annulla chi l'ha fatta")
    pairing.table_status = TableStatus.PLAYING
    db.commit()


@router.get("/{tournament_id}/public-results", response_model=PublicResultsOut)
def public_results(
    tournament_id: int, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db),
) -> PublicResultsOut:
    """Risultati pubblici di un torneo (storico): vincitore, classifica e — se le
    liste sono pubbliche e il torneo è concluso — le decklist. Prima della fine
    chiunque leggerebbe cosa gioca l'avversario. Nessuna autenticazione richiesta."""
    tournament = visible_tournament(tournament_id, user, db)

    rows: list[PublicStandingRow] = []
    if tournament.standings_public:
        standings = calculate_standings(tournament_id, db)
        decks: dict[int, Registration] = {}
        if tournament.decklists_public and tournament.status == TournamentStatus.COMPLETED:
            regs = db.scalars(
                select(Registration)
                .where(Registration.tournament_id == tournament_id)
                .options(selectinload(Registration.decklists))
            ).all()
            decks = {r.id: r for r in regs}
        for s in standings:
            reg = decks.get(s.registration_id)
            rows.append(PublicStandingRow(
                position=s.position, registration_id=s.registration_id, name=s.name,
                points=s.points, record=s.record,
                archetype=(reg.archetype if reg else "") or "",
                decklist=(reg.decklist.raw_text if reg and reg.decklist else None),
            ))
    return PublicResultsOut(
        tournament_id=tournament.id, public_id=tournament.public_id,
        name=tournament.name, format=tournament.format,
        starts_on=tournament.starts_on, start_time=tournament.start_time, status=tournament.status,
        standings_public=tournament.standings_public, decklists_public=tournament.decklists_public,
        standings=rows,
    )


@router.get("/{tournament_id}/public-display", response_model=PublicDisplayOut)
def public_display(
    tournament_id: int, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db),
) -> PublicDisplayOut:
    """Dati per lo schermo pubblico in negozio (TV/proiettore) — nessuna autenticazione.

    Turno, timer e partite che mancano si vedono sempre: con gli abbinamenti
    privati lo schermo del timer restava vuoto. I nomi ai tavoli solo con
    pairings_public, la classifica solo con standings_public. Cache 10s, anche
    senza Redis: regge il polling di più schermi, e un risultato la svuota.
    """
    cache_key = f"public-display:{tournament_id}"
    cached = cache_get(cache_key, in_process=True)
    if cached is not None:
        return cached

    tournament = visible_tournament(tournament_id, user, db)

    latest_round = db.scalar(
        select(Round)
        .where(Round.tournament_id == tournament_id, Round.is_published == True)  # noqa: E712
        .options(
            *with_players(selectinload(Round.pairings)),
        )
        .order_by(Round.number.desc())
    )
    matches = [p for p in latest_round.pairings if p.player_b_registration_id] if latest_round else []
    pairings_out: list[PublicPairingOut] = []
    if latest_round and tournament.pairings_public:
        base_end = latest_round.ends_at
        pairings_out = [
            PublicPairingOut(
                table_number=p.table_number,
                player_a=p.player_a.player.display_name,
                player_b=p.player_b.player.display_name if p.player_b else None,
                result=p.result,
                extra_seconds=p.extra_seconds,
                # Fine effettiva del tavolo = fine round + minuti extra concessi
                ends_at=(base_end + timedelta(seconds=p.extra_seconds)) if base_end else None,
                **names_out(p),
            )
            for p in sorted(latest_round.pairings, key=lambda x: x.table_number)
        ]

    standings = calculate_standings(tournament_id, db) if tournament.standings_public else []

    result = PublicDisplayOut(
        tournament_name=tournament.name,
        round_number=latest_round.number if latest_round else None,
        round_ends_at=latest_round.ends_at if latest_round else None,
        matches_left=sum(1 for p in matches if not p.result),
        matches_total=len(matches),
        pairings=pairings_out,
        standings=standings[:16],   # top 16 bastano per lo schermo
    )
    if tournament.status != TournamentStatus.DRAFT:   # la cache risponde a tutti, la bozza no
        cache_set(cache_key, result, ttl=10.0, in_process=True)
    return result


def _latest_round_or_404(tournament_id: int, db: Session) -> Round:
    rnd = db.scalar(
        select(Round)
        .where(Round.tournament_id == tournament_id)
        .order_by(Round.number.desc())
    )
    if not rnd:
        raise HTTPException(status_code=404, detail="Nessun turno generato")
    return rnd


@router.post("/{tournament_id}/timer/restart", response_model=RoundOut)
def restart_round_timer(
    tournament_id: int,
    payload: TimerRestartIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RoundOut:
    """(Ri)avvia il timer dell'ultimo round: ends_at = ora + minuti. Organizer o staff."""
    ensure_tournament_live(load_tournament_for_staff(tournament_id, user, db))
    rnd = _latest_round_or_404(tournament_id, db)
    now = datetime.now(UTC)
    rnd.starts_at = now
    rnd.ends_at = now + timedelta(minutes=payload.minutes)
    db.commit()
    db.refresh(rnd)
    cache_invalidate(f"public-display:{tournament_id}")
    return round_out(rnd, latest_result_reports(tournament_id, db))


@router.post("/{tournament_id}/timer/stop", response_model=RoundOut)
def stop_round_timer(
    tournament_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RoundOut:
    """Ferma il timer dell'ultimo round (ends_at = None). Organizer o staff."""
    load_tournament_for_staff(tournament_id, user, db)
    rnd = _latest_round_or_404(tournament_id, db)
    rnd.ends_at = None
    db.commit()
    db.refresh(rnd)
    cache_invalidate(f"public-display:{tournament_id}")
    return round_out(rnd, latest_result_reports(tournament_id, db))


@router.post("/{tournament_id}/timer/extend", response_model=RoundOut)
def extend_round_timer(
    tournament_id: int,
    payload: TimerExtendIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RoundOut:
    """Aggiunge minuti alla scadenza dell'intero round corrente. Organizer o staff."""
    ensure_tournament_live(load_tournament_for_staff(tournament_id, user, db))
    rnd = _latest_round_or_404(tournament_id, db)
    base = rnd.ends_at or datetime.now(UTC)
    if base.tzinfo is None:
        base = base.replace(tzinfo=UTC)
    rnd.ends_at = base + timedelta(minutes=payload.minutes)
    db.commit()
    db.refresh(rnd)
    cache_invalidate(f"public-display:{tournament_id}")
    return round_out(rnd, latest_result_reports(tournament_id, db))


@router.patch("/{tournament_id}/pairings/{pairing_id}/extend", response_model=RoundOut)
def extend_table_timer(
    tournament_id: int,
    pairing_id: int,
    payload: TableExtendIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RoundOut:
    """Aggiunge minuti al singolo tavolo (es. ruling del judge). Organizer o staff."""
    ensure_tournament_live(load_tournament_for_staff(tournament_id, user, db))
    pairing = _load_pairing_of_round(tournament_id, pairing_id, db)
    pairing.extra_seconds = (pairing.extra_seconds or 0) + payload.minutes * 60
    db.commit()
    db.refresh(pairing.round)
    cache_invalidate(f"public-display:{tournament_id}")
    return round_out(pairing.round, latest_result_reports(tournament_id, db))


def load_player_pairing(tournament_id: int, pairing_id: int, user: User, db: Session) -> Pairing:
    pairing = _load_pairing_of_round(tournament_id, pairing_id, db)
    if user.id not in {registration.player_id for registration in pairing.seated}:
        raise HTTPException(status_code=403, detail="Non sei seduto a questo tavolo")
    if not pairing.round.is_published:
        raise HTTPException(status_code=409, detail="Gli abbinamenti non sono ancora pubblicati")
    if pairing.result:
        raise HTTPException(status_code=409, detail="Il risultato è già definitivo")
    if not pairing.player_b_registration_id:
        raise HTTPException(status_code=409, detail="Il risultato di un bye è automatico")
    return pairing


def player_registration_id_for_pairing(pairing: Pairing, user: User) -> int:
    for registration in pairing.seated:
        if registration.player_id == user.id:
            return registration.id
    raise HTTPException(status_code=403, detail="Non sei seduto a questo tavolo")


def latest_open_report(pairing_id: int, db: Session) -> PairingResultReport | None:
    return db.scalar(
        select(PairingResultReport)
        .where(
            PairingResultReport.pairing_id == pairing_id,
            PairingResultReport.status.in_([ResultReportStatus.PENDING, ResultReportStatus.CONFLICT]),
        )
        .order_by(PairingResultReport.created_at.desc(), PairingResultReport.id.desc())
    )


def latest_result_reports(tournament_id: int, db: Session) -> dict[int, dict]:
    """Restituisce {pairing_id: dict} con i dati del report più recente.

    Usa plain dict invece di oggetti SQLAlchemy per evitare DetachedInstanceError.
    Niente cache: con più worker Gunicorn la cache in-memory è per-processo e
    l'invalidazione non si propaga, così l'avversario non vedrebbe il report
    appena inserito. È una query piccola, la leggiamo sempre fresca.
    """
    reports = db.scalars(
        select(PairingResultReport)
        .join(Pairing)
        .join(Round)
        .where(Round.tournament_id == tournament_id,
               PairingResultReport.status != ResultReportStatus.SUPERSEDED)
        .options(
            selectinload(PairingResultReport.reporter).selectinload(Registration.player),
        )
        .order_by(PairingResultReport.created_at.asc(), PairingResultReport.id.asc())
    ).all()
    # Serializza subito — prima che la sessione si chiuda
    result: dict[int, dict] = {}
    for report in reports:
        reporter_name = ""
        if report.reporter and report.reporter.player:
            reporter_name = report.reporter.player.display_name
        result[report.pairing_id] = {
            "id": report.id,
            "status": report.status,
            "match_wins_a": report.match_wins_a,
            "match_wins_b": report.match_wins_b,
            "winner_seat": report.winner_seat,
            "reporter_registration_id": report.reporter_registration_id,
            "reporter_name": reporter_name,
        }
    return result


def _load_pairing_for_staff(tournament_id: int, pairing_id: int, user: User, db: Session) -> Pairing:
    load_tournament_for_staff(tournament_id, user, db)
    pairing = db.scalar(
        select(Pairing).join(Round).where(
            Pairing.id == pairing_id, Round.tournament_id == tournament_id
        )
    )
    if not pairing:
        raise HTTPException(status_code=404, detail="Tavolo non trovato")
    return pairing


@router.patch("/{tournament_id}/pairings/{pairing_id}/assign", response_model=RoundOut)
def assign_table(
    tournament_id: int,
    pairing_id: int,
    payload: TableAssignIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RoundOut:
    """Assegna il tavolo a un judge, o lo libera con user_id nullo.

    A fine round serve sapere chi sta seguendo cosa: senza, due judge vanno
    allo stesso tavolo e un altro resta scoperto.
    """
    pairing = _load_pairing_for_staff(tournament_id, pairing_id, user, db)
    if payload.user_id is not None and not is_tournament_staff(tournament_id, payload.user_id, db):
        owner, store = db.execute(
            select(Tournament.organizer_id, Tournament.organization_id).where(Tournament.id == tournament_id)
        ).one()
        if payload.user_id != owner and not store_role(payload.user_id, store, db):
            raise HTTPException(status_code=422, detail="Il tavolo si assegna a chi è nello staff")
    pairing.assigned_judge_id = payload.user_id
    db.commit()
    cache_invalidate(f"public-display:{tournament_id}")
    return round_out(db.get(Round, pairing.round_id), latest_result_reports(tournament_id, db))


@router.patch("/{tournament_id}/pairings/{pairing_id}/status", response_model=RoundOut)
def set_table_status(
    tournament_id: int,
    pairing_id: int,
    payload: TableStatusIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RoundOut:
    """Stato manuale del tavolo. Quello deducibile — risultato presente, tempo
    extra, referto in conflitto — resta dedotto dai dati, non si scrive qui."""
    pairing = _load_pairing_for_staff(tournament_id, pairing_id, user, db)
    pairing.table_status = payload.status
    db.commit()
    return round_out(db.get(Round, pairing.round_id), latest_result_reports(tournament_id, db))


def _deck_check_out(check: DeckCheck, rounds: dict[int, int]) -> DeckCheckOut:
    player = check.registration.player if check.registration else None
    return DeckCheckOut(
        id=check.id,
        registration_id=check.registration_id,
        player_name=player.display_name if player else "",
        round_number=rounds.get(check.round_id) if check.round_id else None,
        judge_name=check.judge.display_name if check.judge else "",
        result=check.result,
        note=check.note,
        created_at=check.created_at,
    )


@router.post("/{tournament_id}/deck-checks", response_model=DeckCheckOut, status_code=201)
def create_deck_check(
    tournament_id: int,
    payload: DeckCheckIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DeckCheckOut:
    """Registra il controllo di una lista. Lo fa chiunque sia nello staff:
    il deck check è lavoro da judge, non da organizzatore."""
    tournament = load_tournament_for_staff(tournament_id, user, db)
    load_registration_for_tournament(tournament.id, payload.registration_id, db)
    latest = db.scalar(
        select(Round).where(Round.tournament_id == tournament_id).order_by(Round.number.desc())
    )
    check = DeckCheck(
        tournament_id=tournament_id,
        registration_id=payload.registration_id,
        round_id=latest.id if latest else None,
        judge_id=user.id,
        result=payload.result,
        note=payload.note.strip(),
    )
    db.add(check)
    db.commit()
    db.refresh(check)
    rounds = {r.id: r.number for r in db.scalars(
        select(Round).where(Round.tournament_id == tournament_id)).all()}
    return _deck_check_out(check, rounds)


@router.get("/{tournament_id}/deck-checks", response_model=list[DeckCheckOut])
def list_deck_checks(
    tournament_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DeckCheckOut]:
    """Storico dei controlli. Visibile a tutto lo staff: sapere che un tavolo è
    già stato controllato evita di rifarlo e di perdere tempo di round."""
    load_tournament_for_staff(tournament_id, user, db)
    checks = db.scalars(
        select(DeckCheck)
        .where(DeckCheck.tournament_id == tournament_id)
        .options(
            joinedload(DeckCheck.registration).joinedload(Registration.player),
            joinedload(DeckCheck.judge),
        )
        .order_by(DeckCheck.created_at.desc())
    ).all()
    rounds = {r.id: r.number for r in db.scalars(
        select(Round).where(Round.tournament_id == tournament_id)).all()}
    return [_deck_check_out(c, rounds) for c in checks]


@router.post("/{tournament_id}/day2", response_model=list[Day2ConversionRow])
def set_day2(
    tournament_id: int,
    payload: Day2In,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> list[Day2ConversionRow]:
    """Segna chi passa alla seconda giornata. La lista sostituisce la precedente:
    rimandare l'elenco corretto ripara un import sbagliato senza azzerare a mano."""
    tournament = load_owned_tournament(tournament_id, organizer, db)
    registrations = db.scalars(
        select(Registration).where(Registration.tournament_id == tournament.id)
    ).all()
    wanted = set(payload.registration_ids)
    unknown = wanted - {r.id for r in registrations}
    if unknown:
        raise Problem(422, "Iscrizioni non di questo torneo: {elenco}",
                      elenco=", ".join(str(n) for n in sorted(unknown)[:5]))
    for reg in registrations:
        reg.day2 = reg.id in wanted
    db.commit()
    return day2_conversion(tournament_id, db)


@router.get("/{tournament_id}/day2/conversion", response_model=list[Day2ConversionRow])
def day2_conversion_endpoint(
    tournament_id: int,
    organizer: User = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> list[Day2ConversionRow]:
    load_owned_tournament(tournament_id, organizer, db)
    return day2_conversion(tournament_id, db)


def day2_conversion(tournament_id: int, db: Session) -> list[Day2ConversionRow]:
    """Quanti di ogni archetipo hanno passato il taglio. E la domanda che si fa
    la coverage: non quanti lo giocavano, ma quanti sono arrivati."""
    registrations = db.scalars(
        select(Registration).where(Registration.tournament_id == tournament_id)
    ).all()
    agg: dict[str, dict] = {}
    for reg in registrations:
        arch = (reg.archetype or "").strip() or "Sconosciuto"
        row = agg.setdefault(arch, {"players": 0, "day2": 0})
        row["players"] += 1
        if reg.day2:
            row["day2"] += 1
    rows = [
        Day2ConversionRow(
            archetype=arch,
            players=v["players"],
            day2=v["day2"],
            conversion=round(v["day2"] / v["players"] * 100, 1) if v["players"] else 0.0,
        )
        for arch, v in agg.items()
    ]
    rows.sort(key=lambda r: (-r.conversion, -r.players))
    return rows


@router.patch("/{tournament_id}/rounds/{round_id}/format", response_model=RoundOut)
def set_round_format(
    tournament_id: int,
    round_id: int,
    payload: RoundFormatIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RoundOut:
    """Formato del segmento: draft ai primi turni, constructed dopo. Nullo
    significa "il formato del torneo", che resta il caso normale."""
    tournament, _ = load_tournament_for_head_judge(tournament_id, user, db)
    rnd = db.get(Round, round_id)
    if not rnd or rnd.tournament_id != tournament.id:
        raise HTTPException(status_code=404, detail="Turno non trovato")
    rnd.format = (payload.format or "").strip() or None
    db.commit()
    db.refresh(rnd)
    return round_out(rnd, latest_result_reports(tournament_id, db))


@router.post("/{tournament_id}/pairings/{pairing_id}/tardiness", response_model=RoundOut)
def penalize_tardiness(
    tournament_id: int,
    pairing_id: int,
    payload: TardinessIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RoundOut:
    """Chi non si presenta al tavolo, o arriva tardi. Con la sconfitta a
    tavolino l'avversario vince con il punteggio pieno del formato; con il game
    loss la partita si gioca e la penalità resta scritta. In tre o in quattro esce
    solo lui, e gli altri giocano. Chi non si è
    presentato si può anche ritirare dal torneo, così non viene più abbinato."""

    tournament = load_tournament_for_staff(tournament_id, user, db)
    pairing = db.scalar(
        select(Pairing).join(Round)
        .where(Pairing.id == pairing_id, Round.tournament_id == tournament_id)
        .with_for_update(of=Pairing)
        .options(selectinload(Pairing.round).selectinload(Round.pairings))
    )
    if not pairing:
        raise HTTPException(status_code=404, detail="Tavolo non trovato")
    if not pairing.player_b_registration_id:
        raise HTTPException(status_code=409, detail="Un bye non ha avversario")
    if payload.registration_id not in pairing.seated_ids:
        raise HTTPException(status_code=422, detail="Il giocatore non è a questo tavolo")
    if payload.penalty == "match_loss" and pairing.result:
        raise HTTPException(status_code=409, detail="Il tavolo ha già un risultato: correggi quello")
    registration = load_registration_for_tournament(tournament_id, payload.registration_id, db)
    number = pairing.round.number
    note = payload.note.strip() or (f"Non presentato al turno {number}" if payload.penalty == "match_loss"
                                    else f"In ritardo al turno {number}")
    db.add(Penalty(tournament_id=tournament.id, registration_id=registration.id, judge_id=user.id,
                   round_id=pairing.round_id, kind=payload.penalty, note=note, is_private=True))
    if payload.drop:
        registration.dropped = True
    write_audit(db, tournament.id, user.id, f"tardiness_{payload.penalty}",
                 f"{registration.player.display_name}, turno {number}: {note}" + (" (ritirato)" if payload.drop else ""))
    if payload.penalty == "match_loss" and not pairing.is_multiplayer:
        # Il punteggio pieno: 1-0 al meglio di 1 in svizzera, altrimenti 2-0.
        full = 1 if pairing.round.phase == "swiss" and tournament.best_of == 1 else 2
        late_is_a = registration.id == pairing.player_a_registration_id
        apply_pairing_result(tournament_id, pairing, PairingResultIn(
            match_wins_a=0 if late_is_a else full, match_wins_b=full if late_is_a else 0,
        ), db)
    else:
        if payload.penalty == "match_loss":
            lose_seat(pairing, registration.id, db)
        db.commit()
    db.refresh(pairing.round)
    for key in ("standings", "result-reports", "my-pairings", "registrations", "public-display"):
        cache_invalidate(f"{key}:{tournament_id}")
    return round_out(pairing.round)


@router.delete("/{tournament_id}/pairings/{pairing_id}/lost-seats/{registration_id}", response_model=RoundOut)
def withdraw_match_loss(
    tournament_id: int,
    pairing_id: int,
    registration_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RoundOut:
    """Una sconfitta a tavolino data per sbaglio, a un tavolo da tre o da quattro: il
    giocatore torna in partita. Se era stato anche ritirato, lo rimette in gara
    «Reintegra» fra i Giocatori. La penalità resta fra le note, chi l'ha tolta nel registro."""
    tournament = load_tournament_for_staff(tournament_id, user, db)
    ensure_tournament_live(tournament)
    pairing = db.scalar(
        select(Pairing).join(Round)
        .where(Pairing.id == pairing_id, Round.tournament_id == tournament_id)
        .with_for_update(of=Pairing)
        .options(*with_players(selectinload(Pairing.round).selectinload(Round.pairings)))
    )
    if not pairing:
        raise HTTPException(status_code=404, detail="Tavolo non trovato")
    if registration_id not in pairing.lost_ids:
        raise HTTPException(status_code=409, detail="A questo tavolo non ha una sconfitta a tavolino")
    before, old = pairing.outcomes, _score(pairing)
    if len(pairing.seated_ids) - len(pairing.lost_seats) == 1:   # aveva vinto l'unico rimasto
        pairing.result, pairing.winner_seat = "", None
    pairing.lost_seats = pairing.lost_seats.replace(str(pairing.seated_ids.index(registration_id) + 1), "")
    _mark_outdated_round(pairing, before, old, db)
    registration = next(r for r in pairing.seated if r.id == registration_id)
    write_audit(db, tournament.id, user.id, "match_loss_withdrawn",
                f"{registration.player.display_name}, tavolo {pairing.table_number}, turno {pairing.round.number}")
    db.commit()
    db.refresh(pairing.round)
    _invalidate_round_caches(tournament_id)
    return round_out(pairing.round)
