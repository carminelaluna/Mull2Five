"""
world.py — Un negozio intero, con dentro una cosa di ogni tipo.

Serve ai test che provano TUTTE le rotte (test_every_route.py, test_nothing_leaks.py):
per ogni pezzo di indirizzo ({tag_id}, {pairing_id}, …) c'è un numero vero, così la
risposta parla della regola e non di una cosa che manca. Non è un file di test.

Chi c'è: `owner` ha il negozio, `player` gioca nei suoi tornei, `rival` ha un altro
negozio, `stranger` è solo registrato, `admin` gestisce la piattaforma.
"""
import re
from datetime import timedelta

from backend.app.core.clock import local_today

PASSWORD = "supersecret123"
CANARY = "canarino-segreto"   # sta in ogni email e in ogni testo privato: fuori non si deve vedere
BURN = "4 Lightning Bolt\n4 Lava Spike\n52 Mountain"


class World:
    def __init__(self, client, db):
        self.client, self.db = client, db
        self.people = {}
        for name, role in (("owner", "organizer"), ("rival", "organizer"), ("player", "player"),
                           ("opponent", "player"), ("stranger", "player"), ("admin", "player")):
            self.people[name] = self._sign_up(name, role)
        self._make_admin()
        self._fill()

    def __getattr__(self, name):
        people = self.__dict__.get("people", {})
        if name in people:
            return people[name]
        raise AttributeError(name)

    def email(self, name):
        return f"{CANARY}-{name}@example.com"

    def _sign_up(self, name, role):
        answer = self.client.post("/api/auth/register", json={
            "email": self.email(name), "display_name": f"Persona {name}", "password": PASSWORD, "role": role,
        })
        assert answer.status_code == 201, answer.text
        return {"Authorization": f"Bearer {answer.json()['access_token']}"}

    def _make_admin(self):
        from backend.app.models import User, UserRole

        user = self.db.query(User).filter(User.email == self.email("admin")).one()
        user.role = UserRole.ADMIN
        self.db.commit()
        # Il ruolo sta nel token: si rientra.
        login = self.client.post("/api/auth/login", json={"email": self.email("admin"), "password": PASSWORD})
        self.people["admin"] = {"Authorization": f"Bearer {login.json()['access_token']}"}

    def call(self, method, path, who=None, json=None, ok=True):
        answer = self.client.request(method, f"/api{path}", headers=self.people.get(who, {}), json=json)
        if not ok:
            return answer
        assert answer.status_code < 300, f"{method} {path} → {answer.status_code} {answer.text[:300]}"
        return answer.json() if answer.content and "json" in answer.headers.get("content-type", "") else answer

    def tournament(self, name, **fields):
        return self.call("POST", "/tournaments", "owner", {
            "name": name, "format": "Modern", "starts_on": str(local_today() + timedelta(days=3)), "capacity": 16,
            "entry_fee_cents": 1000, "currency": "EUR", "status": "published", "pay_at_event": True,
            "decklist_required": False, **fields})["id"]

    def _play(self, tid, deck):
        """Due iscritti pagati, una lista a testa, il primo turno avviato."""
        regs = [self.call("POST", f"/tournaments/{tid}/registrations", who, {})["id"] for who in ("player", "opponent")]
        for rid in regs:
            self.call("POST", f"/tournaments/{tid}/registrations/{rid}/mark-paid", "owner")
            self.call("POST", f"/tournaments/{tid}/registrations/{rid}/decklist", "owner",
                      {"raw_text": BURN, "archetype": deck})
        return regs, self.call("POST", f"/tournaments/{tid}/start", "owner")

    def _fill(self):
        from backend.app.models import Payment, Tournament, User

        ids = {name: self.db.query(User).filter(User.email == self.email(name)).one() for name in self.people}
        self.slug = self.call("POST", "/organizations/mine", "owner", {"name": "Negozio del proprietario"})["slug"]
        self.rival_slug = self.call("POST", "/organizations/mine", "rival", {"name": "Negozio del rivale"})["slug"]
        self.location = self.call("POST", f"/organizations/{self.slug}/locations", "owner", {"name": "Sede"})["id"]
        self.api_key = self.call("POST", f"/organizations/{self.slug}/api-keys", "owner", {"name": "Chiave"})

        self.draft = self.tournament(f"{CANARY} bozza", status="draft")
        self.open = self.tournament("Torneo aperto")
        self.running = self.tournament("Torneo in corso", starts_on=str(local_today()), self_check_in_enabled=True)
        self.closed = self.tournament("Torneo concluso", starts_on=str(local_today()), standings_public=True)
        self.teams = self.tournament("Torneo a squadre", team_size=2, entry_fee_cents=0)

        old_regs, first = self._play(self.closed, "Burn")
        table = first["pairings"][0]
        wins = 2 if table["player_a_registration_id"] == old_regs[0] else 0     # vince `player`
        self.call("PATCH", f"/tournaments/{self.closed}/pairings/{table['id']}/result", "owner",
                  {"match_wins_a": wins, "match_wins_b": 2 - wins})
        self.call("POST", f"/tournaments/{self.closed}/close", "owner")
        self.regs, self.round = self._play(self.running, f"{CANARY} mazzo di oggi")
        self.pairing = self.round["pairings"][0]["id"]
        self.team = self.call("POST", f"/tournaments/{self.teams}/teams", "owner", {"name": "Squadra"})[-1]["id"]
        self.waiting = self.call("POST", f"/tournaments/{self.open}/registrations", "player", {})["id"]

        self.call("POST", f"/tournaments/{self.running}/penalties", "owner", {
            "registration_id": self.regs[0], "kind": "warning", "note": f"{CANARY} penalità", "is_private": True})
        self.call("POST", f"/tournaments/{self.running}/announcements", "owner", {
            "title": f"{CANARY} annuncio", "body": "Solo per chi gioca", "send_email": False})
        self.code = self.call("POST", f"/tournaments/{self.open}/discount-codes", "owner",
                              {"code": "SEGRETISSIMO", "percent_off": 50})["id"]
        self.option = self.call("POST", f"/tournaments/{self.running}/entry-options", "owner",
                                {"name": "Torneo e cena", "price_cents": 2500})["id"]
        self.staff = self.call("POST", f"/tournaments/{self.open}/staff", "owner",
                               {"email": self.email("stranger"), "role": "judge"})["id"]
        self.tag = self.call("POST", "/tags", "owner", {"name": f"{CANARY} tag"})["id"]
        self.call("POST", f"/tags/{self.tag}/players", "owner", {"user_ids": [ids["player"].id]})
        self.suspension = self.call("POST", f"/organizations/{self.slug}/suspensions", "owner",
                                    {"user_id": ids["opponent"].id, "reason": f"{CANARY} motivo"})["id"]
        self.season = self.call("POST", "/seasons", "owner", {"name": "Circuito"})
        self.call("POST", f"/seasons/{self.season['id']}/tournaments", "owner", {"tournament_ids": [self.closed]})
        self.event = self.call("POST", "/events", "owner", {"name": "Manifestazione", "starts_on": str(local_today())})
        self.event_staff = self.call("POST", f"/events/{self.event['id']}/staff", "owner",
                                     {"email": self.email("stranger"), "role": "judge"})["id"]
        self.ticket = self.call("POST", "/tickets", "player", {
            "scope": "organizer", "tournament_id": self.running, "subject": f"{CANARY} oggetto", "body": "Testo privato"})["id"]
        self.deck = self.call("POST", "/decks", "player", {"name": f"{CANARY} lista", "raw_text": BURN})["id"]
        self.template = self.call("POST", "/tournaments/templates", "owner",
                                  {"name": "Modello", "from_tournament_id": self.open})["id"]
        self.profile = self.call("POST", "/admin/profiles", "admin",
                                 {"guardian_email": self.email("stranger"), "display_name": "Figlio"})
        self.db.expire_all()
        self.user_ids = {name: user.id for name, user in ids.items()}
        self.public_id = ids["player"].public_id
        self.payment = self.db.query(Payment).filter(Payment.registration_id == self.regs[0]).first().id
        self.ref = self.db.get(Tournament, self.open).ref

    def fill(self, route, tournament=None):
        """L'indirizzo vero di una rotta: ogni {pezzo} diventa quello del negozio."""
        tid = tournament or (self.teams if "/teams" in route else self.running)
        values = {
            "tournament_id": tid, "registration_id": self.regs[0], "pairing_id": self.pairing, "round_id": self.round["id"],
            "payment_id": self.payment, "team_id": self.team, "seat": 1, "staff_id": self.staff, "code_id": self.code,
            "option_id": self.option,
            "slug": self.slug, "location_id": self.location, "key_id": self.api_key.get("id", 1),
            "user_id": self.user_ids["player"], "suspension_id": self.suspension, "tag_id": self.tag,
            "season_id": self.season["id"], "event_id": self.event["id"], "ticket_id": self.ticket, "deck_id": self.deck,
            "decklist_id": 1, "profile_id": self.profile.get("id", 1), "template_id": self.template,
            "public_id": self.public_id, "ref": self.ref, "kind": "png",
        }
        if "/events/" in route and "staff_id" in route:
            values["staff_id"] = self.event_staff
        if route.startswith("/api/seasons/by-slug"):
            values["slug"] = self.season["slug"]
        if route.startswith("/api/events/by-slug"):
            values["slug"] = self.event["slug"]
        return re.sub(r"\{(\w+)\}", lambda piece: str(values[piece[1]]), route)


def routes(app):
    """(metodo, rotta, descrizione) di tutta l'API, dallo stesso elenco che la descrive."""
    return [(method.upper(), path, details) for path, methods in app.openapi()["paths"].items()
            for method, details in methods.items()]


def valid_body(app, details, world=None):
    """Un corpo che il modulo accetta, costruito dalla sua descrizione: così la risposta
    la dà la regola del permesso e non quella dei campi."""
    schemas = app.openapi()["components"]["schemas"]

    def make(schema, name=""):
        if "$ref" in schema:
            return make(schemas[schema["$ref"].rsplit("/", 1)[-1]])
        if "anyOf" in schema:
            return make(schema["anyOf"][0], name)
        if schema.get("enum"):
            return schema["enum"][0]
        kind = schema.get("type")
        if kind == "object" or "properties" in schema:
            return {key: make(value, key) for key, value in schema.get("properties", {}).items()
                    if key in schema.get("required", [])}
        if kind == "array":
            return []
        if kind == "integer":
            return int(max(schema.get("minimum", 1), schema.get("exclusiveMinimum", 0) + 1, 1))
        if kind == "number":
            return schema.get("minimum", 1)
        if kind == "boolean":
            return False
        return text(schema, name)

    def text(schema, name):
        special = {"date": str(local_today() + timedelta(days=9)), "date-time": "2030-01-01T10:00:00Z",
                   "email": "nuovo-indirizzo@example.com"}
        if schema.get("format") in special:
            return special[schema["format"]]
        known = {"challenge": "a" * 43, "verifier": "a" * 43, "provider": "stripe", "kind": "warning", "color": "#ffffff",
                 "code": "PROVA", "token": "a" * 30, "endpoint": "https://push.example.com/x", "p256dh": "a" * 87, "auth": "a" * 22}
        return known.get(name, "Testo di prova")

    body = details.get("requestBody")
    if not body:
        return None
    return make(next(iter(body["content"].values()))["schema"])
