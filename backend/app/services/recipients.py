"""
recipients.py — A chi il sito può scrivere per email.

Chi organizza iscrive anche persone che su Mull2Five non sono mai entrate: al
banco, o da un file. Il loro indirizzo l'ha scritto lui, e nessuno ha controllato
che sia di chi gioca. Fino al 22/12/2026 un account appena creato poteva iscrivere
trecento indirizzi e scrivere a tutti quello che voleva, dalle caselle del sito.

Ora a chi non ha mai aperto il suo account parte una sola email, l'invito ad
aprirlo quando viene iscritto al banco. Il resto lo trova nella campanella il
giorno che entra.
"""
from collections.abc import Iterable
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import object_session

from backend.app.models import UserIdentity

if TYPE_CHECKING:
    from backend.app.models import Registration, User


def reachable_users(users: Iterable["User"]) -> list["User"]:
    """Quelli che il loro account l'hanno aperto: con una password, o con Google."""
    users = [user for user in users if user and user.email and not user.email.endswith(".invalid")]
    without_password = [user.id for user in users if not user.password_hash]
    with_google = set(object_session(users[0]).scalars(
        select(UserIdentity.user_id).where(UserIdentity.user_id.in_(without_password))
    )) if without_password else set()
    return [user for user in users if user.password_hash or user.id in with_google]


def reachable(registrations: Iterable["Registration"]) -> list["Registration"]:
    """Le iscrizioni di chi si può avvisare per email."""
    registrations = list(registrations)
    ids = {user.id for user in reachable_users(reg.player for reg in registrations)}
    return [reg for reg in registrations if reg.player_id in ids]
