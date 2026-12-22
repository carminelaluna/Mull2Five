"""
recipients.py — A chi il sito può scrivere per email.

Solo a chi ha dimostrato che l'indirizzo è suo (services/email_confirmation.py).
Chi organizza iscrive anche persone che su Mull2Five non sono mai entrate, al
banco o da un file, e chi si registra può scrivere l'indirizzo di un altro: senza
conferma il sito manderebbe posta a gente che non l'ha chiesta.

Agli altri partono solo le email dell'account: l'invito ad aprirlo quando vengono
iscritti al banco, il link di conferma, la password dimenticata. Il resto lo
trovano nella campanella.
"""
from collections.abc import Iterable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backend.app.models import Registration, User


def reachable_users(users: Iterable["User"]) -> list["User"]:
    return [user for user in users
            if user and user.email_confirmed and not user.email.endswith(".invalid")]


def reachable(registrations: Iterable["Registration"]) -> list["Registration"]:
    """Le iscrizioni di chi si può avvisare per email."""
    return [reg for reg in registrations if reachable_users([reg.player])]
