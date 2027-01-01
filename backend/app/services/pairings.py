"""
pairings.py — Il motore del torneo: abbinamenti, turni, risultati e classifica.

Svizzera e tabellone a eliminazione, tavoli, bye, squadre e pod, punteggi e
spareggi. Qui non si risponde a nessuna richiesta: si calcola soltanto. I conti
puri stanno a parte: le coppie in swiss.py, il tabellone in bracket.py, la
classifica in standings.py, i tavoli da quattro in multiplayer.py.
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
    SeatOut,
    StandingOut,
)
from backend.app.services import multiplayer, round_robin
from backend.app.services.bracket import bracket_rounds, top_cut_for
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
            selectinload(Registration.entry_option),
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
            selectinload(Registration.entry_option),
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


def players_needed(tournament: Tournament) -> int:
    """Sotto questo numero il turno non parte: a un tavolo da quattro si gioca almeno in tre, e in tre
    comincia un girone. Un girone già iniziato va avanti anche in due."""
    starting = tournament.structure == TournamentStructure.ROUND_ROBIN and not tournament.rounds
    return 3 if tournament.table_size > 2 or starting else 2


def _too_few(tournament: Tournament) -> str:
    return ("Servono almeno tre giocatori idonei" if players_needed(tournament) > 2
            else "Servono almeno due giocatori idonei")


def why_not_eligible(tournament: Tournament, db: Session) -> str:
    """Perché non si parte, nome per nome.

    "Servono almeno due giocatori idonei" non diceva né cosa manca né a chi, e
    chi sta al banco con la fila davanti deve saperlo subito.
    """
    mancanze = missing_to_play(tournament, db)
    if not mancanze:
        return f"{_too_few(tournament)}: iscrivine altri."
    pezzi = [f"{motivo}: {', '.join(nomi)}" for motivo, nomi in mancanze.items()]
    return f"{_too_few(tournament)} — " + "; ".join(pezzi) + "."


# Un tavolo del turno: il numero, e chi si siede in ordine di posto. Uno solo è un bye.
Seat = tuple[int, list[Registration]]


def plan_round(
    tournament: Tournament, db: Session, seated: set[int] | None = None,
) -> tuple[str, list[Seat]]:
    """La fase e i tavoli del prossimo turno, senza salvare niente."""
    if tournament.structure == TournamentStructure.REGISTRATION_ONLY:
        raise HTTPException(status_code=409, detail=NO_ROUNDS)
    eligible = eligible_registrations(tournament, db, seated)
    if len(eligible) < players_needed(tournament):
        raise HTTPException(status_code=409, detail=_too_few(tournament))

    current_round_number = len(tournament.rounds) + 1
    phase = next_phase(tournament, len(tournament.rounds), swiss_field_size(tournament, eligible))
    # Chi ha bye assegnati salta i primi turni della svizzera: li vince senza giocare.
    with_bye = [r for r in eligible if phase == "swiss" and (r.byes or 0) >= current_round_number]
    if tournament.structure == TournamentStructure.ROUND_ROBIN:
        with_bye = []   # un turno saltato sarebbe un incontro che non si gioca più
    playing = [r for r in eligible if r not in with_bye]
    # A squadre si abbinano le squadre; ogni incontro sono i match posto contro
    # posto (A contro A, B contro B…), su tavoli vicini. Con la squadra in bye
    # ogni suo giocatore ha il bye. I bye assegnati ai singoli qui non valgono.
    if (tournament.team_size or 1) > 1:
        with_bye = []
        groups = team_round_groups(tournament, eligible, db)
    elif tournament.structure == TournamentStructure.ROUND_ROBIN:
        groups = round_robin_groups(tournament, eligible)
    elif tournament.table_size > 2:
        groups = (swiss_tables if phase == "swiss" else bracket_round)(tournament, playing, phase, db)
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
    seats: list[Seat] = list(zip(assign_tables(groups), groups, strict=True))
    first_free = max([table for table, _ in seats], default=0) + 1
    seats += [(table, [registration]) for table, registration in enumerate(with_bye, start=first_free)]
    return phase, seats


def bracket_is_over(phase: str, seats: list[Seat]) -> bool:
    """Nel tabellone è rimasto un giocatore solo: non c'è un altro turno."""
    return phase in BRACKET_PHASES and sum(len(group) for _, group in seats) < 2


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
    db.add_all([new_pairing(round_obj.id, table, group) for table, group in seats])
    db.commit()
    db.refresh(round_obj)
    return round_out(round_obj)


def new_pairing(round_id: int, table: int, group: list[Registration]) -> Pairing:
    """Un tavolo nuovo. Un bye è già vinto 2-0."""
    a, b, c, d = ([registration.id for registration in group] + [None] * 3)[:4]
    return Pairing(
        round_id=round_id,
        table_number=table,
        player_a_registration_id=a,
        player_b_registration_id=b,
        player_c_registration_id=c,
        player_d_registration_id=d,
        result="" if b else "A",
        match_wins_a=0 if b else 2,
        match_wins_b=0,
    )


def seats_by_hand(payload: list[ManualPairingIn], players: list[Registration], table_size: int) -> list[Seat]:
    """I tavoli scritti a mano: ogni giocatore del turno una volta sola, e un
    numero di tavolo per ciascuno."""
    by_id = {registration.id: registration for registration in players}
    tables = [item.table_number for item in payload]
    if len(set(tables)) != len(tables):
        raise HTTPException(status_code=422, detail="Due tavoli hanno lo stesso numero")
    sizes = {len(item.seated_ids) for item in payload}
    if table_size > 2 and 2 in sizes:
        raise HTTPException(status_code=422, detail="In questo torneo si gioca in tre o in quattro per tavolo")
    if table_size == 2 and max(sizes) > 2:
        raise HTTPException(status_code=422, detail="In questo torneo si gioca in due per tavolo")
    seated = [rid for item in payload for rid in item.seated_ids]
    if len(set(seated)) != len(seated):
        raise HTTPException(status_code=422, detail="Un giocatore sta in due tavoli")
    if any(rid not in by_id for rid in seated):
        raise HTTPException(status_code=422, detail="Un giocatore non fa parte di questo turno: riapri gli abbinamenti")
    missing = [r.player.display_name for r in players if r.id not in set(seated)]
    if missing:
        raise Problem(422, "Mancano dal turno: {nomi}", nomi=", ".join(missing))
    return [(item.table_number, [by_id[rid] for rid in item.seated_ids]) for item in payload]


def next_phase(tournament: Tournament, completed_rounds: int, player_count: int) -> str:
    if tournament.structure == TournamentStructure.SINGLE_ELIMINATION:
        return "elimination"
    if tournament.structure == TournamentStructure.SWISS_TOPCUT:
        return "topcut" if completed_rounds >= planned_swiss_rounds(tournament, player_count) else "swiss"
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


def swiss_tables(
    tournament: Tournament, players: list[Registration], phase: str, db: Session,
) -> list[list[Registration]]:
    """Un turno di svizzera a tavoli da quattro (multiplayer.py): il primo a caso,
    poi con chi ha gli stessi punti e non si è ancora incontrato."""
    if len(players) < 3:      # gli altri hanno un bye assegnato
        raise HTTPException(status_code=409, detail=_too_few(tournament))
    by_id = {registration.id: registration for registration in players}
    if not tournament.rounds:
        tables = multiplayer.first_tables(list(by_id), draw(tournament, len(players)))
    else:
        ranking = [row for row in calculate_standings(tournament.id, db) if row.registration_id in by_id]
        three = db.scalars(
            select(Pairing).join(Round).where(
                Round.tournament_id == tournament.id,
                Pairing.player_c_registration_id.is_not(None), Pairing.player_d_registration_id.is_(None))
        )
        tables = multiplayer.next_tables(
            [row.registration_id for row in ranking],
            {row.registration_id: row.points for row in ranking},
            previous_opponents(tournament.id, db),
            players_with_bye(tournament.id, db),
            {rid for pairing in three for rid in pairing.seated_ids},
            draw(tournament, len(tournament.rounds), len(players)),
        )
    return [[by_id[rid] for rid in table] for table in tables]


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
        # Automatica, conta quanti hanno giocato, ritirati compresi: come i turni previsti.
        cut = tournament.top_cut_size or top_cut_for(swiss_field_size(tournament, []), tournament.table_size)
        # Prima si toglie chi si è ritirato, poi si taglia: il posto libero nella
        # Top passa al successivo.
        if phase == "topcut":
            seeds = seeds[:cut]
        if tournament.table_size > 2:
            matches = multiplayer.bracket_tables(seeds, cut)
        else:
            _, matches = bracket_rounds([], seeds)
        by_id = {registration.id: registration for registration in eligible}
    else:
        if any(not p.result and p.player_b_registration_id for p in played[-1].pairings):
            raise HTTPException(status_code=409, detail="Prima completa i risultati del tabellone")
        by_id = {r.id: r for p in played[0].pairings for r in p.seated}
        seeds = bracket_seeds(tournament, list(by_id.values()), phase, db)
        if tournament.table_size > 2:     # chi ha vinto i tavoli si siede alla finale
            matches = [sorted((p.winner_id for p in played[-1].pairings), key=seeds.index)]
        else:
            _, matches = bracket_rounds([round_obj.pairings for round_obj in played], seeds)
    return [[by_id[rid] for rid in match] for match in matches]


def bracket_matches_results(tournament: Tournament, round_obj: Round, db: Session) -> bool:
    """Se questo turno del tabellone ha gli incontri che verrebbero dai risultati di adesso."""
    seated = {r.id: r for p in round_obj.pairings for r in p.seated}
    # Chi è nel turno conta anche se poi si è ritirato: quando si è abbinato c'era.
    players = {r.id: r for r in eligible_registrations(tournament, db)} | seated
    expected = bracket_round(tournament, list(players.values()), round_obj.phase, db, before=round_obj.number)
    return ({frozenset(r.id for r in match) for match in expected}
            == {frozenset(p.seated_ids) for p in round_obj.pairings})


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
    if tournament.table_size > 2:
        ordered = [sorted(round_obj.pairings, key=lambda p: min(map(seeds.index, p.seated_ids))) for round_obj in played]
    else:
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


def assign_tables(groups: list[list[Registration]]) -> list[int]:
    """I numeri di tavolo: chi ha un tavolo fisso gioca lì (se due lo chiedono,
    vince il primo), gli altri riempiono i numeri liberi in ordine."""
    fixed: dict[int, int] = {}
    for index, group in enumerate(groups):
        wanted = next((r.fixed_table for r in group if r.fixed_table), None)
        if wanted and wanted not in fixed.values():
            fixed[index] = wanted
    used = set(fixed.values())
    tables, next_free = [], 1
    for index in range(len(groups)):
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


def round_robin_groups(tournament: Tournament, eligible: list[Registration]) -> list[list[Registration]]:
    """Gli incontri del prossimo turno del girone, fra chi sedeva al primo: un ritirato lascia libero
    chi lo doveva incontrare, e chi arriva dopo non entra."""
    first = min(tournament.rounds, key=lambda r: r.number, default=None)
    members = [rid for p in first.pairings for rid in p.seated_ids] if first else [r.id for r in eligible]
    if len(members) > round_robin.MAX_PLAYERS:
        raise Problem(409, "Un girone è da 3 a 8 giocatori, e qui sono {n}: cambia la struttura nelle Impostazioni",
                      n=len(members))
    if len(tournament.rounds) >= round_robin.rounds_needed(len(members)):
        raise HTTPException(status_code=409, detail="Il girone è finito: tutti hanno incontrato tutti. Chiudi il torneo")
    members.sort()
    draw(tournament).shuffle(members)   # sempre lo stesso ordine, finché i giocatori sono quelli
    playing = {registration.id: registration for registration in eligible}
    pairs = round_robin.pairs_of_round(members, len(tournament.rounds) + 1)
    return [group for pair in pairs if (group := [playing[rid] for rid in pair if rid in playing])]


def ensure_hand_pairings(tournament: Tournament) -> None:
    """Dove gli abbinamenti non si scrivono a mano."""
    if (tournament.team_size or 1) > 1:
        raise HTTPException(status_code=409, detail="A squadre gli abbinamenti li fa il sito")
    if tournament.structure == TournamentStructure.ROUND_ROBIN:
        raise HTTPException(status_code=409, detail="Nel girone gli incontri sono già decisi: li fa il sito")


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
    write_result(pairing, payload, db)
    if confirmed:
        confirmed.status = ResultReportStatus.CONFIRMED
    db.commit()


def write_result(pairing: Pairing, payload: PairingResultIn, db: Session) -> None:
    """Il risultato sul tavolo, senza salvare: un punteggio in due, chi ha vinto in tre
    o in quattro. Le proposte ancora aperte si chiudono."""
    ensure_allowed_score(payload, pairing, db)
    if pairing.is_multiplayer:
        seat = payload.winner_seat or _drawn_final_winner(pairing, db)
        pairing.result, pairing.winner_seat = ("W", seat) if seat else ("D", None)
        # Lo staff può far vincere chi aveva perso a tavolino: era un errore.
        pairing.lost_seats = pairing.lost_seats.replace(str(seat), "")
    else:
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


def _drawn_final_winner(pairing: Pairing, db: Session) -> int | None:
    """Nella finale a quattro una patta la vince il meglio classificato: il suo posto."""
    if pairing.round.phase not in BRACKET_PHASES:
        return None
    seeds = bracket_seeds(pairing.round.tournament, pairing.seated, pairing.round.phase, db)
    left = [rid for rid in pairing.seated_ids if rid not in pairing.lost_ids]
    return pairing.seated_ids.index(multiplayer.advances(left, None, seeds)) + 1


def lose_seat(pairing: Pairing, registration_id: int, db: Session) -> None:
    """Una sconfitta a tavolino in tre o in quattro: esce lui, gli altri continuano.
    Se ne resta uno solo, ha vinto. Non salva."""
    seat = str(pairing.seated_ids.index(registration_id) + 1)
    pairing.lost_seats = "".join(sorted({*pairing.lost_seats, seat}))
    close_open_reports(pairing.id, db)
    left = [rid for rid in pairing.seated_ids if rid not in pairing.lost_ids]
    if len(left) == 1:
        pairing.result, pairing.winner_seat = "W", pairing.seated_ids.index(left[0]) + 1


def ensure_allowed_score(payload: PairingResultIn, pairing: Pairing, db: Session) -> None:
    """Il punteggio deve essere possibile nel formato del match: al meglio di 1, 2
    o 3 in svizzera; nei playoff sempre al meglio di 3 e senza patta. In tre o in
    quattro si dice solo chi ha vinto."""
    if pairing.is_multiplayer and payload.winner_seat is None:
        raise HTTPException(status_code=409, detail="A questo tavolo si gioca in più di due: aggiorna l'app o la pagina per segnare chi ha vinto")
    if pairing.is_multiplayer != (payload.winner_seat is not None) or (payload.winner_seat or 0) > len(pairing.seated_ids):
        raise HTTPException(status_code=422, detail="Risultato non ammesso")
    if pairing.is_multiplayer:
        return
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
    altrimenti calcolo automatico: ceil(log2(iscritti)), a quattro ne bastano meno."""
    advised = multiplayer.default_rounds if tournament.table_size > 2 else default_swiss_rounds
    return tournament.swiss_rounds or advised(field_size)


def standings_rows(
    tournament: Tournament | None, players: list[StandingPlayer], pairings: list[Pairing], total_rounds: int,
) -> list[dict]:
    """La classifica di questi tavoli, con punti e spareggi del torneo."""
    if tournament and tournament.table_size > 2:
        by_id = {player.id: player for player in players}
        rows = multiplayer.compute_standings(
            list(by_id),
            [multiplayer.Table(p.seated_ids, p.winner_id, drawn=p.result == "D", lost=p.lost_ids) for p in pairings],
            tournament.points_win, tournament.points_draw, tournament.points_loss,
        )
        return [{**row, "name": by_id[row["registration_id"]].name, "dropped": by_id[row["registration_id"]].dropped}
                for row in rows]
    return compute_standings(
        players,
        [StandingMatch(p.player_a_registration_id, p.player_b_registration_id, p.result,
                       p.match_wins_a, p.match_wins_b, p.draws) for p in pairings],
        system=get_game(tournament.game if tournament else None).tiebreakers, total_rounds=total_rounds,
    )


def _steps(pairing: Pairing) -> list[tuple]:
    """Un tavolo del tabellone per `rank_by_bracket`. In quattro, chi ha vinto contro ognuno degli altri."""
    if not pairing.is_multiplayer:
        return [(pairing.player_a_registration_id, pairing.player_b_registration_id, pairing.result)]
    won = pairing.winner_id
    first = won or pairing.player_a_registration_id
    return [(first, other, "A" if won else "") for other in pairing.seated_ids if other != first]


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
            bracket.setdefault(number, []).extend(_steps(p))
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

    everything = [p for p, _, _ in pairings]
    # Eliminazione diretta: non c'è svizzera.
    rows = standings_rows(tournament, players, swiss or everything, total_rounds)
    if final and bracket:
        records = {row["registration_id"]: row["record"]
                   for row in standings_rows(tournament, players, everything, total_rounds)}
        rows = [{**row, "record": records[row["registration_id"]]}
                for row in rank_by_bracket(rows, [bracket[number] for number in sorted(bracket)])]
    return [StandingOut(**row) for row in rows]


def seats_out(pairing: Pairing) -> dict:
    """Quello che si dice in più di un tavolo da tre o da quattro (`PairingOut`)."""
    if not pairing.is_multiplayer:
        return {}
    return {
        "seats": [SeatOut(registration_id=r.id, name=r.player.display_name) for r in pairing.seated],
        "winner_seat": pairing.winner_seat,
        "lost_seats": [int(seat) for seat in pairing.lost_seats],
    }


def names_out(pairing: Pairing) -> dict:
    """Lo stesso per schermi e API pubblica: solo i nomi."""
    if not pairing.is_multiplayer:
        return {}
    return {"players": [r.player.display_name for r in pairing.seated], "winner_seat": pairing.winner_seat}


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
                    if pairing.id in report_map and not pairing.is_multiplayer
                    else ""
                ),
                report_winner_seat=report_map[pairing.id]["winner_seat"] if pairing.id in report_map else None,
                **seats_out(pairing),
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
