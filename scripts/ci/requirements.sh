#!/usr/bin/env bash
set -euo pipefail
cd "$(git rev-parse --show-toplevel)/backend"
status=0
if ! uv lock --check; then
  echo "uv.lock desatualizado em relação ao pyproject.toml." >&2
  status=1
fi
check() {
  local file=$1
  shift
  if ! diff -u "$file" <(uv export --frozen --no-emit-project --no-hashes --no-annotate --no-header "$@"); then
    echo "$file difere do que o uv.lock gera: rode em backend/ o uv export do README." >&2
    status=1
  fi
}
check requirements.txt --no-dev
check requirements-dev.txt
[ "$status" = 0 ] && echo "requirements.txt e requirements-dev.txt iguais ao uv.lock."
exit "$status"
