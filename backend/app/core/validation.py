"""
validation.py — Gli errori di un modulo detti a chi lo sta compilando.

Pydantic li scrive in inglese e col nome della colonna ("capacity: Input should
be greater than 1"). Qui diventano il nome che il campo ha sulla pagina e una
frase italiana, con i numeri a parte: così il sito la traduce (`errorText` in
frontend/js/session.js).
"""
from backend.app.core.problems import FieldProblem

LABELS = {
    "name": "Nome", "display_name": "Nome", "email": "Email", "password": "Password",
    "new_password": "Nuova password", "starts_on": "Data", "ends_on": "Data di fine",
    "start_time": "Orario", "capacity": "Capienza", "entry_fee_cents": "Quota",
    "venue": "Luogo", "city": "Città", "address": "Indirizzo",
    "website": "Sito web", "logo_url": "Logo", "description": "Descrizione", "format": "Formato",
    "round_timer_minutes": "Minuti per turno", "minutes": "Minuti per turno",
    "swiss_rounds": "Turni svizzeri", "top_cut_size": "Top cut", "invites": "Inviti",
    "online_link": "Link", "code": "Codice", "percent_off": "Sconto", "cents_off": "Sconto", "game": "Gioco",
    "best_of": "Partite", "structure": "Struttura", "pay_at_event": "Pagamento al banco",
    "pay_stripe": "Pagamento con Stripe", "pay_paypal": "Pagamento con PayPal",
    "decklist_required": "Lista obbligatoria", "check_in_required": "Check-in obbligatorio",
    "team_size": "Giocatori per squadra", "is_online": "Online", "table_size": "Giocatori per tavolo",
    "points_win": "Punti a vittoria", "points_draw": "Punti a patta", "points_loss": "Punti a sconfitta",
    "valid_until": "Scadenza", "max_uses": "Utilizzi", "archetype": "Archetipo", "raw_text": "Lista",
    "subject": "Oggetto", "title": "Titolo", "body": "Testo", "label": "Domanda", "color": "Colore",
    "reason": "Motivo", "store_name": "Nome del negozio",
}


def _problem(err: dict) -> tuple[str, dict[str, str]]:
    kind, ctx = err.get("type", ""), err.get("ctx") or {}
    if kind == "value_error":
        # I nostri validatori parlano già italiano; quello delle email no.
        if "reason" in ctx:
            return "indirizzo email non valido", {}
        error = ctx.get("error", "")
        return (error.text, error.params) if isinstance(error, FieldProblem) else (str(error), {})
    if kind == "missing" or (kind == "string_too_short" and ctx.get("min_length") == 1):
        return "obbligatorio", {}
    if kind == "string_too_short":
        return "almeno {n} caratteri", {"n": str(ctx["min_length"])}
    if kind == "string_too_long":
        return "al massimo {n} caratteri", {"n": str(ctx["max_length"])}
    if kind == "greater_than":
        return "dev'essere più di {n}", {"n": str(ctx["gt"])}
    if kind == "greater_than_equal":
        return "almeno {n}", {"n": str(ctx["ge"])}
    if kind == "less_than_equal":
        return "al massimo {n}", {"n": str(ctx["le"])}
    if kind.startswith(("int_", "float_")):
        return "scrivi un numero intero" if kind.startswith("int_") else "scrivi un numero", {}
    if kind.startswith(("date_", "datetime_", "time_")):
        return "data non valida", {}
    return "valore non valido", {}


def readable(errors: list[dict]) -> list[dict]:
    """Un errore per campo: `field` la colonna, `label` il nome sulla pagina
    (vuoto se riguarda il modulo intero), `text` e `params` la frase."""
    out = []
    for err in errors:
        path = [str(p) for p in err.get("loc", ()) if p not in ("body", "query", "path")]
        field = ".".join(path)
        text, params = _problem(err)
        # Un numero in fondo è la posizione in un elenco, non il nome di una casella.
        name = LABELS.get(path[-1], field) if path and not path[-1].isdigit() else ""
        out.append({"field": field, "label": name,
                    "text": text or "valore non valido", "params": params})
    return out


def sentence(error: dict) -> str:
    text = error["text"].format(**error["params"]) if error["params"] else error["text"]
    return f"{error['label']}: {text}" if error["label"] else text
