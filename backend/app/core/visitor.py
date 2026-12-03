"""
visitor.py — L'indirizzo di chi visita il sito, uno solo per tutti gli usi:
limiti alle richieste (limiter.py) e conto dei visitatori (routers/site.py).

Su Render davanti c'è sempre Cloudflare, che scrive l'indirizzo vero in
CF-Connecting-IP e rifiuta le richieste in cui l'ha già scritto il visitatore
(provato sullo staging il 03/12/2026: 403). X-Forwarded-For invece comincia con
quello che manda il visitatore: solo l'ultimo indirizzo è del proxy.
"""
from ipaddress import IPv6Address, ip_address, ip_network

from fastapi import Request
from slowapi.util import get_remote_address

from backend.app.core.config import get_settings


def visitor_ip(request: Request) -> str:
    """L'indirizzo su cui contare. Una rete di casa IPv6 ha miliardi di
    indirizzi: si conta la rete (/64), come con IPv4 si conta il router."""
    address = _connecting_address(request)
    try:
        if isinstance(ip_address(address), IPv6Address):
            return str(ip_network(f"{address}/64", strict=False))
    except ValueError:
        pass
    return address


def _connecting_address(request: Request) -> str:
    if get_settings().render:
        last_hop = request.headers.get("x-forwarded-for", "").split(",")[-1]
        written_by_proxy = request.headers.get("cf-connecting-ip", "").strip() or last_hop.strip()
        if written_by_proxy:
            return written_by_proxy
    return get_remote_address(request)
