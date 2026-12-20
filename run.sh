#!/usr/bin/env bash
# Start the Script to Video app (opens in your browser).
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ] || ! .venv/bin/python -c 'import edge_tts, numpy, PIL' >/dev/null 2>&1; then
  ./install.sh
fi
exec .venv/bin/python app.py "$@"
