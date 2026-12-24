"""
route_coverage.py — Un plugin di pytest: quali rotte e quali righe hanno provato i test.

Lo accende ".\\m2f collaudo" (suite.sh con REPORT): alla fine scrive in ROUTES_OUT, per ogni
rotta, quante volte ha risposto con ogni codice, e le righe di backend/app mai eseguite.
"""
import json
import os
import sys

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend", "app") + os.sep
_lines: dict[str, set[int]] = {}
_routes: dict[str, dict[str, int]] = {}
_monitor = sys.monitoring


def _line(code, number):
    if code.co_filename.startswith(APP):
        _lines.setdefault(code.co_filename[len(APP):], set()).add(number)
    return _monitor.DISABLE     # ogni riga si conta una volta sola: così non rallenta


_monitor.use_tool_id(_monitor.COVERAGE_ID, "collaudo")
_monitor.register_callback(_monitor.COVERAGE_ID, _monitor.events.LINE, _line)
_monitor.set_events(_monitor.COVERAGE_ID, _monitor.events.LINE)


def pytest_configure(config):
    from fastapi import routing

    original = routing.APIRoute.handle

    async def handle(self, scope, receive, send):
        async def counted(message):
            if message["type"] == "http.response.start":
                answers = _routes.setdefault(f"{scope['method']} {self.path_format}", {})
                answers[str(message["status"])] = answers.get(str(message["status"]), 0) + 1
            await send(message)
        return await original(self, scope, receive, counted)

    routing.APIRoute.handle = handle


def _all_lines(code) -> set[int]:
    found = {line for *_, line in code.co_lines() if line}
    for constant in code.co_consts:
        if hasattr(constant, "co_lines"):
            found |= _all_lines(constant)
    return found


def pytest_unconfigure(config):
    from backend.app.main import app

    total = {}
    for folder, _, files in os.walk(APP):
        for name in files:
            if name.endswith(".py"):
                path = os.path.join(folder, name)
                with open(path, encoding="utf-8") as source:
                    total[path[len(APP):]] = sorted(_all_lines(compile(source.read(), path, "exec")))
    with open(os.environ["ROUTES_OUT"], "w", encoding="utf-8") as out:
        json.dump({
            "routes": _routes, "lines": {name: sorted(found) for name, found in _lines.items()}, "total": total,
            "all": [f"{method.upper()} {path}" for path, methods in app.openapi()["paths"].items() for method in methods],
        }, out)
