"""
csv_text.py — I file CSV che si aprono con un foglio di calcolo.

Excel e gli altri leggono come formula una cella che comincia con = + - @. I nomi
li scrive chi si registra: con un apostrofo davanti restano testo. Lo stesso
fanno i CSV scritti dal back-office (`csvCell` in organizer.js).
"""
import csv
from collections.abc import Iterable
from typing import Any


def plain_text(value: Any) -> Any:
    if isinstance(value, str) and value.lstrip(" ").startswith(("=", "+", "-", "@", "\t", "\r")):
        return f"'{value}"
    return value


class SafeWriter:
    """Come csv.writer, per tutto quello che contiene testi scritti da altri."""

    def __init__(self, file: Any, **options: Any) -> None:
        self._writer = csv.writer(file, **options)

    def writerow(self, row: Iterable[Any]) -> None:
        self._writer.writerow([plain_text(value) for value in row])
