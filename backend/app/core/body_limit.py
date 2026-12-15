"""
body_limit.py — Quanto può essere grande una richiesta.

Il sito ha 512 MB di memoria e il corpo di una richiesta ci entra tutto: qualcuna
da 30 MB insieme lo fermava. Qui non si caricano file: la più grande è un CSV da
incollare, e due megabyte bastano per migliaia di righe.
"""
from fastapi import HTTPException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_BODY_BYTES = 2 * 1024 * 1024
TOO_LARGE = "Richiesta troppo grande: al massimo 2 MB"


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, max_bytes: int = MAX_BODY_BYTES) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > self.max_bytes:
            await JSONResponse({"detail": TOO_LARGE}, status_code=413)(scope, receive, send)
            return
        received = 0
        started = refused = False

        async def counted() -> Message:
            # Chi manda a pezzi la grandezza non la dichiara: si conta arrivando.
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > self.max_bytes:
                raise HTTPException(status_code=413, detail=TOO_LARGE)
            return message

        async def answer(message: Message) -> None:
            # Attraverso gli altri middleware quell'errore arriva incartato, e la
            # risposta diventerebbe un 400 qualsiasi: il perché lo si dice qui.
            nonlocal started, refused
            if refused:
                return
            if received > self.max_bytes and not started:
                refused = True
                await JSONResponse({"detail": TOO_LARGE}, status_code=413)(scope, receive, send)
                return
            started = True
            await send(message)

        await self.app(scope, counted, answer)
