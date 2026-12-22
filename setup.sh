#!/bin/sh
# One command: environment, packages, search index, .env file and tests.
set -e
cd "$(dirname "$0")"
# Some packages (onnxruntime) do not support the newest Python yet, so use 3.12 or 3.13.
for PYTHON in "$PYTHON" python3.13 python3.12 python3 ""; do
  [ -n "$PYTHON" ] && "$PYTHON" -c 'import sys; sys.exit(sys.version_info[:2] not in ((3, 12), (3, 13)))' 2>/dev/null && break
done
[ -n "$PYTHON" ] || { echo "Install Python 3.12 or 3.13 first"; exit 1; }
[ -d .venv ] || "$PYTHON" -m venv .venv
.venv/bin/pip install -q -r requirements.txt
.venv/bin/python -m src.retrieval
[ -f .env ] || cp .env.example .env
.venv/bin/python -m pytest -q
echo "Ready. Write your key in .env, then run ./run.sh"
