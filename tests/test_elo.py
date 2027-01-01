"""
test_elo.py — L'Elo personale: quali partite contano, e chi lo può leggere.
"""
from datetime import date, timedelta
from itertools import count

import pytest
from sqlalchemy import select

from backend.app.core.cache import cache_invalidate
from backend.app.models import (
    Pairing,
    Penalty,
    Registration,
    Round,
    Tournament,
    TournamentStatus,
    User,
    UserRole,
)
from backend.app.services.elo import START, all_ratings, rate
from tests.test_query_counts import _counting
from tests.test_round_redo import Floor, _user

DAY = date(2026, 12, 1)


class World:
    """Tornei già chiusi, scritti nel database: (a, b, risultato, punteggio) per ogni turno."""

    def __init__(self, db):
        self.db = db
        self.names = count()
        self.boss = self.player(role=UserRole.ORGANIZER)

    def player(self, **extra):
        n = next(self.names)
        user = User(email=f"elo{n}@example.com", display_name=f"Elo {n}", password_hash="x", **extra)
        self.db.add(user)
        self.db.flush()
        return user

    def tournament(self, *rounds, day=DAY, **extra):
        t = Tournament(**{"name": "Chiuso", "format": "Modern", "starts_on": day, "start_time": "20:00", "capacity": 8,
                          "organizer_id": self.boss.id, "status": TournamentStatus.COMPLETED, **extra})
        self.db.add(t)
        self.db.flush()
        regs = {}
        for number, (*seats, result) in enumerate(rounds, 1):
            for p in filter(None, seats):
                if p.id not in regs:
                    regs[p.id] = Registration(tournament_id=t.id, player_id=p.id)
                    self.db.add(regs[p.id])
            self.db.flush()
            a, b, c, d = ([regs[p.id].id if p else None for p in seats] + [None] * 4)[:4]
            wins = {"A": (2, 0), "B": (0, 2), "D": (1, 1), "0-0": (0, 0), "": (0, 0), "W": (0, 0)}[result]
            r = Round(tournament_id=t.id, number=number)
            self.db.add(r)
            self.db.flush()
            self.db.add(Pairing(round_id=r.id, table_number=1, player_a_registration_id=a, player_b_registration_id=b,
                                player_c_registration_id=c, player_d_registration_id=d, winner_seat=1 if result == "W" else None,
                                result="D" if result == "0-0" else result, match_wins_a=wins[0], match_wins_b=wins[1]))
        self.db.commit()
        return t

    def elo(self, user):
        cache_invalidate("elo")
        return all_ratings(self.db).get(str(user.id))


@pytest.fixture
def world(db_session):
    return World(db_session)


def test_the_numbers():
    """Due pari si scambiano 16 punti; chi vince contro uno più forte ne prende di più; la patta avvicina."""
    assert rate([(1, 2, 1)]) == {1: [START + 16, 1], 2: [START - 16, 1]}
    even = rate([(1, 2, 1), (1, 2, 0)])
    assert even[1][0] < START < even[2][0]   # il secondo ha battuto uno che stava sopra
    assert sum(r for r, _ in even.values()) == pytest.approx(2 * START)
    drawn = rate([(1, 2, 1), (1, 2, 0.5)])
    assert START < drawn[1][0] < START + 16
    assert rate([(1, 2, 0.5)])[1] == [START, 1]


def test_only_matches_really_played_count(world):
    anna, bruno, carla = world.player(), world.player(), world.player()
    world.tournament((anna, None, "A"), (anna, bruno, "0-0"), (anna, bruno, ""))    # riposo, patta concordata, mai finita
    world.tournament((anna, bruno, carla, "W"), format="Commander", table_size=4)     # a tre
    for status in (TournamentStatus.RUNNING, TournamentStatus.CANCELLED):
        world.tournament((anna, bruno, "A"), status=status)
    world.tournament((anna, bruno, "A"), game="lorcana")
    assert world.elo(anna) is None
    world.tournament((anna, bruno, "D"), standings_public=False)   # una patta a tempo è una partita
    assert world.elo(anna) == [START, 1]


def test_a_match_lost_to_a_penalty_does_not_count(world):
    anna, bruno = world.player(), world.player()
    t = world.tournament((anna, bruno, "B"), (bruno, anna, "A"), (anna, bruno, "A"))
    reg = world.db.scalar(select(Registration).where(Registration.tournament_id == t.id, Registration.player_id == anna.id))
    first, second, third = world.db.scalars(select(Round).where(Round.tournament_id == t.id).order_by(Round.number)).all()
    for round_, kind in ((first, "match_loss"), (second, "disqualification"), (third, "warning")):
        world.db.add(Penalty(tournament_id=t.id, registration_id=reg.id, judge_id=world.boss.id, round_id=round_.id, kind=kind))
    world.db.commit()
    assert world.elo(anna) == [START + 16, 1]


def test_order_is_the_calendar_and_a_correction_redoes_everything(world):
    anna, bruno = world.player(), world.player()
    world.tournament((anna, bruno, "B"), day=DAY + timedelta(days=7))
    old = world.tournament((anna, bruno, "A"))   # inserito dopo, giocato prima
    assert world.elo(anna) == rate([(1, 2, 1), (1, 2, 0)])[1]
    pairing = world.db.scalar(select(Pairing).join(Round).where(Round.tournament_id == old.id))
    pairing.result, pairing.match_wins_a, pairing.match_wins_b = "B", 0, 2
    world.db.commit()
    assert world.elo(anna) == rate([(1, 2, 0), (1, 2, 0)])[1]
    old.status = TournamentStatus.RUNNING   # riaperto: finché non si richiude non conta
    world.db.commit()
    assert world.elo(anna) == [START - 16, 1]


def _me(client, email="io@example.com"):
    headers = _user(client, email)
    return headers, client.get("/api/auth/me", headers=headers).json()["id"]


def test_everybody_reads_only_their_own(client, db_session):
    world = World(db_session)
    headers, my_id = _me(client)
    me, rival = db_session.get(User, my_id), world.player()
    assert client.get("/api/tournaments/me/elo").status_code == 401
    assert client.get("/api/tournaments/me/elo", headers=headers).json() == {
        "rating": None, "games": 0, "games_to_go": 10, "provisional": True}

    def mine(extra_games):
        world.tournament(*[(me, rival, "A")] * extra_games)
        cache_invalidate("elo")
        return client.get("/api/tournaments/me/elo", headers=headers).json()

    assert mine(9) == {"rating": None, "games": 9, "games_to_go": 1, "provisional": True}   # troppo poche per un numero
    ten = mine(1)
    assert ten["rating"] > START and ten["games_to_go"] == 0 and ten["provisional"]
    assert not mine(20)["provisional"]
    assert client.get("/api/auth/me/export", headers=headers).json()["elo"]["games"] == 30
    public = client.get(f"/api/tournaments/players/{me.public_id}/public-history").text
    assert "elo" not in public.lower().replace(me.display_name.lower(), "") and "rating" not in public


def test_a_child_profile_has_no_rating(client, db_session):
    """Finché il legale non risponde: nemmeno al genitore."""
    world = World(db_session)
    headers, my_id = _me(client)
    child, rival = world.player(guardian_id=my_id), world.player()
    world.tournament(*[(child, rival, "A")] * 12)
    assert client.get("/api/tournaments/me/elo", headers={**headers, "X-Act-As": str(child.id)}).status_code == 404


def test_the_queries_do_not_grow(client, db_session):
    world = World(db_session)
    headers, my_id = _me(client)
    rival_id = world.player().id

    def queries(tournaments):
        me, rival = db_session.get(User, my_id), db_session.get(User, rival_id)
        world.boss = me
        for _ in range(tournaments):
            world.tournament((me, rival, "A"), (me, rival, "B"))
        cache_invalidate("elo")
        db_session.expunge_all()
        with _counting() as statements:
            assert client.get("/api/tournaments/me/elo", headers=headers).status_code == 200
        return len(statements)

    assert queries(1) == queries(5)


def test_a_whole_tournament_from_the_console(client):
    """Dal vero: due turni in Regia, la chiusura, e chi ha vinto due volte sta sopra."""
    floor = Floor(client, "elo-real", 4)
    floor.play()
    assert client.post(f"{floor.url}/rounds", headers=floor.org).status_code == 200
    floor.play()
    assert client.get("/api/tournaments/me/elo", headers=floor.players[0]).json()["games"] == 0
    assert client.post(f"{floor.url}/close", headers=floor.org).status_code == 200
    cache_invalidate("elo")
    assert [client.get("/api/tournaments/me/elo", headers=p).json()["games"] for p in floor.players] == [2, 2, 2, 2]
