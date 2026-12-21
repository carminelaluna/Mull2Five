"""Ogni errore che il server manda a una pagina si legge in tutte le lingue.

Il sito traduce la frase intera, o quella coi segnaposto se dentro c'è un numero o
un nome (`core/problems.py`). Una f-string in `detail` arriverebbe già composta e
resterebbe in italiano: per quello qui è un errore.
"""
import ast
import json
from pathlib import Path

import pytest

from backend.app.core.problems import FieldProblem, Problem
from backend.app.core.validation import readable

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "backend/app"
RAISED = {"HTTPException": 1, "Problem": 1, "ProviderError": 0, "FieldProblem": 0, "ValueError": 0}
# Codici che il sito trasforma nella sua frase (`session.js`), non testi da leggere.
CODES = {"altro_google", "gia_collegato", "disattivato", "rifiutato", "stato", "non_verificata"}
# Le vede solo chi usa un'API o un indirizzo sbagliato, mai una pagina.
NOT_ON_A_PAGE = {"Not Found"}


def _phrases(node: ast.AST) -> list[str | None]:
    """Le frasi scritte lì; None per una composta sul momento."""
    if isinstance(node, ast.Constant):
        return [node.value] if isinstance(node.value, str) else []
    if isinstance(node, ast.IfExp):
        return _phrases(node.body) + _phrases(node.orelse)
    return [None] if isinstance(node, ast.JoinedStr | ast.BinOp) else []


def server_errors() -> dict[str | None, str]:
    found: dict[str | None, str] = {}
    for path in sorted(APP.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            values: list[ast.AST] = []
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") in RAISED:
                at = RAISED[node.func.id]
                values = node.args[at:at + 1] + [k.value for k in node.keywords if k.arg == "detail"]
            elif isinstance(node, ast.Dict):
                values = [v for k, v in zip(node.keys, node.values, strict=True)
                          if isinstance(k, ast.Constant) and k.value == "detail"]
            for phrase in (p for value in values for p in _phrases(value)):
                found.setdefault(phrase, f"{path.name}:{node.lineno}")
    return found


def test_no_error_is_put_together_on_the_spot():
    assert server_errors().get(None) is None, "usa Problem o FieldProblem, coi segnaposto"


@pytest.mark.parametrize("language", ["en", "es", "fr", "de"])
def test_every_error_is_translated(language):
    known = json.loads((ROOT / f"frontend/locales/{language}.json").read_text("utf-8"))
    phrases = {p: where for p, where in server_errors().items() if p and p not in CODES | NOT_ON_A_PAGE}
    assert len(phrases) > 200
    assert {p: where for p, where in phrases.items() if p not in known} == {}


def test_an_error_with_a_number_is_whole_for_the_app_and_in_pieces_for_the_site():
    problem = Problem(409, "Al massimo {n} profili per account", n=5)
    assert (problem.detail, problem.text, problem.params) == (
        "Al massimo 5 profili per account", "Al massimo {n} profili per account", {"n": "5"})
    error = FieldProblem("«{domanda}»: servono almeno due scelte", domanda="Taglia {M}")
    assert str(error) == "«Taglia {M}»: servono almeno due scelte"
    [seen] = readable([{"type": "value_error", "loc": ("body", 0), "ctx": {"error": error}}])
    assert (seen["label"], seen["text"], seen["params"]) == ("", error.text, {"domanda": "Taglia {M}"})
