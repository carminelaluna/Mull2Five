#!/usr/bin/env bash
# librerie.sh guarda|applica — Rifà i due elenchi delle librerie in una copia, e dice cosa
# cambia. Lo lancia "m2f librerie", sotto WSL.
set -euo pipefail
export CUSTOM_COMPILE_COMMAND="vedi docs/hosting.md, Aggiornare le librerie"   # in testa agli elenchi
export PIP_DISABLE_PIP_VERSION_CHECK=1
cd "$(dirname "$0")/../.."
tool=~/.cache/m2f-lock; copy=$(mktemp -d); trap 'rm -rf "$copy"' EXIT
[ -x "$tool/bin/pip-compile" ] || { python3 -m venv "$tool"; "$tool/bin/pip" install -q pip-tools; }
cp pyproject.toml requirements.lock requirements-dev.lock "$copy"
( cd "$copy"
  "$tool/bin/pip-compile" -q --upgrade --strip-extras --generate-hashes -o requirements.lock pyproject.toml
  "$tool/bin/pip-compile" -q --upgrade --strip-extras --generate-hashes --allow-unsafe --extra dev -c requirements.lock -o requirements-dev.lock pyproject.toml ) 2>"$copy/errori" \
  || { tail -5 "$copy/errori"; exit 1; }
versions() { grep -oE '^[A-Za-z0-9._-]+==[^ ]+' "$1" | sed 's/==/ /' | sort -k1,1; }
changes=$(join -a1 -a2 -e '(manca)' -o 0,1.2,2.2 <(versions requirements-dev.lock) <(versions "$copy/requirements-dev.lock") \
  | awk '$2 != $3 {print "  " $1 ": " $2 " -> " $3}')
[ -n "$changes" ] || { echo "  Sono già tutte aggiornate."; exit 0; }
echo "$changes"
[ "${1:-guarda}" = applica ] || { echo "  Niente è cambiato. Per farlo: m2f librerie -Applica"; exit 0; }
cp "$copy/requirements.lock" "$copy/requirements-dev.lock" .
echo "  Elenchi riscritti. Le installo in .venv (anche dieci minuti, se è indietro)..."
./.venv/bin/pip install -q --require-hashes -r requirements-dev.lock
echo "  Fatto. Adesso: m2f test"
