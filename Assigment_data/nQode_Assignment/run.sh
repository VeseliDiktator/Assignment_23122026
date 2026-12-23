#!/usr/bin/env bash
# Convenience wrapper around:  python -m expense_pipeline --data-dir <dir> ...
#   ./run.sh                    process all claims
#   ./run.sh --limit 3          quick test, any CLI option is passed through
#   ./run.sh --mock             no AI call (placeholder)
#   ./run.sh test               run unit tests
#   ./run.sh clean              delete the AI answer cache (.cache/)
#   ./run.sh help
# Data folder (claims.csv + documents/): $DATA_DIR, else the first of ./Assigment_data ../Assigment_data ./data
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

[ -x .venv/bin/python ] || { echo "No .venv found. Run ./setup.sh first."; exit 1; }
PY=.venv/bin/python

case "${1:-}" in
  help|-h|--help)
    sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'
    echo; echo "All CLI options:"; "$PY" -m expense_pipeline --help; exit 0 ;;
  test)  shift; exec "$PY" -m pytest -q "$@" ;;
  clean) rm -rf .cache && echo "Cache cleared."; exit 0 ;;
esac

find_data_dir() {
  if [ -n "${DATA_DIR:-}" ]; then echo "$DATA_DIR"; return; fi
  for d in Assigment_data ../Assigment_data data; do
    if [ -f "$d/claims.csv" ]; then echo "$d"; return; fi
  done
}
DIR="$(find_data_dir)"
if [ -z "$DIR" ] || [ ! -f "$DIR/claims.csv" ]; then
  echo "claims.csv not found. Set it explicitly:  DATA_DIR=/path/to/folder ./run.sh"
  exit 1
fi
echo ">> data dir: $DIR"
exec "$PY" -m expense_pipeline --data-dir "$DIR" "$@"
