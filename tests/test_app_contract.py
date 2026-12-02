"""
test_app_contract.py — L'app Android e il backend parlano la stessa lingua.

L'app installata resta indietro finché non si aggiorna: un endpoint che sparisce
o un campo che cambia nome non danno errore nell'app, che prende il valore di
partenza e mostra un dato sbagliato (docs/android.md, "Un endpoint che l'app usa
si allarga, non si cambia"). Questo test legge le chiamate in `data/Api.kt` e i
modelli `@Serializable` dell'app, e li confronta con lo schema OpenAPI del
backend: a ogni push, così la CI si rompe prima dell'app.

Controlla che:
- ogni chiamata dell'app (metodo e percorso) esista nel backend;
- ogni campo che l'app legge da una risposta ci sia nello schema della risposta;
- ogni campo che l'app manda ci sia nello schema della richiesta (FastAPI ignora
  in silenzio quelli che non conosce), e che l'app mandi quelli obbligatori.
"""
import re
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from starlette.routing import Match

from backend.app.main import app

DATA = Path(__file__).resolve().parents[1] / "android/app/src/main/java/it/mull2five/app/data"

# Campi che una risposta può non avere, perché il modello dell'app serve a due
# chiamate: chi li toglie da qui deve sapere perché c'erano.
ALLOWED_GAPS = {
    # L'elenco dell'archivio non manda il testo della lista: lo legge archiveDeck,
    # aprendone una (ArchiveDeckDetailOut).
    "risposta ArchivePage.items: ArchiveDeck.raw_text",
}


# ── I modelli dell'app ────────────────────────────────────────────────────

@dataclass
class KotlinField:
    serial: str
    type: str           # il tipo senza "?" e senza List<…>: "Tournament", "String"
    has_default: bool


def _balanced(text: str, start: int) -> int:
    """L'indice della parentesi che chiude quella aperta in `start`."""
    depth = 0
    for i in range(start, len(text)):
        if text[i] in "(<[{":
            depth += 1
        elif text[i] in ")>]}":
            depth -= 1
            if depth == 0:
                return i
    raise ValueError("parentesi non chiusa")


def _split_top(text: str) -> list[str]:
    parts, depth, current = [], 0, ""
    for ch in text:
        if ch in "(<[{":
            depth += 1
        elif ch in ")>]}":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += ch
    if current.strip():
        parts.append(current)
    return parts


def _inner_type(kotlin_type: str) -> str:
    """`List<Round>?` → `Round`; `Map<String, String>` → `Map`."""
    t = kotlin_type.strip().rstrip("?").strip()
    m = re.fullmatch(r"(?:List|Set|Collection)<(.+)>", t)
    if m:
        return _inner_type(m.group(1))
    return re.sub(r"<.*>", "", t).strip()


def kotlin_models() -> dict[str, list[KotlinField]]:
    models: dict[str, list[KotlinField]] = {}
    for path in sorted(DATA.glob("*.kt")):
        source = re.sub(r"//[^\n]*|/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.S)
        for m in re.finditer(r"@Serializable\s+(?:data\s+)?class\s+(\w+)\s*\(", source):
            close = _balanced(source, m.end() - 1)
            fields = []
            for param in _split_top(source[m.end():close]):
                pm = re.search(r'(?:@SerialName\("([^"]+)"\)\s*)?(?:val|var)\s+(\w+)\s*:\s*([^=]+?)\s*(=.*)?$',
                               param.strip(), flags=re.S)
                if pm:
                    fields.append(KotlinField(pm.group(1) or pm.group(2), _inner_type(pm.group(3)),
                                              pm.group(4) is not None))
            models[m.group(1)] = fields
    return models


# ── Le chiamate dell'app ──────────────────────────────────────────────────

@dataclass
class Call:
    function: str
    method: str
    path: str                    # col segnaposto "{}" al posto delle variabili
    request: str | None = None   # il modello che l'app manda
    response: str | None = None  # il modello che l'app legge
    notes: list[str] = field(default_factory=list)


def _template(kotlin_path: str) -> str:
    return re.sub(r"\$\{[^}]+\}|\$\w+", "{}", kotlin_path)


def app_calls() -> list[Call]:
    source = (DATA / "Api.kt").read_text(encoding="utf-8")
    source = re.sub(r"//[^\n]*", "", source)
    calls: list[Call] = []
    heads = list(re.finditer(r"\n\s*(?:private\s+)?(?:suspend\s+)?(?:inline\s+)?fun\s+(?:<[^>]+>\s*)?(\w+)\s*\(", source))
    for i, head in enumerate(heads):
        name = head.group(1)
        close = _balanced(source, head.end() - 1)
        params = {}
        for p in _split_top(source[head.end():close]):
            pm = re.match(r"\s*(\w+)\s*:\s*([^=]+)", p)
            if pm:
                params[pm.group(1)] = _inner_type(pm.group(2))
        rest = source[close + 1: heads[i + 1].start() if i + 1 < len(heads) else len(source)]
        ret = re.match(r"\s*:\s*([^=\n{]+)", rest)
        returns = _inner_type(ret.group(1)) if ret else "Unit"
        if name in {"get", "post", "decode", "send", "errorText"}:
            continue

        def body_type(expr: str, params=params) -> str | None:
            em = re.search(r"encodeToString\(\s*(\w+)\s*(\()?", expr)
            if not em:
                return None
            return em.group(1) if em.group(2) else params.get(em.group(1))

        for m in re.finditer(r'\bget(?:<([^>]+)>)?\(\s*"([^"]+)"', rest):
            calls.append(Call(name, "GET", _template(m.group(2)),
                              response=_inner_type(m.group(1)) if m.group(1) else returns))
        for m in re.finditer(r'\bpost(?:<([^,>]+),\s*([^>]+)>)?\(\s*"([^"]+)"\s*,\s*([^)]*\)?)', rest):
            if m.group(1):
                request, response = m.group(1).strip(), _inner_type(m.group(2))
            else:
                cm = re.match(r"(\w+)\s*(\()?", m.group(4).strip())
                request = (cm.group(1) if cm.group(2) else params.get(cm.group(1))) if cm else None
                response = returns
            calls.append(Call(name, "POST", _template(m.group(3)), request=request, response=response))
        for m in re.finditer(r'(decode(?:<([^>]+)>)?\(\s*)?send\(\s*"(\w+)"\s*,\s*"([^"]+)"\s*,\s*([^\n]*)', rest):
            response = None
            if m.group(1):
                response = _inner_type(m.group(2)) if m.group(2) else returns
            calls.append(Call(name, m.group(3), _template(m.group(4)),
                              request=body_type(m.group(5)), response=response))
        for m in re.finditer(r'"\$base(/[^"]+)"', rest):
            calls.append(Call(name, "GET", _template(m.group(1))))
    return calls


# ── Lo schema del backend ─────────────────────────────────────────────────

SPEC = app.openapi()


def _route(method: str, template: str) -> dict | None:
    """L'operazione nello schema; {} se la rotta c'è ma lo schema non la mostra
    (include_in_schema=False, come l'inizio del giro con Google); None se non c'è."""
    wanted = "/api" + template
    for path, ops in SPEC["paths"].items():
        if re.sub(r"\{[^}]+\}", "{}", path) == wanted and method.lower() in ops:
            return ops[method.lower()]
    # Le rotte fuori dallo schema le cerca il router, come per una richiesta vera:
    # da FastAPI 0.16x `app.routes` non elenca più quelle dei router inclusi.
    scope = {"type": "http", "method": method, "path": wanted.replace("{}", "1"),
             "root_path": "", "path_params": {}, "headers": [], "query_string": b""}
    if any(route.matches(scope)[0] == Match.FULL for route in app.routes):
        return {}
    return None


def _resolve(schema: dict) -> dict:
    """Segue $ref, e da `X | None` tiene X."""
    while True:
        if "$ref" in schema:
            schema = SPEC["components"]["schemas"][schema["$ref"].rsplit("/", 1)[1]]
        elif "anyOf" in schema or "oneOf" in schema:
            options = [s for s in schema.get("anyOf", schema.get("oneOf")) if s.get("type") != "null"]
            if len(options) != 1:
                return {}
            schema = options[0]
        elif "allOf" in schema and len(schema["allOf"]) == 1:
            schema = schema["allOf"][0]
        else:
            return schema


def _object(schema: dict) -> dict:
    """Lo schema dell'oggetto, anche dentro una lista."""
    schema = _resolve(schema)
    while schema.get("type") == "array":
        schema = _resolve(schema.get("items", {}))
    return schema


def _json_schema(holder: dict | None) -> dict | None:
    content = (holder or {}).get("content", {}).get("application/json")
    return content.get("schema") if content else None


def _missing(model: str, schema: dict, models: dict, where: str, seen: set) -> list[str]:
    """I campi del modello dell'app che lo schema non ha, anche nei modelli dentro."""
    if model not in models or (model, where) in seen:
        return []
    seen.add((model, where))
    schema = _object(schema)
    props = schema.get("properties")
    if props is None:          # un dict libero, o un tipo che lo schema non descrive
        return []
    problems = []
    for f in models[model]:
        if f.serial not in props:
            if f"{where}: {model}.{f.serial}" not in ALLOWED_GAPS:
                problems.append(f"{where}: {model}.{f.serial} non c'è nello schema")
        elif f.type in models:
            problems += _missing(f.type, props[f.serial], models, f"{where}.{f.serial}", seen)
    return problems


# ── I test ────────────────────────────────────────────────────────────────

MODELS = kotlin_models()
CALLS = app_calls()


def test_the_parser_sees_the_whole_app():
    # Se il modo di scrivere Api.kt cambia e il parser non vede più niente, il
    # test passerebbe senza controllare: almeno quello che c'è oggi.
    assert len(CALLS) >= 75, [c.function for c in CALLS]
    assert {"Tournament", "Registration", "Round", "Standing", "AppNotification"} <= MODELS.keys()
    assert any(c.path == "/tournaments/{}/pairings/{}/player-result" and c.method == "PATCH" for c in CALLS)


@pytest.mark.parametrize("call", CALLS, ids=lambda c: f"{c.method} {c.path}")
def test_every_app_call_exists_with_the_fields_it_uses(call):
    route = _route(call.method, call.path)
    assert route is not None, f"{call.function}: {call.method} /api{call.path} non c'è nel backend"

    problems = []
    if not route:              # una rotta fuori dallo schema: basta che ci sia
        return
    if call.request in MODELS:
        schema = _json_schema(route.get("requestBody"))
        assert schema is not None, f"{call.function}: il backend non vuole un corpo JSON per {call.request}"
        problems += _missing(call.request, schema, MODELS, f"richiesta {call.request}", set())
        sent = {f.serial for f in MODELS[call.request]}
        required = set(_object(schema).get("required", []))
        problems += [f"richiesta {call.request}: manca {name}, obbligatorio" for name in sorted(required - sent)]
    if call.response in MODELS:
        responses = route.get("responses", {})
        schema = next((s for code in ("200", "201") if (s := _json_schema(responses.get(code)))), None)
        assert schema is not None, f"{call.function}: nessuno schema per la risposta {call.response}"
        problems += _missing(call.response, schema, MODELS, f"risposta {call.response}", set())
    assert not problems, f"{call.function} ({call.method} /api{call.path}):\n" + "\n".join(problems)
