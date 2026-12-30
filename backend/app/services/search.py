"""La casella di ricerca del sito: ogni parola deve esserci, in un campo qualunque."""
from collections.abc import Callable

from sqlalchemy import ColumnElement

# Ogni parola è una condizione in più nella query: oltre queste non restringono niente.
MAX_WORDS = 8


def each_word(text: str, found: Callable[[str], ColumnElement[bool]]) -> list[ColumnElement[bool]]:
    """"modern lucca" trova il Modern che si gioca a Lucca: nessun campo le ha tutte e due."""
    return [found(word) for word in text.split()[:MAX_WORDS]]
