"""
carico.py — Quante persone insieme regge il sito, su una copia chiusa in questo computer.

Lo lancia "m2f carico", sotto WSL. Il sito gira nell'immagine di produzione con la CPU e la
memoria di Render, il database accanto, e questo programma fa i telefoni: ognuno chiede le
stesse cose, con lo stesso ritmo, della pagina e dell'app. La rete dei container non esce su
internet e il .env non si legge: nessuna email, nessun pagamento, nessun avviso può partire.
"""
import argparse
import asyncio
import hashlib
import json
import multiprocessing
import os
import random
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import aiohttp
import psycopg

ROOT = Path(__file__).resolve().parents[2]
OUT = Path.home() / ".cache/m2f-carico"   # non in /tmp: WSL la svuota quando si spegne
# Una prova alla volta: due insieme si rubano il processore, e i tempi si gonfiano.
NET, DB, SITE, FAR = "m2f-carico-rete", "m2f-carico-db", "m2f-carico-sito", "m2f-carico-lontano"
IMAGE, PG_IMAGE, DATA_IMAGE = "m2f-carico-sito", "postgres:17-alpine", "m2f-carico-dati"
SECRET = "chiave-solo-per-la-prova-di-carico-0000"   # vale solo nella copia
PASSWORD = "carico-di-prova"                          # la stessa di semina.py
WORKERS = 6            # processi del generatore
WARM, WINDOW = 5, 45   # secondi scartati all'inizio, e secondi misurati
PATIENCE = 30          # dopo tanto chi aspetta ha già rinunciato


def pace() -> int:
    """Quanto va veloce il computer adesso: i millisecondi di una password. A batteria sono quattro volte tanti."""
    times = []
    for _ in range(3):
        began = time.perf_counter()
        hashlib.pbkdf2_hmac("sha256", b"prova", b"sale" * 4, 200_000)
        times.append(time.perf_counter() - began)
    return round(min(times) * 1000)


def same_pace(patience: int = 0) -> int:
    now, reference = pace(), int((OUT / "passo.txt").read_text())
    while now > 1.4 * reference and patience:   # dopo una prova pesante il processore si deve raffreddare
        time.sleep(20)
        now, patience = pace(), patience - 1
    if now > 1.4 * reference:
        sys.exit(f"Il computer va più piano di quando hai preparato la prova ({now} ms contro {reference}): "
                 "i numeri non varrebbero. È a batteria, o c'è altro che lavora?")
    return now


# ── I container ───────────────────────────────────────────────

def docker(*args: str, check: bool = True) -> str:
    done = subprocess.run(["docker", *args], capture_output=True, text=True)
    if check and done.returncode:
        sys.exit(f"docker {args[0]}: {done.stderr.strip()[-600:]}")
    return done.stdout.strip()


def address(name: str) -> str:
    return docker("inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", name)


def cgroup(name: str) -> Path:
    return Path(f"/sys/fs/cgroup/system.slice/docker-{docker('inspect', '-f', '{{.Id}}', name)}.scope")


def pg() -> psycopg.Connection:
    return psycopg.connect(host=address(DB), user="postgres", password="prova", dbname="m2f-carico", autocommit=True,
                           application_name="misura")


def environment(host: str) -> dict[str, str]:
    """Tutto quello che il sito della prova sa: le variabili di render.yaml che non sono segreti."""
    return {
        "APP_ENV": "production", "RENDER": "true", "SECRET_KEY": SECRET, "ENABLED_GAMES": "mtg",
        "DATABASE_URL": f"postgresql+psycopg://postgres:prova@{host}:5432/m2f-carico",
        "DB_POOL_SIZE": "5", "DB_MAX_OVERFLOW": "5", "PAYMENT_SANDBOX_MOCK": "false", "ONLINE_PAYMENTS_ENABLED": "false",
    }


def flags(values: dict[str, str]) -> list[str]:
    return [part for key, value in values.items() for part in ("-e", f"{key}={value}")]


def clean() -> None:
    names = docker("ps", "-aq", "--filter", "name=^m2f-carico-").split()
    if names:
        docker("rm", "-f", "-v", *names)
    docker("network", "rm", NET, check=False)


def remove() -> None:
    clean()
    docker("rmi", DATA_IMAGE, IMAGE, check=False)
    (OUT / "dati.json").unlink(missing_ok=True)


def start_db(image: str) -> None:
    docker("run", "-d", "--name", DB, "--network", NET, "--cpus", "2", "--memory", "1g", "--shm-size", "256m",
           "-e", "POSTGRES_PASSWORD=prova", "-e", "POSTGRES_DB=m2f-carico", "-e", "PGDATA=/dati-pg", image, "-c", "max_connections=100")
    for _ in range(120):
        try:
            return pg().close()
        except psycopg.OperationalError:
            time.sleep(0.25)
    sys.exit("Il database della prova non parte: docker logs " + DB)


def prepare() -> None:
    clean()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "passo.txt").write_text(str(pace()))
    print("Costruisco l'immagine di produzione…", flush=True)
    # Solo i file che git conosce: niente .env, e niente copie di lavoro da mandare a Docker per minuti.
    subprocess.run(f"git ls-files -z | tar --null --ignore-failed-read -cf - -T - | docker build -q -t {IMAGE} - >/dev/null",
                   shell=True, cwd=ROOT, check=True)
    docker("network", "create", "--internal", NET)
    start_db(PG_IMAGE)
    print("Riempio il database…", flush=True)
    docker("run", "--rm", "--network", NET, *flags(environment(DB)), "-v", f"{OUT}:/dati",
           "-v", f"{ROOT}/scripts/carico/semina.py:/app/semina.py:ro", IMAGE,
           "sh", "-c", "python -m backend.app.prepara_database && python semina.py /dati/dati.json")
    with pg() as db:
        db.execute("VACUUM ANALYZE")
    # Il database pieno diventa un'immagine: ogni prova ne accende una copia nuova.
    docker("stop", DB)
    docker("commit", DB, DATA_IMAGE)
    docker("rm", "-v", DB)
    print("Pronto.")


def start(args: argparse.Namespace, warm: list[tuple]) -> str:
    """Il sito acceso da capo, sul database com'era: una prova non eredita niente da quella prima."""
    same_pace(patience=9)
    docker("rm", "-f", "-v", SITE, FAR, DB, check=False)
    start_db(DATA_IMAGE)
    if args.ritardo:
        docker("run", "-d", "--name", FAR, "--network", NET, "-v", f"{Path(__file__).resolve()}:/app/scripts/carico/carico.py:ro",
               IMAGE, "python", "scripts/carico/carico.py", "lontano", "--ritardo", str(args.ritardo))
    values = environment(FAR if args.ritardo else DB) | {"WEB_CONCURRENCY": str(args.processi)}
    if args.connessioni:
        values |= {"DB_POOL_SIZE": str(args.connessioni), "DB_MAX_OVERFLOW": "0"}
    # Si accende con più CPU, per non aspettare: il limite vero arriva prima della misura.
    docker("run", "-d", "--name", SITE, "--network", NET, "--cpus", str(max(4, args.cpu)), "--memory", f"{args.memoria}m",
           "--memory-swap", f"{args.memoria}m", *flags(values), IMAGE)
    base = f"http://{address(SITE)}:8000"

    async def ready() -> None:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as http:
            for _ in range(60):
                try:
                    async with http.get(f"{base}/health") as reply:
                        if (await reply.json())["status"] == "ok":
                            break
                except (aiohttp.ClientError, TimeoutError):
                    await asyncio.sleep(0.5)
            else:
                sys.exit("Il sito della prova non parte: docker logs " + SITE)
            for _ in range(5 * args.processi):   # le prime richieste preparano le query
                for _, kind, method, path, token, _, _ in warm:
                    async with http.request(method, base + path, headers={"Authorization": f"Bearer {token}"}) as reply:
                        if reply.status != 200:
                            sys.exit(f"{kind} {path}: {reply.status} {(await reply.text())[:200]}")
    asyncio.run(ready())
    docker("update", "--cpus", str(args.cpu), SITE)
    time.sleep(1)
    return base


async def far(delay_ms: float) -> None:
    """Un database lontano: ogni pezzo arriva con mezzo giro di ritardo per verso, senza cambiare ordine."""
    async def pump(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        queue: asyncio.Queue = asyncio.Queue()

        async def deliver() -> None:
            while (item := await queue.get())[1]:
                await asyncio.sleep(max(0, item[0] - time.monotonic()))
                writer.write(item[1])
            writer.close()
        task = asyncio.create_task(deliver())
        while data := await reader.read(65536):
            queue.put_nowait((time.monotonic() + delay_ms / 2000, data))
        queue.put_nowait((0, b""))
        await task

    async def accept(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        there, back = await asyncio.open_connection(DB, 5432)
        await asyncio.gather(pump(reader, back), pump(there, writer), return_exceptions=True)
    async with await asyncio.start_server(accept, "0.0.0.0", 5432) as server:
        await server.serve_forever()


# ── Chi chiede cosa, e quando ─────────────────────────────────
# Una richiesta è (secondo, tipo, metodo, indirizzo, gettone, IP, corpo).

def ip_of(n: int) -> str:
    return f"10.{n >> 16 & 255}.{n >> 8 & 255}.{n & 255}"


def every(period: float, end: float, *request) -> list[tuple]:
    first = random.uniform(0, period)
    return [(first + k * period, *request) for k in range(int((end - first) // period) + 1)]


def console(event: dict, ip: str, at: float = 0) -> list[tuple]:
    base = f"/api/tournaments/{event['id']}"
    return [(at, f"regia {name or 'torneo'}", "GET", base + (f"/{name}" if name else ""), event["organizer"], ip, None)
            for name in ("rounds", "", "my-role", "deck-checks", "standings", "bracket")]


def opening(event: dict, token: str, ip: str, at: float) -> list[tuple]:
    """Chi apre «Le mie iscrizioni», con grafica e script già sul telefono."""
    return [(at, "apri pagina", "GET", "/my-registrations.html", token, ip, None),
            (at + 0.2, "apri iscrizioni", "GET", "/api/tournaments/me/registrations", token, ip, None),
            (at + 0.2, "apri campanella", "GET", "/api/notifications/unread", token, ip, None),
            (at + 0.4, "apri abbinamenti", "GET", f"/api/tournaments/{event['id']}/my-pairings", token, ip, None)]


def everyday(events: list[dict], args: argparse.Namespace, end: float) -> list[tuple]:
    """La sala durante un turno."""
    requests, person = [], 0
    for room, event in enumerate(events):
        here = f"172.16.0.{room + 1}"
        for token in event["players"]:
            person += 1
            ip = here if args.wifi else ip_of(person)
            requests += every(30, end, "abbinamenti", "GET", f"/api/tournaments/{event['id']}/my-pairings", token, ip, None)
            requests += every(90, end, "campanella", "GET", "/api/notifications/unread", token, ip, None)
        if not args.senza_regia:
            first = random.uniform(0, 4)
            for tick in range(int((end - first) // 4) + 1):
                requests += console(event, here, first + tick * 4)
            requests += every(10, end, "schermo", "GET", f"/api/tournaments/{event['id']}/public-display", "", here, None)
    return requests


def results(event: dict, spread: float) -> list[tuple]:
    """Fine turno: a ogni tavolo uno segna, e dieci secondi dopo l'altro conferma."""
    requests, score = [], {"match_wins_a": 2, "match_wins_b": 1, "draws": 0}
    for pairing, a, b in event["tables"]:
        at, path = random.uniform(0, spread), f"/api/tournaments/{event['id']}/pairings/{pairing}/player-result"
        requests += [(at, "segna", "PATCH", path, event["players"][a], ip_of(a), score),
                     (at + 10, "conferma", "POST", path + "/confirm", event["players"][b], ip_of(b), None)]
    return requests


def sample(event: dict) -> list[tuple]:
    """Una richiesta per tipo: per scaldare il sito e per misurare quanto costano."""
    token, ip = event["players"][0], "10.0.0.1"
    return [(0, "abbinamenti", "GET", f"/api/tournaments/{event['id']}/my-pairings", token, ip, None),
            (0, "campanella", "GET", "/api/notifications/unread", token, ip, None),
            (0, "schermo", "GET", f"/api/tournaments/{event['id']}/public-display", "", ip, None),
            *opening(event, token, ip, 0)[:2], *console(event, ip)]


# ── Il generatore ─────────────────────────────────────────────

def headers_of(token: str, ip: str) -> dict[str, str]:
    return {"CF-Connecting-IP": ip, "Accept-Encoding": "gzip"} | ({"Authorization": f"Bearer {token}"} if token else {})


async def fire(base: str, requests: list[tuple], began: float) -> tuple[list, float]:
    done, late = [], 0.0
    # Il proxy di Render tiene aperte le connessioni e le riusa: anche qui, senza un tetto.
    connector = aiohttp.TCPConnector(limit=0, keepalive_timeout=4)
    async with aiohttp.ClientSession(connector=connector, auto_decompress=False,
                                     timeout=aiohttp.ClientTimeout(total=PATIENCE)) as http:
        async def ask(at, kind, method, path, token, ip, body) -> None:
            try:
                async with http.request(method, base + path, headers=headers_of(token, ip), json=body) as reply:
                    size, status = len(await reply.read()), reply.status
            except TimeoutError:
                size, status = 0, f"nessuna risposta in {PATIENCE} s"
            except aiohttp.ClientError as error:
                size, status = 0, type(error).__name__
            done.append((kind, at, time.time() - began - at, status, size))
        tasks = set()
        for request in requests:
            wait = began + request[0] - time.time()
            if wait > 0:
                await asyncio.sleep(wait)
            else:
                late = max(late, -wait)
            task = asyncio.create_task(ask(*request))
            tasks.add(task)
            task.add_done_callback(tasks.discard)
        while tasks:
            await asyncio.wait(tasks)
    return done, late


def worker(base: str, requests: list[tuple], began: float, pipe) -> None:
    import uvloop
    cpu = time.process_time()
    done, late = uvloop.run(fire(base, requests, began))
    pipe.send((done, late, (time.process_time() - cpu) / (time.time() - began)))


class Watch:
    """CPU, memoria e connessioni, una volta al secondo, letti da fuori del container."""

    def __init__(self) -> None:
        self.groups = {name: cgroup(name) for name in (SITE, DB)}
        self.db = pg()
        self.rows: list[tuple] = []

    def cpu(self, name: str) -> float:
        return int((self.groups[name] / "cpu.stat").read_text().split()[1]) / 1e6

    def look(self) -> None:
        try:
            memory = int((self.groups[SITE] / "memory.current").read_text()) / 1048576
            busy, waiting, total = self.db.execute(
                "SELECT count(*) FILTER (WHERE state = 'active'), count(*) FILTER (WHERE state LIKE 'idle in%'), count(*) FROM pg_stat_activity "
                "WHERE datname = 'm2f-carico' AND application_name <> 'misura'").fetchone()
            self.rows.append((time.time(), self.cpu(SITE), self.cpu(DB), memory, busy, waiting, total))
        except (OSError, psycopg.Error):
            pass   # container morto: lo dice "acceso"

    def summary(self, since: float, until: float) -> dict:
        rows = [row for row in self.rows if since - 1 <= row[0] <= until + 1]
        if len(rows) < 2:
            return {}
        span = rows[-1][0] - rows[0][0]
        return {"cpu_sito": round((rows[-1][1] - rows[0][1]) / span, 2), "cpu_db": round((rows[-1][2] - rows[0][2]) / span, 2),
                "memoria_mb": round(max(row[3] for row in self.rows)), "connessioni": max(row[6] for row in rows),
                "al_lavoro": round(sum(row[4] for row in rows) / len(rows), 1),   # stanno facendo una query
                "prese_e_ferme": round(sum(row[5] for row in rows) / len(rows), 1)}   # le tiene una richiesta che non le usa


def percentile(values: list[float], share: float) -> int:
    values = sorted(values)
    return round(values[min(len(values) - 1, int(len(values) * share))] * 1000) if values else 0


def measure(name: str, base: str, requests: list[tuple], args: argparse.Namespace,
            window: tuple[float, float] = (WARM, WARM + WINDOW), watch: bool = True) -> dict:
    """`window` è il pezzo che conta. Un picco comincia da zero, e si guarda finché è smaltito."""
    requests = sorted(requests, key=lambda request: request[0])
    began = time.time() + 1.5
    pipes = []
    for n in range(WORKERS):
        ours, theirs = multiprocessing.Pipe(duplex=False)
        multiprocessing.Process(target=worker, args=(base, requests[n::WORKERS], began, theirs), daemon=True).start()
        pipes.append(ours)
    eyes = Watch() if watch else None
    answers = []
    while pipes:
        for pipe in list(pipes):
            if pipe.poll():
                answers.append(pipe.recv())
                pipes.remove(pipe)
        if eyes:
            eyes.look()
        time.sleep(1)
    done = [row for answer in answers for row in answer[0] if window[0] <= row[1] < window[1]]
    seconds = window[1] - window[0]
    kinds = defaultdict(list)
    for row in done:
        kinds[row[0]].append(row)
    bad = Counter(str(row[3]) for row in done if row[3] != 200)
    in_time = sum(row[3] == 200 and row[1] + row[2] <= window[1] for row in done)
    finished = max((row[1] + row[2] for row in done), default=0)
    until = window[1] if window[0] else max(window[1], finished)
    row = {
        "prova": name, "cpu": args.cpu, "processi": args.processi, "ritardo_ms": args.ritardo,
        "chieste_s": round(len(done) / seconds, 1), "servite_s": round(in_time / seconds, 1),
        **{f"p{int(share * 100)}": percentile([r[2] for r in done], share) for share in (0.5, 0.95, 0.99)},
        "errori_%": round(100 * sum(bad.values()) / max(1, len(done)), 2), "errori": dict(bad),
        **(eyes.summary(began + window[0], began + until) if eyes else {}),
        "generatore_cpu": round(max(answer[2] for answer in answers), 2),
        "generatore_ritardo_ms": round(1000 * max(answer[1] for answer in answers)),
        "finita_dopo_s": round(finished, 1),
        "tipi": {kind: {"n": len(rows), "p50": percentile([r[2] for r in rows], 0.5), "p95": percentile([r[2] for r in rows], 0.95),
                        "kb": round(sum(r[4] for r in rows) / len(rows) / 1024, 1)} for kind, rows in sorted(kinds.items())},
    }
    # Le tre soglie del piano: regge bene, regge a fatica, si rompe.
    if row["errori_%"] > 1 or row["p95"] > 3000 or in_time < 0.95 * len(done):
        row["esito"] = "SI ROMPE"
    else:
        row["esito"] = "bene" if not bad and row["p95"] < 1000 and row.get("cpu_sito", 0) < 0.8 * args.cpu else "a fatica"
    row["passo_ms"] = same_pace()   # rallentato durante la prova: si ferma, e la riga non si scrive
    if watch:
        row["acceso"] = docker("inspect", "-f", "{{.State.Running}} {{.State.OOMKilled}}", SITE) == "true false"
    with (OUT / "risultati.jsonl").open("a", encoding="utf-8") as out:
        out.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"\n{name}  [{args.cpu} CPU, {args.processi} proc., db +{args.ritardo} ms]")
    print("  " + "  ".join(f"{key}={value}" for key, value in row.items()
                           if key not in {"prova", "cpu", "processi", "ritardo_ms", "tipi"}))
    print("  " + " | ".join(f"{kind}: {v['n']}× p50 {v['p50']} p95 {v['p95']} ({v['kb']} KB)" for kind, v in row["tipi"].items()),
          flush=True)
    return row


# ── Le prove ──────────────────────────────────────────────────

def rooms(args: argparse.Namespace, data: dict, players: int) -> list[dict]:
    """Tanti giocatori su args.tornei tornei: il gruppo giusto, tagliato se serve una misura di mezzo."""
    size = -(-players // args.tornei)
    group = next(n for n in sorted(int(name) for name in data if name.isdigit()) if n >= size)
    events = data[f"{group}-staff" if args.staff else str(group)][:args.tornei]
    if group != size:
        print(f"  tornei da {group}, con {size} telefoni accesi ciascuno")
    return [event | {"players": event["players"][:size]} for event in events]


def step(args: argparse.Namespace, data: dict, players: int) -> dict:
    events = rooms(args, data, players)
    base = start(args, sample(events[0]))
    marks = [word for word, on in (("Wi-Fi unico", args.wifi), ("senza Regia", args.senza_regia), ("senza referti", args.staff)) if on]
    return measure(", ".join([f"{players} giocatori su {len(events)} tornei", *marks]),
                   base, everyday(events, args, WARM + WINDOW), args)


def costs(args: argparse.Namespace, data: dict) -> None:
    """Quanta CPU costa una richiesta di ogni tipo, una alla volta."""
    rows = [(name, *request) for name in args.gruppi.split(",") for request in sample(data[name][0])]
    base = start(args, [row[1:] for row in rows])
    # Lo stesso giocatore che corregge il suo referto: si può ripetere quanto si vuole.
    rows += [(name, *results(data[name][0], 0)[0]) for name in args.gruppi.split(",")]
    rows.append(("-", 0, "accesso", "POST", "/api/auth/login", "", "", {"email": "p1.100.0@example.com", "password": PASSWORD}))
    eyes = Watch()

    async def ask() -> None:
        async with aiohttp.ClientSession(auto_decompress=False) as http:
            for name, _, kind, method, path, token, _, body in rows:
                before, times, size, until = (eyes.cpu(SITE), eyes.cpu(DB)), [], 0, time.monotonic() + 1.5
                while time.monotonic() < until or len(times) < 5:
                    began = time.monotonic()
                    ip = ip_of(random.randrange(1 << 24))   # un indirizzo solo finirebbe nei limiti
                    async with http.request(method, base + path, headers=headers_of(token, ip), json=body) as reply:
                        size = len(await reply.read())
                        if reply.status != 200:
                            sys.exit(f"{kind} {path}: {reply.status}")
                    times.append(time.monotonic() - began)
                row = {"gruppo": name, "tipo": kind, "cpu_ms": round(1000 * (eyes.cpu(SITE) - before[0]) / len(times), 2),
                       "db_ms": round(1000 * (eyes.cpu(DB) - before[1]) / len(times), 2),
                       "p50": percentile(times, 0.5), "kb": round(size / 1024, 1), "n": len(times)}
                with (OUT / "costi.jsonl").open("a", encoding="utf-8") as out:
                    out.write(json.dumps(row) + "\n")
                print("  {gruppo:>10} {tipo:<17} sito {cpu_ms:>8} ms  db {db_ms:>7} ms  p50 {p50:>5} ms  {kb:>7} KB  ({n})"
                      .format(**row), flush=True)
    asyncio.run(ask())


def peak(args: argparse.Namespace, data: dict) -> None:
    kind, players = args.picco, args.giocatori[0]
    events = rooms(args, data, players)
    base = start(args, sample(events[0]))
    everybody = [(event, n, token) for event in events for n, token in enumerate(event["players"])]
    if kind == "accesso":
        requests = [(random.uniform(0, args.durata), "accesso", "POST", "/api/auth/login", "", ip_of(k),
                     {"email": f"p{n + 1}.{event['label']}@example.com", "password": PASSWORD})
                    for k, (event, n, _) in enumerate(everybody)]
    elif kind == "pagina":
        requests = [request for k, (event, _, token) in enumerate(everybody)
                    for request in opening(event, token, ip_of(k), random.uniform(0, args.durata))]
    elif kind == "risultati":
        requests = results(events[0], args.durata)
    else:   # turno: i risultati ci sono tutti, e l'organizzatore genera il prossimo
        with pg() as db:
            db.execute("UPDATE pairings SET result = 'A', match_wins_a = 2, match_wins_b = 0 WHERE result = '' "
                       "AND round_id IN (SELECT id FROM rounds WHERE tournament_id = %s)", (events[0]["id"],))
        requests = [(20 if args.sotto_carico else 0, "genera turno", "POST", f"/api/tournaments/{events[0]['id']}/rounds",
                     events[0]["organizer"], "10.0.0.1", None)]
    if args.sotto_carico:
        requests += everyday(events, args, WARM + WINDOW)
    measure(f"picco {kind}: {players} giocatori" + (f" in {args.durata:g} s" if kind != "turno" else "")
            + (", sala accesa" if args.sotto_carico else ""),
            base, requests, args, (0, max(request[0] for request in requests) + 1))


def empty(args: argparse.Namespace, data: dict) -> None:
    """Lo stesso carico contro un server che risponde subito: se qui è veloce, il limite non è il generatore."""
    from aiohttp import web
    body = os.urandom(1500)

    async def answer(_request) -> web.Response:
        return web.Response(body=body)

    def serve() -> None:
        app = web.Application()
        app.router.add_route("*", "/{path:.*}", answer)
        web.run_app(app, host="127.0.0.1", port=18099, print=None, access_log=None)
    server = multiprocessing.Process(target=serve, daemon=True)
    server.start()
    time.sleep(1.5)
    measure("a vuoto", "http://127.0.0.1:18099", everyday(rooms(args, data, args.giocatori[0]), args, 25), args, (5, 25), watch=False)
    server.kill()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cosa", choices=["tutto", "prepara", "gradini", "costi", "picco", "vuoto", "variabili", "pulisci", "lontano"])
    parser.add_argument("--giocatori", type=lambda text: [int(n) for n in re.split(r"[ ,]+", text)], default=[100, 300, 1000, 3000, 10000])
    parser.add_argument("--tornei", type=int, default=10)
    parser.add_argument("--cpu", type=float, default=0.5)
    parser.add_argument("--memoria", type=int, default=512, help="MB")
    parser.add_argument("--processi", type=int, default=1)
    parser.add_argument("--connessioni", type=int, default=0, help="al database, per processo; 0 = 5 + 5 come in produzione")
    parser.add_argument("--ritardo", type=float, default=0, help="ms di andata e ritorno fino al database")
    parser.add_argument("--wifi", action="store_true", help="un indirizzo solo per tutta la sala")
    parser.add_argument("--senza-regia", action="store_true")
    parser.add_argument("--staff", action="store_true", help="tornei senza i referti dei giocatori")
    parser.add_argument("--gruppi", default="10,100,1000,1000-staff")
    parser.add_argument("--picco", choices=["accesso", "pagina", "risultati", "turno"], default="pagina")
    parser.add_argument("--durata", type=float, default=10, help="secondi in cui arrivano tutti")
    parser.add_argument("--sotto-carico", action="store_true")
    args = parser.parse_args()
    if args.cosa == "lontano":
        return asyncio.run(far(args.ritardo))
    if args.cosa == "pulisci":
        return remove()
    if args.cosa in {"prepara", "tutto"}:
        prepare()
    if args.cosa == "prepara":
        return None
    random.seed(1)
    data = json.loads((OUT / "dati.json").read_text(encoding="utf-8"))
    if args.cosa == "variabili":
        start(args, sample(data["10"][0]))
        return print("Variabili nel container:", *sorted(
            line.split("=")[0] for line in docker("exec", SITE, "env").splitlines() if "=" in line))
    if args.cosa == "costi":
        return costs(args, data)
    if args.cosa == "picco":
        return peak(args, data)
    if args.cosa == "vuoto":
        return empty(args, data)
    for players in args.giocatori:
        step(args, data, players)
    if args.cosa == "tutto":
        remove()
    return None


if __name__ == "__main__":
    main()
