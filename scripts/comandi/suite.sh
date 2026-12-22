#!/usr/bin/env bash
# suite.sh sqlite|postgres — I test del server in parti insieme (PARTS, di solito 8), e le
# migrazioni. Lo lanciano "m2f test", sotto WSL, e la CI. Stampa il totale e solo gli errori.
set -u
cd "$(dirname "$0")/../.."
py=${PYTHON:-./.venv/bin/python}; parts=${PARTS:-8}; kind=${1:-sqlite}
out=$(mktemp -d /tmp/m2f_suite.XXXXXX); box=""
export SECRET_KEY=ci-test-secret-key-32-chars-long!!
clean() { kill $(jobs -p) 2>/dev/null; [ -n "$box" ] && docker stop "$box" >/dev/null 2>&1; }
trap clean EXIT; trap 'exit 130' INT TERM

if [ "$kind" = postgres ]; then
  # Un database usa e getta, in memoria, su una porta libera a caso.
  box=$(docker run -d --rm --name "m2f-suite-$$" -e POSTGRES_PASSWORD=postgres -p 127.0.0.1::5432 \
    --tmpfs /var/lib/postgresql/data postgres:16-alpine -c fsync=off -c max_connections=400) || exit 1
  for _ in $(seq 60); do docker exec "$box" pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1 && break; sleep 1; done
  url=postgresql+psycopg://postgres:postgres@$(docker port "$box" 5432 | head -1)
  for i in $(seq 0 $((parts - 1))) migrazioni; do docker exec "$box" createdb -U postgres "t$i" || exit 1; done
  schema=$url/tmigrazioni
else
  schema=sqlite:///$out/migrazioni.db
fi

# I file più grandi per primi, uno per parte a turno: le parti finiscono quasi insieme.
mapfile -t files < <(ls -S tests/test_*.py)
for i in $(seq 0 $((parts - 1))); do
  mine=(); for j in "${!files[@]}"; do [ $((j % parts)) = "$i" ] && mine+=("${files[$j]}"); done
  ( [ "$kind" = postgres ] && export DATABASE_URL=$url/t$i
    $py -m pytest -q --tb=short -p no:cacheprovider "${mine[@]}" > "$out/$i.log" 2>&1; echo $? > "$out/$i.rc" ) &
done
# Come in CI: il database passa anche dall'avvio, che crea gli indici.
( export DATABASE_URL=$schema
  { $py -m alembic upgrade head && $py -c "from backend.app.db import create_all; create_all()" && $py -m alembic check; } \
    > "$out/migrazioni.log" 2>&1; echo $? > "$out/migrazioni.rc" ) &
wait

bad=0
for rc in "$out"/*.rc; do
  [ "$(cat "$rc")" = 0 ] && continue
  bad=1; log=${rc%.rc}.log
  # In CI il log intero: dopo, quel computer non c'è più.
  [ -n "${CI:-}" ] && { cat "$log"; continue; }
  grep -hE '^(FAILED|ERROR|E  )' "$log" | cut -c1-220 | head -20 | grep . || tail -8 "$log"
done
count() { cat "$out"/[0-9]*.log | grep -oE "[0-9]+ $1" | awk '{n += $1} END {print n + 0}'; }
total="$(count passed) passati, $(count failed) falliti, $(count skipped) saltati, migrazioni $([ "$(cat "$out/migrazioni.rc")" = 0 ] && echo a posto || echo ROTTE)"
echo "$total"
[ $bad = 0 ] && rm -rf "$out" || echo "I log interi, in WSL: $out"
exit $bad
