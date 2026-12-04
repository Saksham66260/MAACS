#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

PYTHON="${PYTHON:-python3}"
if [ ! -d .venv ]; then
  "$PYTHON" -m venv .venv
fi
source .venv/bin/activate
python -m pip install --upgrade pip >/dev/null
python -m pip install -r requirements.txt

if [ ! -f frontend/dist/index.html ]; then
  if command -v npm >/dev/null 2>&1; then
    (cd frontend && npm install --no-audit --no-fund && npm run build)
  else
    echo "npm not found: the API will run without the web interface. Install Node.js 18+ and re-run."
  fi
fi

[ -f .env ] || cp .env.example .env
echo "MAACS is starting on http://localhost:${PORT:-8000}"
exec uvicorn backend.app.main:app --host "${HOST:-0.0.0.0}" --port "${PORT:-8000}"
