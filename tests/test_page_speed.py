"""
test_page_speed.py — Quello che tiene veloci le pagine: cosa resta nel browser, e i
primi dati chiesti insieme agli script. Un indirizzo scritto diverso in due punti non
rompe niente a vista: il browser scarica due volte, e la pagina torna lenta.
"""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import get_settings
from backend.app.main import app
from backend.app.routers import site
from tests.test_tournament_links import _organizer, _tournament

FRONTEND = Path(__file__).resolve().parent.parent / "frontend"


@pytest.fixture
def dist(tmp_path, monkeypatch):
    (tmp_path / "event.html").write_text((FRONTEND / "event.html").read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(get_settings(), "frontend_dist", str(tmp_path))
    site._page_file.cache_clear()
    yield
    site._page_file.cache_clear()


def test_i_giochi_restano_nel_browser():
    assert TestClient(app).get("/api/games").headers["cache-control"] == "public, max-age=3600"


def test_la_pagina_del_torneo_chiede_subito_i_suoi_dati(client, dist):
    ref = _tournament(client, _organizer(client))["public_id"]
    page = client.get(f"/event.html?id={ref}")
    address = re.match(r"<([^>]+)>; rel=preload; as=fetch; crossorigin$", page.headers["link"])[1]
    assert client.get(address).json()["public_id"] == ref
    assert "/by-ref/${encodeURIComponent(params.get(param))}/detail" in (
        FRONTEND / "js/tournament-link.js").read_text(encoding="utf-8")
    assert page.headers["speculation-rules"] == '"/speculation-rules.json"'
    assert "link" not in client.get("/event.html").headers


def test_un_link_strano_non_esce_dall_intestazione(client, dist):
    link = client.get("/event.html", params={"id": 'x>; rel=preload\r\nSet-Cookie: a=b'}).headers["link"]
    assert link.count(">") == 1 and "\n" not in link and "Set-Cookie: " not in link


def test_i_primi_dati_hanno_l_indirizzo_che_usano_gli_script():
    config = (FRONTEND / "vite.config.js").read_text(encoding="utf-8")
    js = {name: (FRONTEND / "js" / name).read_text(encoding="utf-8")
          for name in ("home-play.js", "app.js", "decklists.js", "games.js", "circuits.js", "stores.js")}
    for address in ("/api/games", "/api/tournaments?status=published&days=90",
                    "/api/decklists/meta?days=30", "/api/decklists/meta?days=90",
                    "/api/seasons/public", "/api/organizations"):
        assert f"'{address}'" in config, address
    assert "fetch('/api/games')" in js["games.js"]
    assert "query = 'status=published&days=90'" in js["home-play.js"]
    assert "META_WINDOWS = [30," in js["app.js"]
    assert "DEFAULT_DAYS = 90" in js["decklists.js"]
    assert "publicGet('/seasons/public')" in js["circuits.js"]
    assert "publicGet(`/organizations${" in js["stores.js"]
