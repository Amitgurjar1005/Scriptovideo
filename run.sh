#!/usr/bin/env bash
# Start the Script to Video app (opens in your browser).
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  python3 -m venv .venv && .venv/bin/pip install -q --upgrade pip && .venv/bin/pip install -q -r requirements.txt
fi
exec .venv/bin/python app.py "$@"
