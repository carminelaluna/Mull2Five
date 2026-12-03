"""
L'indirizzo di chi visita il sito (core/visitor.py): è quello su cui si contano
i tentativi di accesso. Su Render vale solo quello scritto da Cloudflare.
"""
import pytest
from starlette.requests import Request

from backend.app.core.config import get_settings
from backend.app.core.limiter import limiter
from backend.app.core.visitor import visitor_ip
from backend.app.routers.public_api import _key_or_ip

LOGIN_LIMIT = 10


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
