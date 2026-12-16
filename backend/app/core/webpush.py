"""
Web Push (VAPID): come si parla con un browser iscritto alle notifiche.

- `python -m backend.app.core.webpush genkeys` fa le chiavi da mettere su Render.
- `send_push(subscription, payload)` manda una notifica cifrata per quel browser:
  Apple, Google o Mozilla la consegnano senza poterla leggere.

Senza chiavi non parte niente e il sito non offre il pulsante. Cosa mandare e a
chi lo decide services/browser_push.py.
"""
from __future__ import annotations

import base64
import json
import logging
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from pywebpush import WebPushException, webpush

from backend.app.core.config import get_settings

logger = logging.getLogger(__name__)

# Un telefono spento al momento dell'invio la riceve quando si riaccende, entro un
# giorno. Il valore di pywebpush è zero: chi non è raggiungibile subito la perde.
TTL_SECONDS = 24 * 3600
# I servizi che consegnano le notifiche dei browser. L'indirizzo lo manda il
# browser, quindi chiunque può scriverne uno: il server chiama solo questi.
PUSH_HOSTS = ("fcm.googleapis.com", "jmt17.google.com", "push.apple.com",
              "push.services.mozilla.com", "notify.windows.com")


def push_enabled() -> bool:
    s = get_settings()
    return bool(s.vapid_public_key and s.vapid_private_key)


def public_key() -> str | None:
    return get_settings().vapid_public_key


def is_push_service(endpoint: str) -> bool:
    """L'indirizzo è di un servizio di notifiche vero, in HTTPS e sulla porta solita."""
    try:
        parts = urlsplit(endpoint)
        host, port = parts.hostname or "", parts.port
    except ValueError:
        return False
    return (parts.scheme == "https" and port in (None, 443) and not parts.username
            and any(host == known or host.endswith(f".{known}") for known in PUSH_HOSTS))


def _subject() -> str:
    """A chi scrivere se le notifiche danno problemi. Apple rifiuta gli indirizzi
    che non esistono: senza un VAPID_SUBJECT vale quello del sito."""
    s = get_settings()
    if s.vapid_subject:
        return s.vapid_subject.strip()
    return s.site_url.rstrip("/") if s.site_url.startswith("https://") else "https://mull2five.it"


def send_push(subscription_info: dict, payload: dict) -> str:
    """Manda una notifica: 'sent', 'gone' (il browser non c'è più) o 'error'."""
    try:
        webpush(
            subscription_info=subscription_info,
            data=json.dumps(payload, ensure_ascii=False),
            vapid_private_key=(get_settings().vapid_private_key or "").strip(),
            vapid_claims={"sub": _subject()},
            ttl=TTL_SECONDS,
            headers={"Urgency": "high"},
            timeout=10,
        )
        return "sent"
    except WebPushException as exc:
        status = getattr(exc.response, "status_code", None)
        if status in (404, 410):
            return "gone"
        logger.warning("Web push: risposta %s da %s", status, urlsplit(subscription_info["endpoint"]).hostname)
        return "error"
    except Exception as exc:  # noqa: BLE001 — una notifica persa non ferma le altre
        logger.warning("Web push: invio non riuscito (%s)", type(exc).__name__)
        return "error"


def generate_vapid_keys() -> dict[str, str]:
    """Una coppia di chiavi nel formato che vogliono il browser e pywebpush."""
    def encoded(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    key = ec.generate_private_key(ec.SECP256R1())
    return {
        "public_key": encoded(key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)),
        "private_key": encoded(key.private_numbers().private_value.to_bytes(32, "big")),
    }


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "genkeys":
        keys = generate_vapid_keys()
        print("VAPID_PUBLIC_KEY=" + keys["public_key"])
        print("VAPID_PRIVATE_KEY=" + keys["private_key"])
    else:
        print("Uso: python -m backend.app.core.webpush genkeys")
