"""
L'indirizzo di chi visita il sito (core/visitor.py): è quello su cui si contano
i tentativi di accesso. Su Render vale solo quello scritto da Cloudflare.

In negozio quell'indirizzo è uno per tutti, il Wi-Fi: i limiti devono lasciar
passare una sala piena, e chi è già entrato si conta per account.
"""
import time

import pytest
from starlette.requests import Request

from backend.app import security
from backend.app.core.config import get_settings
from backend.app.core.limiter import limiter
from backend.app.core.visitor import visitor_ip
from backend.app.routers.public_api import _key_or_ip
from backend.app.security import account_or_ip

LOGIN_LIMIT = 60
LOGIN_LIMIT_10_MINUTES = 100
SHOP = {"CF-Connecting-IP": "203.0.113.7"}


def _request(headers: dict[str, str], client: str = "10.0.0.1") -> Request:
    raw = [(name.lower().encode(), value.encode()) for name, value in headers.items()]
    return Request({"type": "http", "headers": raw, "client": (client, 1234)})


@pytest.fixture
def on_render(monkeypatch):
    monkeypatch.setattr(get_settings(), "render", True)


@pytest.fixture
def limits_on(monkeypatch):
    """I limiti accesi, con il conto da zero prima e dopo."""
    limiter.reset()
    monkeypatch.setattr(limiter, "enabled", True)
    yield
    limiter.reset()


def _wrong_login(client, number: int, headers: dict[str, str]) -> int:
    # Ogni volta un'email diversa: così non scatta il blocco per email.
    payload = {"email": f"guess{number}@example.com", "password": "not-the-password"}
    return client.post("/api/auth/login", json=payload, headers=headers).status_code


def test_a_made_up_address_does_not_restart_the_login_count(client, on_render, limits_on):
    statuses = [
        _wrong_login(client, n, {"CF-Connecting-IP": "203.0.113.7", "X-Forwarded-For": f"198.51.100.{n}, 203.0.113.7"})
        for n in range(LOGIN_LIMIT + 1)
    ]
    assert statuses == [401] * LOGIN_LIMIT + [429]


def test_two_visitors_have_two_counts(client, on_render, limits_on):
    for n in range(LOGIN_LIMIT + 1):
        _wrong_login(client, n, {"CF-Connecting-IP": "203.0.113.7"})
    assert _wrong_login(client, 99, {"CF-Connecting-IP": "203.0.113.7"}) == 429
    assert _wrong_login(client, 99, {"CF-Connecting-IP": "203.0.113.8"}) == 401


def test_without_the_cloudflare_address_the_last_hop_counts(on_render):
    """Il primo della lista lo scrive il visitatore, l'ultimo il proxy."""
    assert visitor_ip(_request({"X-Forwarded-For": "198.51.100.1, 203.0.113.7"})) == "203.0.113.7"
    assert visitor_ip(_request({"X-Forwarded-For": "198.51.100.2, 203.0.113.7"})) == "203.0.113.7"
    assert visitor_ip(_request({})) == "10.0.0.1"


def test_outside_render_the_headers_do_not_count(monkeypatch):
    """Senza Cloudflare davanti quelle intestazioni può scriverle chiunque."""
    monkeypatch.setattr(get_settings(), "render", False)
    made_up = {"CF-Connecting-IP": "203.0.113.7", "X-Forwarded-For": "198.51.100.1"}
    assert visitor_ip(_request(made_up, client="127.0.0.1")) == "127.0.0.1"


def test_an_ipv6_home_is_one_visitor(on_render):
    """Chi ha IPv6 ha miliardi di indirizzi: conta la rete di casa, non l'indirizzo."""
    first = visitor_ip(_request({"CF-Connecting-IP": "2001:db8:1:2::1"}))
    assert visitor_ip(_request({"CF-Connecting-IP": "2001:db8:1:2:aaaa:bbbb:cccc:dddd"})) == first
    assert visitor_ip(_request({"CF-Connecting-IP": "2001:db8:1:3::1"})) != first


def test_the_public_api_counts_by_key_and_otherwise_by_address(on_render):
    address = {"CF-Connecting-IP": "203.0.113.7", "X-Forwarded-For": "198.51.100.1"}
    assert _key_or_ip(_request({**address, "X-API-Key": "m2f_key"})) == "m2f_key"
    assert _key_or_ip(_request(address)) == "203.0.113.7"


def _new_account(client, number: int) -> dict[str, str]:
    """Le intestazioni di un account nuovo, registrato dal Wi-Fi del negozio."""
    response = client.post("/api/auth/register", headers=SHOP, json={
        "email": f"shop{number}@example.com", "password": "Password123!", "display_name": f"Player {number}",
    })
    assert response.status_code == 201, response.text
    return {**SHOP, "Authorization": f"Bearer {response.json()['access_token']}"}


def test_thirty_people_sign_up_from_the_shop_in_a_minute(client, on_render, limits_on):
    for number in range(30):
        _new_account(client, number)


def test_waiting_a_minute_is_not_enough_to_keep_guessing(client, on_render, limits_on, monkeypatch):
    """Largo nel minuto, stretto nel tempo: chi prova password non ci guadagna."""
    statuses = [_wrong_login(client, n, SHOP) for n in range(LOGIN_LIMIT)]
    now = time.time
    monkeypatch.setattr(time, "time", lambda: now() + 61)
    statuses += [_wrong_login(client, 100 + n, SHOP) for n in range(LOGIN_LIMIT_10_MINUTES - LOGIN_LIMIT + 1)]
    assert statuses == [401] * LOGIN_LIMIT_10_MINUTES + [429]


def test_a_full_room_can_use_google(client, on_render, limits_on):
    for _ in range(40):
        assert client.post("/api/auth/google/start", headers=SHOP, json={}).status_code != 429


def test_people_on_the_same_wifi_do_not_share_the_session_count(client, on_render, limits_on):
    first, second = _new_account(client, 1), _new_account(client, 2)
    for _ in range(30):
        assert client.post("/api/auth/refresh", headers=first).status_code == 200
    assert client.post("/api/auth/refresh", headers=first).status_code == 429
    assert client.post("/api/auth/refresh", headers=second).status_code == 200


def test_an_account_is_one_whatever_its_token(client, on_render):
    """Un token nuovo non fa ripartire il conto, e due account non lo dividono."""
    first, second = _new_account(client, 1), _new_account(client, 2)
    renewed = client.post("/api/auth/refresh", headers=first).json()["access_token"]
    counted_on = account_or_ip(_request(first))
    assert account_or_ip(_request({**SHOP, "Authorization": f"Bearer {renewed}"})) == counted_on
    assert account_or_ip(_request(second)) != counted_on != visitor_ip(_request(SHOP))


def test_a_made_up_token_counts_by_address(on_render):
    assert account_or_ip(_request({**SHOP, "Authorization": "Bearer made.up.token"})) == "203.0.113.7"
    assert account_or_ip(_request(SHOP)) == "203.0.113.7"


def test_a_full_room_reads_the_same_page(client, on_render, limits_on):
    """Cento telefoni che chiedono gli abbinamenti due volte al minuto, e poi ricaricano."""
    for _ in range(300):
        assert client.get("/api/games", headers=SHOP).status_code != 429


# ── Il limite generale: vale per ogni indirizzo dell'API ─────────────────────

def test_one_account_has_one_count_for_the_whole_site(client, on_render, limits_on, monkeypatch):
    """Cambiare pagina non fa ripartire il conto, e sullo stesso Wi-Fi gli altri continuano."""
    greedy, neighbour = _new_account(client, 1), _new_account(client, 2)
    monkeypatch.setattr(security, "GENERAL_LIMIT", "4/minute")
    pages = ["/api/notifications/unread", "/api/games", "/api/tournaments", "/api/games", "/api/tournaments"]
    assert [client.get(page, headers=greedy).status_code for page in pages] == [200] * 4 + [429]
    assert client.get("/api/games", headers=neighbour).status_code == 200
    assert client.get("/api/games", headers=SHOP).status_code == 200


def test_who_is_not_logged_in_is_counted_by_page_and_not_by_tournament(client, on_render, limits_on, monkeypatch):
    """Una sala guarda pagine diverse; un programma che prova tutti i numeri è una pagina sola."""
    monkeypatch.setattr(security, "GENERAL_LIMIT", "4/minute")
    statuses = [client.get(f"/api/tournaments/{number}", headers=SHOP).status_code for number in range(1, 6)]
    assert statuses == [404] * 4 + [429]
    assert client.get("/api/games", headers=SHOP).status_code == 200


def test_the_general_limit_says_what_to_do(client, on_render, limits_on, monkeypatch):
    monkeypatch.setattr(security, "GENERAL_LIMIT", "1/minute")
    client.get("/api/games", headers=SHOP)
    assert "aspetta un minuto" in client.get("/api/games", headers=SHOP).json()["detail"]
