#!/bin/sh
# One command: environment, packages, search index, .env file and tests.
set -e
cd "$(dirname "$0")"
PYTHON=${PYTHON:-python3}
"$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 12))' || { echo "Python 3.12 or newer is needed"; exit 1; }
[ -d .venv ] || "$PYTHON" -m venv .venv
.venv/bin/pip install -q -r requirements.txt
.venv/bin/python -m src.retrieval
[ -f .env ] || cp .env.example .env
.venv/bin/python -m pytest -q
echo "Ready. Write your key in .env, then run ./run.sh"
