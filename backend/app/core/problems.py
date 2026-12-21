"""
problems.py — Un errore con dentro un numero o un nome, che il sito sa tradurre.

`detail` è la frase intera in italiano, quella dell'app; `text` e `params` la
stessa a pezzi, coi segnaposto: è la chiave dei dizionari (`errorText` in
frontend/js/session.js). Con una f-string la frase arrivava già composta, e nelle
altre lingue restava in italiano. Lo controlla `tests/test_error_translations.py`.
"""
from fastapi import HTTPException


class Problem(HTTPException):
    def __init__(self, status_code: int, text: str, **params: object):
        self.text, self.params = text, {key: str(value) for key, value in params.items()}
        super().__init__(status_code=status_code, detail=text.format(**self.params))


class FieldProblem(ValueError):
    """Lo stesso per i validatori dei moduli (Pydantic), che alzano un ValueError."""

    def __init__(self, text: str, **params: object):
        self.text, self.params = text, {key: str(value) for key, value in params.items()}
        super().__init__(text.format(**self.params))
