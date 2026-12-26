"""
security.py — Password, token di accesso e permessi.

Le password: PBKDF2-SHA256 della libreria standard, nello stesso formato di
passlib ($pbkdf2-sha256$giri$sale$hash, base64 con "." al posto di "+"), così
gli hash già salvati restano validi. Al login un hash con meno giri di quelli
attuali si rifà (password_needs_rehash).

I token: JWT HS256 con PyJWT. Portano la versione dei token dell'utente (tv):
cambiare password o uscire da tutti i dispositivi la aumenta, e i token vecchi
smettono di valere prima della scadenza.
"""
import base64
import hashlib
import hmac
import os
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.limiter import GENERAL_LIMIT, allow
from backend.app.core.visitor import visitor_ip
from backend.app.db import get_db
from backend.app.models import User, UserRole

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")
HASH_SCHEME = "pbkdf2-sha256"


# ── Password ─────────────────────────────────────────────────────────────

def _ab64_encode(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii").rstrip("=").replace("+", ".")


def _ab64_decode(text: str) -> bytes:
    text = text.replace(".", "+")
    return base64.b64decode(text + "=" * (-len(text) % 4))


def hash_password(password: str) -> str:
    rounds = get_settings().password_hash_rounds
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)
    return f"${HASH_SCHEME}${rounds}${_ab64_encode(salt)}${_ab64_encode(digest)}"


def _parse_hash(password_hash: str) -> tuple[int, bytes, bytes] | None:
    parts = password_hash.split("$")
    if len(parts) != 5 or parts[1] != HASH_SCHEME:
        return None
    try:
        return int(parts[2]), _ab64_decode(parts[3]), _ab64_decode(parts[4])
    except ValueError:
        return None


def verify_password(password: str, password_hash: str | None) -> bool:
    parsed = _parse_hash(password_hash or "")
    if parsed is None:
        return False
    rounds, salt, expected = parsed
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds, dklen=len(expected))
    return hmac.compare_digest(digest, expected)


def password_needs_rehash(password_hash: str | None) -> bool:
    parsed = _parse_hash(password_hash or "")
    return parsed is not None and parsed[0] < get_settings().password_hash_rounds


# ── Token ────────────────────────────────────────────────────────────────

# PyJWT rifiuta un token il cui `iat` sia anche solo un millesimo avanti
# all'orologio che lo rilegge. Fra l'emissione e la verifica l'orologio puo'
# correggersi all'indietro, e la sessione appena aperta viene respinta. Per la
# RFC 7519 `iat` e' informativo — la scadenza qui la fanno `exp` e `tv` — quindi
# concediamo lo scarto che chiunque concede.
SCARTO_OROLOGIO = timedelta(seconds=60)


def create_access_token(user: User) -> str:
    settings = get_settings()
    expires = datetime.now(UTC) + timedelta(minutes=settings.access_token_minutes)
    payload = {"sub": str(user.id), "email": user.email, "role": user.role, "pid": user.public_id or "",
               "tv": user.token_version or 0, "iat": datetime.now(UTC), "exp": expires}
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def create_reset_token(user: User) -> str:
    """Token monouso per il reset password — scade in 30 minuti."""
    settings = get_settings()
    expires = datetime.now(UTC) + timedelta(minutes=30)
    payload = {"sub": str(user.id), "purpose": "password-reset", "tv": user.token_version or 0, "exp": expires}
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def verify_reset_token(token: str) -> tuple[int, int] | None:
    """(user_id, versione dei token) se il token di reset è valido, altrimenti None."""
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=["HS256"], leeway=SCARTO_OROLOGIO)
        if payload.get("purpose") != "password-reset":
            return None
        return int(payload.get("sub", "0")), int(payload.get("tv", 0))
    except (jwt.PyJWTError, ValueError):
        return None


def create_email_change_token(user: User, new_email: str) -> str:
    """Il link che conferma la nuova email: arriva alla casella nuova, vale 24 ore.
    Porta anche l'email di adesso, così dopo il cambio non vale più."""
    settings = get_settings()
    expires = datetime.now(UTC) + timedelta(hours=24)
    payload = {"sub": str(user.id), "purpose": "email-change", "old": user.email, "new": new_email, "exp": expires}
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def verify_email_change_token(token: str) -> tuple[int, str, str] | None:
    """(user_id, email di prima, email nuova) se il link è valido, altrimenti None."""
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=["HS256"], leeway=SCARTO_OROLOGIO)
        if payload.get("purpose") != "email-change":
            return None
        return int(payload.get("sub", "0")), str(payload["old"]), str(payload["new"])
    except (jwt.PyJWTError, ValueError, KeyError):
        return None


def create_email_confirm_token(user: User) -> str:
    """Il link che conferma l'email della registrazione, valido 7 giorni. Porta
    l'indirizzo: se intanto l'account ne ha un altro, non vale più."""
    settings = get_settings()
    expires = datetime.now(UTC) + timedelta(days=7)
    payload = {"sub": str(user.id), "purpose": "email-confirm", "email": user.email, "exp": expires}
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def verify_email_confirm_token(token: str) -> tuple[int, str] | None:
    """(user_id, email) se il link è valido, altrimenti None."""
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=["HS256"], leeway=SCARTO_OROLOGIO)
        if payload.get("purpose") != "email-confirm":
            return None
        return int(payload.get("sub", "0")), str(payload["email"])
    except (jwt.PyJWTError, ValueError, KeyError):
        return None


def _session_claims(token: str) -> tuple[int, int] | None:
    """(user_id, versione dei token) di una sessione, o None se il token non vale."""
    try:
        payload = jwt.decode(token, get_settings().secret_key, algorithms=["HS256"], leeway=SCARTO_OROLOGIO)
        if payload.get("purpose"):   # un token di reset non apre la sessione
            return None
        return int(payload.get("sub", "0")), int(payload.get("tv", 0))
    except (jwt.PyJWTError, ValueError):
        return None


def account_or_ip(request: Request) -> str:
    """Su cosa contare le richieste di chi è già entrato: l'account, e senza un
    token valido l'indirizzo. Mai per accesso e registrazione: con tanti account
    si avrebbero tanti tentativi (lì vale l'indirizzo, core/limiter.py)."""
    claims = _session_claims(request.headers.get("Authorization", "").removeprefix("Bearer "))
    return f"account:{claims[0]}" if claims else visitor_ip(request)


async def within_general_limit(request: Request) -> None:
    """Il limite di ogni rotta (`dependencies` dell'app, in main.py). Un account ha un
    conto solo. Chi non è entrato ne ha uno per tipo di pagina: cento telefoni in sala
    sono un indirizzo, e chiedono tutti gli abbinamenti due volte al minuto."""
    who = account_or_ip(request)
    page = () if who.startswith("account:") else (request.scope["route"].path,)
    if not allow(GENERAL_LIMIT, "general", who, *page):
        raise HTTPException(429, "Troppe richieste in poco tempo: aspetta un minuto e riprova.")


def get_current_user(
    request: Request, token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)
) -> User:
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Accesso non valido o scaduto: accedi di nuovo",
        headers={"WWW-Authenticate": "Bearer"},
    )
    claims = _session_claims(token)
    if not claims:
        raise credentials_error
    user_id, version = claims
    user = db.get(User, user_id)
    if not user or not user.is_active or version != (user.token_version or 0):
        raise credentials_error
    # Un genitore agisce per il profilo che gestisce: iscriverlo, pagarlo,
    # consegnarne la lista. Vale solo per i suoi profili.
    acting = request.headers.get("X-Act-As")
    if acting:
        profile = db.get(User, int(acting)) if acting.isdigit() else None
        if not profile or profile.guardian_id != user.id or not profile.is_active:
            raise HTTPException(status_code=403, detail="Non gestisci questo profilo")
        return profile
    return user


def get_optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    """Chi chiama, se è collegato: per le pagine pubbliche che allo staff mostrano
    di più. Un token scaduto vale come non averlo: la pagina si apre lo stesso."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    try:
        return get_current_user(request, token, db)
    except HTTPException:
        return None


def signup_role(requested: str) -> str:
    """Il ruolo con cui nasce un account: chi si registra sceglie se gioca o se
    organizza. Admin non si diventa mai da qui."""
    return UserRole.ORGANIZER if requested == UserRole.ORGANIZER else UserRole.PLAYER


def require_organizer(user: User = Depends(get_current_user)) -> User:
    if user.role not in {UserRole.ORGANIZER, UserRole.ADMIN}:
        raise HTTPException(status_code=403, detail="Serve un account da organizzatore")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Serve un account da amministratore")
    return user
