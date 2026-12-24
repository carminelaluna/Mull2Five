"""
browser_server.py — L'API per le prove nel browser (frontend/suite), con un database usa e getta.

È l'applicazione vera, con tre differenze che stanno solo qui: le email non partono e si
possono rileggere, Scryfall non risponde mai, e un account può diventare admin. Non è un
file di test, e il sito non lo importa: queste porte sul sito vero non esistono.

    python tests/browser_server.py [porta]
"""
import os
import sys
import tempfile

# Una cartella nuova ogni volta: il database nasce vuoto e non si cancella niente.
DATABASE = os.path.join(tempfile.mkdtemp(prefix="m2f_suite_"), "browser.db")
os.environ.update({
    "DATABASE_URL": f"sqlite:///{DATABASE}", "SECRET_KEY": "suite-secret-key-at-least-32-chars-long!", "APP_ENV": "test",
    "PASSWORD_HASH_ROUNDS": "1000", "EMAIL_ASYNC": "false", "SMTP_HOST": "email.finta", "SMTP_FROM": "prove@example.com",
})
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx  # noqa: E402
import uvicorn  # noqa: E402

from backend.app.db import SessionLocal  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.models import User, UserRole  # noqa: E402
from backend.app.services import email as mailer  # noqa: E402

SENT: list[dict] = []


def _keep(message, _mailbox) -> None:
    text = message.get_body(("plain",)).get_content()
    SENT.append({"to": message["To"], "subject": message["Subject"], "text": text})


def _offline(url, *args, **kwargs):
    raise httpx.ConnectError("Nelle prove non si esce in rete")


mailer._deliver = _keep
httpx.get = httpx.post = _offline


@app.get("/api/suite/mail")
def sent_mail(to: str) -> list[dict]:
    return [mail for mail in SENT if mail["to"] == to]


@app.post("/api/suite/admin")
def make_admin(email: str) -> dict:
    with SessionLocal() as db:
        db.query(User).filter(User.email == email).one().role = UserRole.ADMIN
        db.commit()
    return {}


# Le due porte in cima, o le prenderebbe prima un'altra rotta.
app.router.routes[:0] = [app.router.routes.pop(), app.router.routes.pop()]

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else 8010, log_level="warning", access_log=False)
