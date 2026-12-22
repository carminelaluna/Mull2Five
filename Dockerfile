# ── Fase 1: build del frontend ─────────────────────────────
# Le pagine si costruiscono qui dentro: il deploy parte dal repository, dove
# frontend/dist non c'è (è in .gitignore).
FROM node:20-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# L'indirizzo pubblico finisce nelle pagine (og:image, canonical) al momento
# della build, non dopo: Render passa le variabili d'ambiente del servizio come
# argomenti di build, quindi qui arriva la SITE_URL di prod o dello staging.
# Vuota, vite.config.js usa l'indirizzo di Render.
ARG SITE_URL
RUN npm run build

# ── Fase 2: backend, che serve anche le pagine ─────────────
FROM python:3.12-slim

# FORWARDED_ALLOW_IPS: davanti c'è il proxy di Render, che dice se la richiesta
# era in HTTPS (X-Forwarded-Proto). L'indirizzo di chi visita NON si prende da
# qui, perché l'inizio di X-Forwarded-For lo scrive chi visita: i limiti contano
# su core/visitor.py.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FRONTEND_DIST=/app/frontend/dist \
    FORWARDED_ALLOW_IPS=*

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential curl postgresql-client \
    && rm -rf /var/lib/apt/lists/*

# Le versioni esatte, le stesse provate dalla CI (docs/hosting.md, "Aggiornare le
# librerie"): prima ogni deploy prendeva le ultime uscite quel giorno.
COPY requirements.lock ./
RUN pip install --no-cache-dir --require-hashes -r requirements.lock

COPY backend ./backend
COPY alembic.ini ./
COPY migrations ./migrations
COPY --from=frontend /frontend/dist ./frontend/dist
# I dizionari: le notifiche del browser le scrive il server (services/browser_push.py).
COPY frontend/locales ./frontend/locales
COPY scripts ./scripts

EXPOSE 8000

# Il database si prepara prima, in un passo a sé: se le migrazioni falliscono o
# restano ad aspettare un lock, il `&&` impedisce l'accensione e il contenitore
# esce con un errore. Render allora dice "deploy fallito" e tiene su la versione
# di prima — invece di scaricare a terra una porta che non si apre (29/09/2026)
# o un sito acceso con lo schema sbagliato (23/09/2026).
# Render assegna la porta in $PORT; con docker-compose resta la 8000.
# --no-access-log: gli indirizzi richiesti contengono i link di reset della password.
CMD ["sh", "-c", "python -m backend.app.prepara_database && exec uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000} --no-access-log"]
