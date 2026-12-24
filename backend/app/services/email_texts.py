"""
email_texts.py — Le email nella lingua di chi le riceve.

La frase italiana è la chiave, come nel sito, ma i dizionari sono altri
(backend/app/email_texts/): quelli del sito li scarica il browser, e queste frasi
non le mostra mai. Ogni testo passa da `say("…")`, scritto lì dov'è: un test
raccoglie le frasi dal codice e controlla che ci siano in tutte le lingue.
"""
import json
import logging
import re
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backend.app.models import User

logger = logging.getLogger(__name__)
DICTIONARIES = Path(__file__).resolve().parents[1] / "email_texts"
Say = Callable[..., str]


@lru_cache(maxsize=8)
def _dictionary(language: str) -> dict[str, str]:
    try:
        return json.loads((DICTIONARIES / f"{language}.json").read_text(encoding="utf-8"))
    except OSError:
        logger.error("Traduzioni delle email %s non trovate: partono in italiano", language)
        return {}


def speak(language: str | None) -> Say:
    """`say(frase, nome=valore)` in quella lingua. Vuota è l'italiano."""
    known = _dictionary(language) if language and language != "it" else {}

    def say(text: str, **values: object) -> str:
        # Una passata sola: un nome di torneo con dentro "{luogo}" resta com'è.
        return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m[1], m[0])), known.get(text, text))
    return say


def speak_to(user: "User") -> Say:
    return speak(user.language)
