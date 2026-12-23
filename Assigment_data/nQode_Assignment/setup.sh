#!/usr/bin/env bash
# One-time setup: virtualenv, dependencies, .env file. Safe to run again.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

PY="${PYTHON:-python3}"
command -v "$PY" >/dev/null 2>&1 || { echo "ERROR: $PY not found. Install Python 3.10+ first."; exit 1; }
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
  || { echo "ERROR: Python 3.10+ required (found $("$PY" -V))."; exit 1; }

if [ ! -d .venv ]; then
  echo ">> Creating virtualenv in .venv"
  "$PY" -m venv .venv
fi

echo ">> Installing dependencies"
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -r requirements.txt

if [ ! -f .env ]; then
  cp .env.example .env
  echo ">> Created .env from .env.example"
fi

if grep -q "your-key-here" .env; then
  if [ -t 0 ]; then
    read -r -p "Paste your GEMINI_API_KEY (Enter to skip): " key
    if [ -n "${key:-}" ]; then
      # '|' as sed delimiter; keys contain no '|'
      sed -i.bak "s|^GEMINI_API_KEY=.*|GEMINI_API_KEY=${key}|" .env && rm -f .env.bak
      echo ">> Key saved to .env (git-ignored)"
    fi
  fi
  grep -q "your-key-here" .env && echo "!! Remember to put your key into .env (GEMINI_API_KEY=...) before a real run."
fi

.venv/bin/python -c "from google import genai; print('>> google-genai import OK')"
echo
echo "Setup done. Next:  ./run.sh --limit 3     (quick test)   |   ./run.sh   (all claims)   |   ./run.sh help"
