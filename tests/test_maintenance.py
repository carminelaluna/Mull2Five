"""
test_maintenance.py — Il sito chiuso per lavori (MAINTENANCE=true): le pagine e l'API
rispondono 503, mentre pagamenti, controlli e file restano raggiungibili.
"""
import asyncio

import pytest

from backend.app import main
from backend.app.core.config import get_settings


@pytest.fixture
def closed(tmp_path, monkeypatch):
    (tmp_path / "maintenance.html").write_text("<h1>Stiamo sistemando il sito</h1>", encoding="utf-8")
    monkeypatch.setattr(get_settings(), "frontend_dist", str(tmp_path))
    monkeypatch.setattr(get_settings(), "maintenance", True)


@pytest.mark.parametrize("path", ["/", "/events.html", "/event.html?id=abc", "/una/pagina/che-non-esiste", "/docs"])
def test_le_pagine_dicono_che_il_sito_e_chiuso(client, closed, path):
    page = client.get(path)
    assert page.status_code == 503
    assert "Stiamo sistemando il sito" in page.text
    assert int(page.headers["retry-after"]) > 0
    assert page.headers["cache-control"] in ("no-cache", "no-store")


@pytest.mark.parametrize("method,path", [("GET", "/api/games"), ("GET", "/api/tournaments"), ("POST", "/api/auth/login")])
def test_l_api_risponde_con_una_frase_da_mostrare(client, closed, method, path):
    answer = client.request(method, path)
    assert answer.status_code == 503
    assert answer.json() == {"detail": "Il sito è in manutenzione: riprova fra poco."}
    assert int(answer.headers["retry-after"]) > 0
    assert answer.headers["cache-control"] == "no-store"


def test_pagamenti_controlli_e_file_restano_aperti(client, closed):
    for path in main.OPEN_IN_MAINTENANCE:
        # Senza segreti configurati il webhook rifiuta la notifica finta: vuol dire che ci è arrivata.
        answer = client.request("POST" if path.startswith("/api/") else "GET", path)
        assert "manutenzione" not in answer.text and answer.status_code != 404, path
    assert client.get("/health").json()["status"] == "ok"
    for path in ("/robots.txt", "/sitemap.xml", "/.well-known/assetlinks.json", "/assets/app-1234.js", "/sw.js"):
        assert client.get(path).status_code != 503, path


def test_i_webhook_dei_pagamenti_sono_tutti_fra_gli_aperti():
    webhooks = {path for path in main.app.openapi()["paths"] if path.endswith("/webhook")}
    assert len(webhooks) == 2
    assert webhooks <= set(main.OPEN_IN_MAINTENANCE)


def test_spento_non_cambia_niente(client):
    assert get_settings().maintenance is False
    assert client.get("/api/games").status_code == 200


SWEEPERS = ["_waitlist_sweeper", "_hold_sweeper", "_reminder_sweeper", "_names_sweeper"]


@pytest.mark.parametrize("maintenance,expected", [(True, []), (False, SWEEPERS)])
def test_a_sito_chiuso_nessuno_perde_il_posto(monkeypatch, maintenance, expected):
    started = []

    def fake(name):
        async def sweeper(interval):
            started.append(name)
        return sweeper

    for name in SWEEPERS:
        monkeypatch.setattr(main, name, fake(name))
    monkeypatch.setattr(main, "create_all", lambda: None)
    monkeypatch.setattr(main, "finish_sending", lambda: None)
    monkeypatch.setattr(get_settings(), "maintenance", maintenance)

    async def start():
        async with main.lifespan(main.app):
            await asyncio.sleep(0)

    asyncio.run(start())
    assert started == expected
