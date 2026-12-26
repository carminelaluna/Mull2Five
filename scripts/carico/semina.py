"""
semina.py — Riempie il database della prova di carico con tornei e giocatori inventati.

Lo lancia carico.py dentro un container, su un PostgreSQL usa e getta. Per ogni misura ci
sono 10 tornei al quinto turno: quattro giocati, coi referti dei giocatori, e uno aperto.
«staff» sono gli stessi tornei coi risultati scritti dai judge, cioè senza referti.
"""
import json
import random
import sys
from datetime import UTC, date, datetime

from sqlalchemy import insert, update

from backend.app.core.config import get_settings
from backend.app.db import SessionLocal
from backend.app.models import (
    Notification,
    Organization,
    Pairing,
    PairingResultReport,
    Registration,
    ResultReportStatus,
    Round,
    Tournament,
    TournamentStatus,
    User,
    UserRole,
)
from backend.app.security import create_access_token, hash_password

TOURNAMENTS, ROUNDS = 10, 5
SIZES = {"10": True, "30": True, "100": True, "300": True, "1000": True, "100-staff": False, "1000-staff": False}
PASSWORD = "carico-di-prova"


def add_all(db, model, rows: list[dict]) -> list[int]:
    return list(db.scalars(insert(model).returning(model.id, sort_by_parameter_order=True), rows))


def seed_tournament(db, label: str, size: int, reports: bool, store: int, password: str) -> dict:
    now = datetime.now(UTC)

    def person(n: int, role: str) -> dict:
        return {"email": f"p{n}.{label}@example.com", "display_name": f"Giocatore {label} {n}", "role": role,
                "password_hash": password, "organization_id": store, "email_confirmed_at": now}

    people = add_all(db, User, [person(0, UserRole.ORGANIZER)] + [person(n + 1, UserRole.PLAYER) for n in range(size)])
    organizer, players = people[0], people[1:]
    [tournament] = add_all(db, Tournament, [{
        "name": f"Prova {label}", "format": "Modern", "organizer_id": organizer, "organization_id": store,
        "starts_on": date.today(), "capacity": size, "status": TournamentStatus.RUNNING, "pairings_public": True,
        "decklist_required": False}])
    seats = add_all(db, Registration, [
        {"tournament_id": tournament, "player_id": player, "checked_in": True} for player in players])
    who = dict(zip(seats, range(size), strict=True))
    tables = []
    for number in range(1, ROUNDS + 1):
        [round_id] = add_all(db, Round, [{"tournament_id": tournament, "number": number}])
        order = random.sample(seats, size)
        couples = list(zip(order[::2], order[1::2], strict=True))
        played = number < ROUNDS
        pairings = add_all(db, Pairing, [
            {"round_id": round_id, "table_number": table, "player_a_registration_id": a, "player_b_registration_id": b,
             "result": random.choice("AB") if played else ""}
            for table, (a, b) in enumerate(couples, 1)])
        if played and reports:
            add_all(db, PairingResultReport, [
                {"pairing_id": pairing, "reporter_registration_id": a, "match_wins_a": 2, "match_wins_b": 1,
                 "status": ResultReportStatus.CONFIRMED}
                for pairing, (a, _) in zip(pairings, couples, strict=True)])
        add_all(db, Notification, [
            {"user_id": player, "kind": "pairings", "context": f"Prova {label}", "detail": str(number),
             "read_at": now if played else None} for player in players])
        tables = [[pairing, who[a], who[b]] for pairing, (a, b) in zip(pairings, couples, strict=True)]
    for winner, wins_a, wins_b in (("A", 2, 1), ("B", 1, 2)):
        db.execute(update(Pairing).where(Pairing.result == winner).values(match_wins_a=wins_a, match_wins_b=wins_b),
                   execution_options={"synchronize_session": False})
    db.commit()
    tokens = [create_access_token(db.get(User, person_id)) for person_id in people]
    db.expunge_all()
    return {"id": tournament, "label": label, "organizer": tokens[0], "players": tokens[1:], "tables": tables}


def main(target: str) -> None:
    if "m2f-carico" not in get_settings().database_url:
        sys.exit("Non è il database della prova: non scrivo niente.")
    random.seed(0)
    with SessionLocal() as db:
        [store] = add_all(db, Organization, [{"slug": "carico", "name": "Negozio di prova"}])
        password = hash_password(PASSWORD)
        data = {name: [seed_tournament(db, f"{name}.{n}", int(name.split("-")[0]), reports, store, password)
                       for n in range(TOURNAMENTS)] for name, reports in SIZES.items()}
    with open(target, "w", encoding="utf-8") as out:
        json.dump(data, out)


if __name__ == "__main__":
    main(sys.argv[1])
