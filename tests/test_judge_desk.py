"""
test_judge_desk.py — Quello che serve a chi arbitra per lavorare solo dal telefono.

La lista del mazzo al deck check, la squalifica solo da chi comanda la sala, e i
tornei di una manifestazione nell'elenco di chi la arbitra.
"""
import pytest

from tests.test_judge_call import Room, _user

DECK = "4 Lightning Bolt\n56 Mountain"


@pytest.fixture
def room(client):
    room = Room(client)
    for name, role in (("head", "head_judge"), ("keeper", "scorekeeper")):
        setattr(room, name, _user(client, f"call-{name}@example.com"))
        staffed = client.post(f"/api/tournaments/{room.tid}/staff", headers=room.org,
                              json={"email": f"call-{name}@example.com", "role": role})
        assert staffed.status_code == 201, staffed.text
    room.reg = room.table["player_a_registration_id"]
    return room


def _deck(room, who):
    return room.client.get(f"/api/tournaments/{room.tid}/registrations/{room.reg}/decklists", headers=who)


def test_whoever_judges_reads_the_list_and_nobody_else(client, room):
    assert _deck(room, room.judge).json() == []      # nessuna lista consegnata non è un errore
    sent = client.post(f"/api/tournaments/{room.tid}/registrations/{room.reg}/decklist",
                       headers=room.org, json={"raw_text": DECK, "archetype": "Burn"})
    assert sent.status_code == 200, sent.text

    for who in (room.org, room.head, room.judge):
        read = _deck(room, who)
        assert read.status_code == 200, read.text
        assert [(d["archetype"], "Lightning Bolt" in d["raw_text"]) for d in read.json()] == [("Burn", True)]
    # Lo scorekeeper conferma risultati, non controlla mazzi.
    assert _deck(room, room.keeper).status_code == 403
    # L'avversario, il giocatore stesso e un estraneo non passano da qui.
    for who in (room.one, room.two, _user(client, "call-nobody@example.com")):
        assert _deck(room, who).status_code == 404


def test_a_list_of_another_tournament_is_not_readable(client, room):
    other = client.post("/api/tournaments", headers=room.org, json={
        "name": "Altro", "format": "Modern", "starts_on": "2027-06-01", "capacity": 8, "entry_fee_cents": 0,
        "currency": "EUR", "status": "published", "decklist_required": False}).json()["id"]
    reg = client.post(f"/api/tournaments/{other}/registrations", headers=room.one, json={}).json()["id"]
    # L'iscrizione è di un altro torneo: il judge di questo non la legge.
    assert client.get(f"/api/tournaments/{room.tid}/registrations/{reg}/decklists",
                      headers=room.judge).status_code == 404


def test_before_the_start_only_the_organizer_reads_lists(client):
    org = _user(client, "early-org@example.com", role="organizer")
    judge = _user(client, "early-judge@example.com")
    tid = client.post("/api/tournaments", headers=org, json={
        "name": "Domani", "format": "Modern", "starts_on": "2027-06-01", "capacity": 8, "entry_fee_cents": 0,
        "currency": "EUR", "status": "published", "decklist_required": False}).json()["id"]
    client.post(f"/api/tournaments/{tid}/staff", headers=org, json={"email": "early-judge@example.com", "role": "judge"})
    player = _user(client, "early-player@example.com")
    reg = client.post(f"/api/tournaments/{tid}/registrations", headers=player, json={}).json()["id"]
    url = f"/api/tournaments/{tid}/registrations/{reg}/decklists"
    assert client.get(url, headers=judge).status_code == 409
    assert client.get(url, headers=org).status_code == 200


def test_only_who_runs_the_floor_disqualifies(client, room):
    def penalty(who, kind, reg):
        return client.post(f"/api/tournaments/{room.tid}/penalties", headers=who,
                           json={"registration_id": reg, "round_id": None, "kind": kind}).status_code

    for who in (room.judge, room.keeper):
        assert penalty(who, "disqualification", room.reg) == 403
    me = client.get(f"/api/tournaments/{room.tid}/my-registration", headers=room.one).json()
    assert me["dropped"] is False                    # il rifiuto non ha toccato niente
    assert penalty(room.judge, "match_loss", room.reg) == 201
    assert penalty(room.head, "disqualification", room.reg) == 201
    other = room.tables[1]["player_a_registration_id"]
    assert penalty(room.org, "disqualification", other) == 201


def test_the_call_says_which_table(client, room):
    assert room.call(room.one).status_code == 204
    assert room.bell(room.judge)[0]["url"] == f"/control.html?t={room.tid}&tavolo={room.table['table_number']}"


def test_judges_of_an_event_find_its_tournaments(client):
    org = _user(client, "weekend-org@example.com", role="organizer")
    event = client.post("/api/events", headers=org, json={
        "name": "Weekend", "starts_on": "2027-06-01", "ends_on": "2027-06-02"})
    assert event.status_code == 201, event.text
    event_id = event.json()["id"]
    tid = client.post("/api/tournaments", headers=org, json={
        "name": "Tappa", "format": "Modern", "starts_on": "2027-06-01", "capacity": 8, "entry_fee_cents": 0,
        "currency": "EUR", "status": "published", "decklist_required": False}).json()["id"]
    assert client.post(f"/api/events/{event_id}/tournaments/{tid}", headers=org).status_code < 300
    judge = _user(client, "weekend-judge@example.com")
    staffed = client.post(f"/api/events/{event_id}/staff", headers=org,
                          json={"email": "weekend-judge@example.com", "role": "judge"})
    assert staffed.status_code == 201, staffed.text

    for query in ("", "?working=true"):
        assert [t["id"] for t in client.get(f"/api/tournaments/mine{query}", headers=judge).json()] == [tid]
    assert client.get("/api/tournaments/mine", headers=_user(client, "weekend-other@example.com")).json() == []
