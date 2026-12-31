"""
pairings.py — Il motore del torneo: abbinamenti, turni, risultati e classifica.

Svizzera e tabellone a eliminazione, tavoli, bye, squadre e pod, punteggi e
spareggi. Qui non si risponde a nessuna richiesta: si calcola soltanto. I conti
puri stanno a parte: le coppie in swiss.py, il tabellone in bracket.py, la
classifica in standings.py.
"""
import math
import random
from collections import Counter
from datetime import UTC, datetime
from itertools import combinations

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from backend.app.core.problems import Problem
from backend.app.games import ALLOWED_SCORES, get_game
from backend.app.models import (
    DecklistStatus,
    Pairing,
    PairingResultReport,
    Registration,
    ResultReportStatus,
    Round,
    Team,
    Tournament,
    TournamentStatus,
    TournamentStructure,
)
from backend.app.schemas import (
    ManualPairingIn,
    PairingOut,
    PairingResultIn,
    RoundOut,
    StandingOut,
)
from backend.app.services.bracket import bracket_rounds, players_of
from backend.app.services.payments import is_settled
from backend.app.services.standings import (
    Match as StandingMatch,
)
from backend.app.services.standings import (
    Player as StandingPlayer,
)
from backend.app.services.standings import (
    TeamMatch,
    compute_standings,
    compute_team_standings,
    rank_by_bracket,
)
from backend.app.services.swiss import swiss_pairs

BRACKET_PHASES = ("elimination", "topcut")

NO_ROUNDS = "Evento di sola iscrizione: non ci sono turni. Quando è finito, chiudilo."


def draw(tournament: Tournament, *parts: int) -> random.Random:
    """Un sorteggio riproducibile, che da fuori non si può rifare.

    Al primo turno non c'è una classifica e l'ordine è arbitrario: va bene
    qualunque, purché si possa rifare. Con random.shuffle globale la stessa
    situazione dava abbinamenti diversi a ogni chiamata — impossibile da
    verificare, e la suite falliva a caso su un test diverso ogni volta.
    Seminando dal torneo (e da cosa c'è già) l'esito resta arbitrario ma
    ricostruibile dal sito. Il seme di partenza è `draw_seed`, segreto: con i
    soli numeri del torneo, che sono pubblici come questo codice, il primo turno
    si calcolava prima di avviarlo. I tornei di prima non ce l'hanno, e il loro
    sorteggio resta quello che era.
    """
    seme = 0
    for parte in (tournament.draw_seed or 0, tournament.id, *parts):
        seme = seme * 1_000_003 + int(parte)
    return random.Random(seme)


def with_players(path=None) -> list:
    """Le opzioni per caricare un tavolo, o i tavoli in fondo a `path`, con chi ci gioca."""
    return [(path.selectinload(seat) if path else selectinload(seat)).selectinload(Registration.player)
            for seat in (Pairing.player_a, Pairing.player_b, Pairing.player_c, Pairing.player_d)]


def _has_valid_deck(registration: Registration) -> bool:
    return bool(registration.decklist and registration.decklist.status == DecklistStatus.VALID)


def _already_seated(tournament: Tournament, db: Session) -> set[int]:
    """Le iscrizioni che hanno già avuto un tavolo in questo torneo."""
    rows = db.execute(
        select(*Pairing.seat_columns())
        .join(Round).where(Round.tournament_id == tournament.id)
    ).all()
    return {rid for row in rows for rid in row if rid}


def eligible_registrations(
    tournament: Tournament, db: Session, seated: set[int] | None = None,
) -> list[Registration]:
    """Chi gioca il prossimo turno.

    Pagamento, check-in e lista si guardano per entrare in torneo, non a ogni
    turno: una lista ricaricata con un errore, o un rimborso chiesto a torneo
    iniziato, facevano sparire il giocatore dai turni dopo, senza che nessuno lo
    sapesse. Dai tavoli si toglie chi si ritira, e quello si vede.

    `seated` è per chi rifà un turno: lì i tavoli di prima sono già cancellati.
    """
    registrations = db.scalars(
        select(Registration)
        .where(Registration.tournament_id == tournament.id)
        .options(
            selectinload(Registration.player),
            selectinload(Registration.decklists),
            selectinload(Registration.payment),
            selectinload(Registration.discount_code),
        )
        # Sempre nello stesso ordine: i sorteggi partono da qui, e l'anteprima di
        # un turno deve essere il turno che poi si crea.
        .order_by(Registration.id)
    ).all()
    seated = _already_seated(tournament, db) | (seated or set())
    return [
        registration
        for registration in registrations
        if not registration.dropped
        and not registration.waitlisted
        and (
            registration.id in seated
            or (is_settled(registration, tournament)
                and (not tournament.check_in_required or registration.checked_in)
                and (not tournament.decklist_required or _has_valid_deck(registration)))
        )
    ]


def missing_to_play(tournament: Tournament, db: Session) -> dict[str, list[str]]:
    """Chi resterebbe fuori avviando adesso: il motivo, e i nomi."""
    registrations = db.scalars(
        select(Registration)
        .where(Registration.tournament_id == tournament.id)
        .options(
            selectinload(Registration.player),
            selectinload(Registration.decklists),
            selectinload(Registration.payment),
            selectinload(Registration.discount_code),
        )
    ).all()
    seated = _already_seated(tournament, db)
    mancanze: dict[str, list[str]] = {}

    def segna(motivo: str, registration: Registration) -> None:
        nome = registration.player.display_name if registration.player else f"#{registration.id}"
        mancanze.setdefault(motivo, []).append(nome)

    for registration in registrations:
        if registration.dropped:
            continue                      # si è ritirato: non è una cosa da sistemare
        if registration.id in seated:
            continue                      # sta già giocando
        if registration.waitlisted:
            segna("in lista d'attesa", registration)
        elif not is_settled(registration, tournament):
            segna("non ha pagato", registration)
        elif tournament.check_in_required and not registration.checked_in:
            segna("non ha fatto il check-in", registration)
        elif tournament.decklist_required and not _has_valid_deck(registration):
            segna("senza lista valida", registration)
    return {motivo: sorted(nomi) for motivo, nomi in sorted(mancanze.items())}


def why_not_eligible(tournament: Tournament, db: Session) -> str:
    """Perché non si parte, nome per nome.

    "Servono almeno due giocatori idonei" non diceva né cosa manca né a chi, e
    chi sta al banco con la fila davanti deve saperlo subito.
    """
    mancanze = missing_to_play(tournament, db)
    if not mancanze:
        return "Servono almeno due giocatori idonei: iscrivine altri."
    pezzi = [f"{motivo}: {', '.join(nomi)}" for motivo, nomi in mancanze.items()]
    return "Servono almeno due giocatori idonei — " + "; ".join(pezzi) + "."


# Un tavolo del turno: numero, giocatore A, giocatore B (None = bye).
Seat = tuple[int, Registration, Registration | None]


def plan_round(
    tournament: Tournament, db: Session, seated: set[int] | None = None,
) -> tuple[str, list[Seat]]:
    """La fase e i tavoli del prossimo turno, senza salvare niente."""
    if tournament.structure == TournamentStructure.REGISTRATION_ONLY:
        raise HTTPException(status_code=409, detail=NO_ROUNDS)
    eligible = eligible_registrations(tournament, db, seated)
    if len(eligible) < 2:
        raise HTTPException(status_code=409, detail="Servono almeno due giocatori idonei")

    current_round_number = len(tournament.rounds) + 1
    phase = next_phase(tournament, len(tournament.rounds), swiss_field_size(tournament, eligible))
    # Chi ha bye assegnati salta i primi turni della svizzera: li vince senza giocare.
    with_bye = [r for r in eligible if phase == "swiss" and (r.byes or 0) >= current_round_number]
    playing = [r for r in eligible if r not in with_bye]
    # A squadre si abbinano le squadre; ogni incontro sono i match posto contro
    # posto (A contro A, B contro B…), su tavoli vicini. Con la squadra in bye
    # ogni suo giocatore ha il bye. I bye assegnati ai singoli qui non valgono.
    if (tournament.team_size or 1) > 1:
        with_bye = []
        groups = team_round_groups(tournament, eligible, db)
    # In svizzera con i pod di draft ogni pod gioca per conto suo: al primo turno
    # contro chi siede di fronte, poi svizzera dentro il pod.
    elif phase == "swiss" and playing and all(r.pod for r in playing):
        groups = [pair for pod in sorted({r.pod for r in playing})
                  for pair in pod_pairs(tournament, [r for r in playing if r.pod == pod], db)]
    elif phase == "swiss":
        groups = swiss_round(tournament, playing, db)
    else:
        groups = bracket_round(tournament, playing, phase, db)

    # Chi ha il bye non occupa un tavolo: gli altri si siedono dal primo in poi.
    groups = sorted(groups, key=lambda group: len(group) < 2)
    matches = [(group[0], group[1] if len(group) > 1 else None) for group in groups]
    seats: list[Seat] = [(table, a, b) for (a, b), table in zip(matches, assign_tables(matches), strict=True)]
    first_free = max([table for table, _, _ in seats], default=0) + 1
    seats += [(table, registration, None) for table, registration in enumerate(with_bye, start=first_free)]
    return phase, seats


def bracket_is_over(phase: str, seats: list[Seat]) -> bool:
    """Nel tabellone è rimasto un giocatore solo: non c'è un altro turno."""
    return phase in BRACKET_PHASES and sum(1 + (b is not None) for _, _, b in seats) < 2


def create_round_for_tournament(
    tournament: Tournament, db: Session, seated: set[int] | None = None,
) -> RoundOut:
    phase, seats = plan_round(tournament, db, seated)
    if bracket_is_over(phase, seats):
        tournament.status = TournamentStatus.COMPLETED
        db.add(tournament)
        db.commit()
        raise HTTPException(status_code=409, detail="Il tabellone è completo")
    return save_round(tournament, phase, seats, db)


def save_round(tournament: Tournament, phase: str, seats: list[Seat], db: Session) -> RoundOut:
    # Il turno nuovo si fa a tavoli finiti: il tempo di quelli prima si ferma.
    for earlier in tournament.rounds:
        earlier.ends_at = None
    round_obj = Round(
        tournament_id=tournament.id,
        number=len(tournament.rounds) + 1,
        # Online-first: il round è subito pubblicato così i giocatori possono
        # inserire i propri risultati. `pairings_public` controlla separatamente
        # la visibilità sul display pubblico/TV, non la possibilità di refertare.
        phase=phase,
        is_published=True,
        # Il timer NON parte automaticamente: l'organizzatore lo avvia a mano
        # ("Avvia timer" in Regia). Finché ends_at è None il timer è fermo.
        starts_at=None,
        ends_at=None,
    )
    db.add(round_obj)
    db.flush()
    db.add_all([new_pairing(round_obj.id, table, a, b) for table, a, b in seats])
    db.commit()
    db.refresh(round_obj)
    return round_out(round_obj)


def new_pairing(round_id: int, table: int, a: Registration, b: Registration | None) -> Pairing:
    """Un tavolo nuovo. Un bye è già vinto 2-0."""
    return Pairing(
        round_id=round_id,
        table_number=table,
        player_a_registration_id=a.id,
        player_b_registration_id=b.id if b else None,
        result="A" if not b else "",
        match_wins_a=2 if not b else 0,
        match_wins_b=0,
    )


def seats_by_hand(payload: list[ManualPairingIn], players: list[Registration]) -> list[Seat]:
    """I tavoli scritti a mano: ogni giocatore del turno una volta sola, e un
    numero di tavolo per ciascuno."""
    by_id = {registration.id: registration for registration in players}
    tables = [item.table_number for item in payload]
    if len(set(tables)) != len(tables):
        raise HTTPException(status_code=422, detail="Due tavoli hanno lo stesso numero")
    seated = [rid for item in payload
              for rid in (item.player_a_registration_id, item.player_b_registration_id) if rid is not None]
    if len(set(seated)) != len(seated):
        raise HTTPException(status_code=422, detail="Un giocatore sta in due tavoli")
    if any(rid not in by_id for rid in seated):
        raise HTTPException(status_code=422, detail="Un giocatore non fa parte di questo turno: riapri gli abbinamenti")
    missing = [r.player.display_name for r in players if r.id not in set(seated)]
    if missing:
        raise Problem(422, "Mancano dal turno: {nomi}", nomi=", ".join(missing))
    return [(item.table_number, by_id[item.player_a_registration_id],
             by_id[item.player_b_registration_id] if item.player_b_registration_id is not None else None)
            for item in payload]


def next_phase(tournament: Tournament, completed_rounds: int, player_count: int) -> str:
    if tournament.structure == TournamentStructure.SINGLE_ELIMINATION:
        return "elimination"
    if tournament.structure == TournamentStructure.SWISS_TOPCUT:
        swiss_rounds = tournament.swiss_rounds or default_swiss_rounds(player_count)
        return "topcut" if completed_rounds >= swiss_rounds else "swiss"
    return "swiss"


def swiss_round(tournament: Tournament, players: list[Registration], db: Session) -> list[list[Registration]]:
    """Un turno svizzero, come gruppi da due (un match) o da uno (il bye): il
    primo a caso, poi contro chi ha gli stessi punti (swiss.py)."""
    if not tournament.rounds:
        shuffled = players[:]
        draw(tournament, len(shuffled)).shuffle(shuffled)
        return [shuffled[i:i + 2] for i in range(0, len(shuffled), 2)]

    by_id = {registration.id: registration for registration in players}
    table = [row for row in calculate_standings(tournament.id, db) if row.registration_id in by_id]
    pairs = swiss_pairs(
        [row.registration_id for row in table],
        {row.registration_id: row.points for row in table},
        previous_opponents(tournament.id, db),
        players_with_bye(tournament.id, db),
        draw(tournament, len(tournament.rounds), len(players)),
    )
    return [[by_id[rid] for rid in pair if rid is not None] for pair in pairs]


def bracket_seeds(tournament: Tournament, players: list[Registration], phase: str, db: Session) -> list[int]:
    """Le teste di serie, dalla prima: in Top cut la classifica della svizzera,
    nell'eliminazione diretta un sorteggio."""
    if phase == "topcut":
        ids = {registration.id for registration in players}
        return [row.registration_id for row in calculate_standings(tournament.id, db, final=False)
                if row.registration_id in ids]
    seeds = sorted(registration.id for registration in players)
    draw(tournament, len(seeds)).shuffle(seeds)
    return seeds


def bracket_round(
    tournament: Tournament, eligible: list[Registration], phase: str, db: Session,
    before: int | None = None,
) -> list[list[Registration]]:
    """Il prossimo turno del tabellone, incontro per incontro (bracket.py). Con
    `before` è il turno con quel numero, come se non ci fosse ancora."""
    played = [r for r in load_bracket(tournament.id, db, phase) if before is None or r.number < before]
    if not played:
        seeds = bracket_seeds(tournament, eligible, phase, db)
        # Prima si toglie chi si è ritirato, poi si taglia: il posto libero nella
        # Top passa al successivo.
        if phase == "topcut":
            seeds = seeds[:tournament.top_cut_size]
        _, matches = bracket_rounds([], seeds)
        by_id = {registration.id: registration for registration in eligible}
    else:
        if any(not p.result and p.player_b_registration_id for p in played[-1].pairings):
            raise HTTPException(status_code=409, detail="Prima completa i risultati del tabellone")
        by_id = {r.id: r for p in played[0].pairings for r in p.seated}
        seeds = bracket_seeds(tournament, list(by_id.values()), phase, db)
        _, matches = bracket_rounds([round_obj.pairings for round_obj in played], seeds)
    return [[by_id[rid] for rid in match] for match in matches]


def bracket_matches_results(tournament: Tournament, round_obj: Round, db: Session) -> bool:
    """Se questo turno del tabellone ha gli incontri che verrebbero dai risultati di adesso."""
    seated = {r.id: r for p in round_obj.pairings for r in p.seated}
    # Chi è nel turno conta anche se poi si è ritirato: quando si è abbinato c'era.
    players = {r.id: r for r in eligible_registrations(tournament, db)} | seated
    expected = bracket_round(tournament, list(players.values()), round_obj.phase, db, before=round_obj.number)
    return ({frozenset(r.id for r in match) for match in expected}
            == {frozenset(players_of(p)) for p in round_obj.pairings})


def load_bracket(tournament_id: int, db: Session, *phases: str) -> list[Round]:
    """I turni del tabellone, dal primo."""
    return list(db.scalars(
        select(Round)
        .where(Round.tournament_id == tournament_id, Round.phase.in_(phases or BRACKET_PHASES))
        .options(
            *with_players(selectinload(Round.pairings)),
        )
        .order_by(Round.number)
    ))


def bracket_in_order(tournament: Tournament, db: Session) -> list[tuple[Round, list[Pairing]]]:
    """I turni del tabellone con gli incontri dall'alto in basso, per mostrarlo."""
    played = load_bracket(tournament.id, db)
    if not played:
        return []
    players = [r for p in played[0].pairings for r in p.seated]
    seeds = bracket_seeds(tournament, players, played[0].phase, db)
    ordered, _ = bracket_rounds([round_obj.pairings for round_obj in played], seeds)
    return list(zip(played, ordered, strict=True))


def complete_teams(tournament: Tournament, eligible: list[Registration], db: Session) -> list[tuple[Team, list[Registration]]]:
    """Le squadre che possono giocare: tutti i posti occupati da giocatori pronti."""
    ready = {r.id: r for r in eligible}
    out = []
    for team in db.scalars(select(Team).where(Team.tournament_id == tournament.id).order_by(Team.id)):
        members = sorted((r for r in ready.values() if r.team_id == team.id), key=lambda r: r.team_seat or 0)
        if len(members) == tournament.team_size and [m.team_seat for m in members] == list(range(1, tournament.team_size + 1)):
            out.append((team, members))
    return out


def team_matches(tournament_id: int, db: Session) -> list:
    """Gli incontri fra squadre giocati finora, ricostruiti dai match individuali."""

    team_of = dict(db.execute(
        select(Registration.id, Registration.team_id).where(Registration.tournament_id == tournament_id)
    ).all())
    grouped: dict[tuple, TeamMatch] = {}
    for rnd in db.scalars(select(Round).where(Round.tournament_id == tournament_id).options(selectinload(Round.pairings))):
        for p in rnd.pairings:
            ta = team_of.get(p.player_a_registration_id)
            tb = team_of.get(p.player_b_registration_id) if p.player_b_registration_id else None
            if ta is None:
                continue
            if tb is None:
                grouped.setdefault((rnd.id, ta, None), TeamMatch(a=ta, b=None))
                continue
            key = (rnd.id, *sorted((ta, tb)))
            match = grouped.setdefault(key, TeamMatch(a=key[1], b=key[2]))
            winner = {"A": ta, "B": tb}.get(p.result)
            if not p.result:
                match.complete = False
            if winner == match.a:
                match.seats_a += 1
            elif winner == match.b:
                match.seats_b += 1
    return list(grouped.values())


def team_round_groups(tournament: Tournament, eligible: list[Registration], db: Session) -> list[list[Registration]]:
    """Gli abbinamenti di un turno a squadre, come gruppi da due (un match) o
    da uno (un bye). Primo turno a caso, poi svizzera sulla classifica a squadre."""

    teams = complete_teams(tournament, eligible, db)
    if len(teams) < 2:
        raise HTTPException(status_code=409, detail="Servono almeno due squadre complete")
    by_id = {team.id: (team, members) for team, members in teams}
    played = team_matches(tournament.id, db)
    if not tournament.rounds:
        ordered = [team for team, _ in teams]
        draw(tournament, len(ordered)).shuffle(ordered)
    else:
        table = compute_team_standings({t.id: t.name for t, _ in teams}, played)
        pairs = swiss_pairs(
            [row["team_id"] for row in table],
            {row["team_id"]: row["points"] for row in table},
            Counter(frozenset((m.a, m.b)) for m in played if m.b is not None),
            {m.a for m in played if m.b is None},
            draw(tournament, len(tournament.rounds), len(table)),
        )
        ordered = [by_id[tid][0] for pair in pairs for tid in pair if tid is not None]
    groups: list[list[Registration]] = []
    for i in range(0, len(ordered), 2):
        home = by_id[ordered[i].id][1]
        away = by_id[ordered[i + 1].id][1] if i + 1 < len(ordered) else None
        if away is None:
            groups += [[member] for member in home]
        else:
            groups += [[a, b] for a, b in zip(home, away, strict=True)]
    return groups


def assign_tables(matches: list[tuple[Registration, Registration | None]]) -> list[int]:
    """I numeri di tavolo: chi ha un tavolo fisso gioca lì (se due lo chiedono,
    vince il primo), gli altri riempiono i numeri liberi in ordine."""
    fixed: dict[int, int] = {}
    for index, (a, b) in enumerate(matches):
        wanted = a.fixed_table or (b.fixed_table if b else None)
        if wanted and wanted not in fixed.values():
            fixed[index] = wanted
    used = set(fixed.values())
    tables, next_free = [], 1
    for index in range(len(matches)):
        if index in fixed:
            tables.append(fixed[index])
            continue
        while next_free in used:
            next_free += 1
        tables.append(next_free)
        used.add(next_free)
    return tables


def pod_pairs(tournament: Tournament, members: list[Registration], db: Session) -> list[list[Registration]]:
    """Gli incontri dentro un pod. Al primo turno si gioca contro chi siede di
    fronte (posto 1 contro 5, 2 contro 6 in un pod da 8); con un pod dispari resta
    senza avversario l'ultimo della prima metà. Poi svizzera."""
    if tournament.rounds:
        return swiss_round(tournament, members, db)
    seated = sorted(members, key=lambda r: r.pod_seat or 0)
    half = (len(seated) + 1) // 2
    return [[seated[i], *seated[i + half:i + half + 1]] for i in range(half)]


def players_with_bye(tournament_id: int, db: Session) -> set[int]:
    """Chi ha già avuto un bye, naturale o assegnato."""
    return set(db.scalars(
        select(Pairing.player_a_registration_id).join(Round)
        .where(Round.tournament_id == tournament_id, Pairing.player_b_registration_id.is_(None))
    ).all())


def previous_opponents(tournament_id: int, db: Session) -> Counter[frozenset]:
    """Quante volte ogni coppia si è già incontrata."""
    tables = db.execute(
        select(*Pairing.seat_columns()).join(Round)
        .where(Round.tournament_id == tournament_id, Pairing.player_b_registration_id.is_not(None))
    )
    return Counter(frozenset(pair) for table in tables for pair in combinations(filter(None, table), 2))


def ensure_latest_round_has_results(tournament_id: int, db: Session) -> None:
    latest_round = db.scalar(
        select(Round)
        .where(Round.tournament_id == tournament_id)
        .options(selectinload(Round.pairings))
        .order_by(Round.number.desc())
    )
    if latest_round and any(
        not pairing.result and pairing.player_b_registration_id for pairing in latest_round.pairings
    ):
        raise HTTPException(status_code=409, detail="Prima completa i risultati del turno")


def decklists_locked(tournament: Tournament) -> bool:
    """Delega al modello: la regola vive accanto ai campi che la determinano."""
    return tournament.decklist_locked


def close_open_reports(pairing_id: int, db: Session) -> None:
    """Le proposte di risultato ancora aperte su un tavolo non valgono più: ne è
    arrivata una nuova, o il risultato c'è. Una rimasta aperta si poteva
    confermare dopo, e scriveva il punteggio vecchio sopra quello giusto."""
    for report in db.scalars(select(PairingResultReport).where(
        PairingResultReport.pairing_id == pairing_id,
        PairingResultReport.status.in_([ResultReportStatus.PENDING, ResultReportStatus.CONFLICT]),
    )):
        report.status = ResultReportStatus.SUPERSEDED
        report.resolved_at = datetime.now(UTC)


def apply_pairing_result(
    tournament_id: int,
    pairing: Pairing,
    payload: PairingResultIn,
    db: Session,
    confirmed: PairingResultReport | None = None,
) -> None:
    """Il risultato definitivo di un tavolo. `confirmed` è la proposta accettata,
    se veniva da lì: le altre ancora aperte su quel tavolo si chiudono."""
    latest_round_number = db.scalar(
        select(func.max(Round.number)).where(Round.tournament_id == tournament_id)
    )
    if latest_round_number and pairing.round.number < latest_round_number:
        raise HTTPException(status_code=409, detail="Risultato bloccato: c'è già un turno successivo")
    if not pairing.player_b_registration_id:
        raise HTTPException(status_code=409, detail="Il risultato di un bye è automatico")
    ensure_allowed_score(payload, pairing, db)
    pairing.match_wins_a = payload.match_wins_a
    pairing.match_wins_b = payload.match_wins_b
    pairing.draws = payload.draws
    if payload.match_wins_a > payload.match_wins_b:
        pairing.result = "A"
    elif payload.match_wins_b > payload.match_wins_a:
        pairing.result = "B"
    else:
        pairing.result = "D"
    close_open_reports(pairing.id, db)
    if confirmed:
        confirmed.status = ResultReportStatus.CONFIRMED
    db.commit()


def ensure_allowed_score(payload: PairingResultIn, pairing: Pairing, db: Session) -> None:
    """Il punteggio deve essere possibile nel formato del match: al meglio di 1, 2
    o 3 in svizzera; nei playoff sempre al meglio di 3 e senza patta."""
    phase, best_of = db.execute(
        select(Round.phase, Tournament.best_of)
        .join(Tournament, Tournament.id == Round.tournament_id)
        .where(Round.id == pairing.round_id)
    ).one()
    if phase != "swiss":
        allowed = {score for score in ALLOWED_SCORES[3] if score[0] != score[1]}
    else:
        allowed = ALLOWED_SCORES.get(best_of or 3, ALLOWED_SCORES[3])
    if (payload.match_wins_a, payload.match_wins_b) not in allowed:
        raise HTTPException(status_code=422, detail="Risultato non ammesso")


def default_swiss_rounds(player_count: int) -> int:
    """Numero di turni svizzeri = ceil(log2(iscritti)).
    Es: 8→3, 16→4, 32→5, 64→6 (standard MTG). Minimo 1."""
    return max(1, math.ceil(math.log2(max(2, player_count))))


def swiss_field_size(tournament: Tournament, eligible: list[Registration]) -> int:
    """Quanti giocatori ha avuto il torneo: chi gioca adesso e chi ha già giocato
    un turno. Un ritirato conta ancora, o i turni previsti calerebbero a torneo
    iniziato (da 9 a 8 giocatori spariva il quarto)."""
    seated = {rid for round_obj in tournament.rounds for p in round_obj.pairings
              for rid in p.seated_ids}
    return len(seated | {registration.id for registration in eligible})


def planned_swiss_rounds(tournament: Tournament, field_size: int) -> int:
    """Turni svizzeri previsti per il torneo: override manuale se impostato,
    altrimenti calcolo automatico ceil(log2(iscritti))."""
    return tournament.swiss_rounds or default_swiss_rounds(field_size)


def calculate_standings(tournament_id: int, db: Session, final: bool = True) -> list[StandingOut]:
    """La classifica del torneo, con gli spareggi del suo gioco (services/standings.py).

    Punti e spareggi sono quelli della svizzera; con un tabellone (Top cut o
    eliminazione diretta) il piazzamento lo decide il tabellone. Sommando tutto,
    chi perdeva la finale poteva risultare primo (03/12/2026). Vittorie e sconfitte
    contano invece tutte le partite. Con `final=False` si ferma alla svizzera: è
    l'ordine delle teste di serie.
    """
    tournament = db.get(Tournament, tournament_id)
    registrations = db.scalars(
        select(Registration)
        .where(Registration.tournament_id == tournament_id)
        .options(selectinload(Registration.player))
        # A pari merito resta davanti chi si è iscritto prima, sempre.
        .order_by(Registration.id)
    ).all()
    pairings = db.execute(
        select(Pairing, Round.phase, Round.number).join(Round)
        .where(Round.tournament_id == tournament_id).order_by(Round.number, Pairing.id)
    ).all()
    swiss = [p for p, phase, _ in pairings if phase not in BRACKET_PHASES]
    bracket: dict[int, list[tuple]] = {}
    for p, phase, number in pairings:
        if phase in BRACKET_PHASES:
            bracket.setdefault(number, []).append((p.player_a_registration_id, p.player_b_registration_id, p.result))
    system = get_game(tournament.game if tournament else None).tiebreakers
    # In classifica sta chi ha giocato, e a torneo aperto chi può ancora giocare: chi
    # aspetta in lista o ha annullato no. Finiva in fondo anche al report ufficiale.
    # Chiuso senza un turno (si è giocato altrove) la classifica è vuota: il "primo"
    # sarebbe chi si è iscritto per primo.
    seated = {rid for p, _, _ in pairings for rid in p.seated_ids}
    finished = tournament is not None and tournament.status == TournamentStatus.COMPLETED
    players = [
        StandingPlayer(r.id, r.player.display_name, dropped=r.dropped) for r in registrations
        if r.id in seated or not (finished or r.waitlisted or r.dropped)
    ]
    total_rounds = len({number for _, phase, number in pairings if phase == "swiss"})

    def table(counted: list[Pairing]) -> list[dict]:
        return compute_standings(
            players,
            [StandingMatch(p.player_a_registration_id, p.player_b_registration_id, p.result,
                           p.match_wins_a, p.match_wins_b, p.draws) for p in counted],
            system=system, total_rounds=total_rounds,
        )

    everything = [p for p, _, _ in pairings]
    rows = table(swiss or everything)     # eliminazione diretta: non c'è svizzera
    if final and bracket:
        records = {row["registration_id"]: row["record"] for row in table(everything)}
        rows = [{**row, "record": records[row["registration_id"]]}
                for row in rank_by_bracket(rows, [bracket[number] for number in sorted(bracket)])]
    return [StandingOut(**row) for row in rows]


def round_out(
    round_obj: Round,
    report_map: dict[int, dict] | None = None,
    pairings: list[Pairing] | None = None,
) -> RoundOut:
    """Costruisce RoundOut da un Round SQLAlchemy.

    report_map deve essere dict[pairing_id, dict] (plain dict, non oggetti SQLAlchemy)
    per evitare DetachedInstanceError quando il risultato viene servito dalla cache.
    pairings, se fornito, sostituisce round_obj.pairings senza mutare la relazione ORM
    (assegnare round_obj.pairings dissocerebbe gli altri pairing dal round).
    """
    report_map = report_map or {}
    pairing_list = pairings if pairings is not None else round_obj.pairings
    return RoundOut(
        id=round_obj.id,
        tournament_id=round_obj.tournament_id,
        number=round_obj.number,
        phase=round_obj.phase,
        format=round_obj.format,
        is_published=round_obj.is_published,
        starts_at=round_obj.starts_at,
        ends_at=round_obj.ends_at,
        outdated=round_obj.outdated,
        pairings=[
            PairingOut(
                id=pairing.id,
                table_number=pairing.table_number,
                player_a=pairing.player_a.player.display_name,
                player_a_registration_id=pairing.player_a_registration_id,
                player_b=pairing.player_b.player.display_name if pairing.player_b else None,
                player_b_registration_id=pairing.player_b_registration_id,
                result=pairing.result,
                match_wins_a=pairing.match_wins_a,
                match_wins_b=pairing.match_wins_b,
                draws=pairing.draws,
                extra_seconds=pairing.extra_seconds,
                assigned_judge_id=pairing.assigned_judge_id,
                assigned_judge_name=(
                    pairing.assigned_judge.display_name if pairing.assigned_judge else ""
                ),
                table_status=pairing.table_status or "playing",
                report_id=report_map[pairing.id]["id"] if pairing.id in report_map else None,
                report_status=report_map[pairing.id]["status"] if pairing.id in report_map else "",
                report_score=(
                    f"{report_map[pairing.id]['match_wins_a']}-{report_map[pairing.id]['match_wins_b']}"
                    if pairing.id in report_map
                    else ""
                ),
                report_reporter_registration_id=(
                    report_map[pairing.id]["reporter_registration_id"] if pairing.id in report_map else None
                ),
                report_reporter_name=(
                    report_map[pairing.id]["reporter_name"] if pairing.id in report_map else ""
                ),
            )
            for pairing in sorted(pairing_list, key=lambda item: item.table_number)
        ],
    )
