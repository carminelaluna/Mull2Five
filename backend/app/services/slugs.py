"""
slugs.py — Il pezzo di indirizzo di negozi, manifestazioni e circuiti.

Un posto solo: la colonna è più corta del nome che i moduli accettano, e un
nome lungo non lasciava creare niente (16/12/2026).
"""
import re
import unicodedata
from collections.abc import Collection

from sqlalchemy import select
from sqlalchemy.orm import InstrumentedAttribute, Session


def slugify(name: str, fallback: str, limit: int) -> str:
    """Il nome come sta in un indirizzo, tagliato a `limit` caratteri. Le lettere
    accentate perdono l'accento: "Città di Forlì" era `citt-di-forl`."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", name.casefold()) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:limit].rstrip("-") or fallback


def unique_slug(name: str, column: InstrumentedAttribute, db: Session, fallback: str,
                reserved: Collection[str] = ()) -> str:
    """Uno slug libero in `column`: se è preso, o riservato, prende un numero in coda."""
    limit = column.type.length
    base = slug = slugify(name, fallback, limit)
    n = 1
    while slug in reserved or db.scalar(select(column).where(column == slug)):
        n += 1
        tail = f"-{n}"
        slug = base[:limit - len(tail)].rstrip("-") + tail
    return slug
