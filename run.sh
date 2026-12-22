#!/bin/sh
# Start the API and the chat page together. Ctrl+C stops both.
cd "$(dirname "$0")"
trap 'kill 0' EXIT INT TERM
.venv/bin/uvicorn api.main:app --port 8000 &
.venv/bin/streamlit run app/main.py --server.port 8501
