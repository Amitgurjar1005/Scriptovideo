#!/usr/bin/env bash
# script2video - start/stop the Script to Video app, or make a video from the terminal.
#
#   script2video                 start the app in the background and open it in the browser
#   script2video start           same as above
#   script2video stop            stop the app
#   script2video restart         stop + start
#   script2video status          is it running?
#   script2video logs            follow the app log (Ctrl+C to leave)
#   script2video open            open the app in the browser
#   script2video cartoon FILE [--hindi|--english] [--drawn] [--vertical]
#                                make a cartoon video from a script file (no browser)
#   script2video slides FILE     make a slides video from a script file
#   script2video help
set -euo pipefail

APP_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
PORT="${PORT:-8765}"
URL="http://localhost:${PORT}"
PID_FILE="$APP_DIR/.app.pid"
LOG_DIR="$APP_DIR/logs"
LOG_FILE="$LOG_DIR/app.log"
PY="$APP_DIR/.venv/bin/python"

setup() {
  if [ ! -x "$PY" ]; then
    echo "First run: installing dependencies (one time, ~1 minute)..."
    python3 -m venv "$APP_DIR/.venv"
    "$APP_DIR/.venv/bin/pip" install -q --upgrade pip
    "$APP_DIR/.venv/bin/pip" install -q -r "$APP_DIR/requirements.txt"
  fi
  command -v ffmpeg >/dev/null || { echo "ffmpeg is missing. Install it with: sudo apt install ffmpeg"; exit 1; }
}

running_pid() {
  if [ -f "$PID_FILE" ]; then
    local pid; pid="$(cat "$PID_FILE")"
    if kill -0 "$pid" 2>/dev/null && grep -q "app.py" "/proc/$pid/cmdline" 2>/dev/null; then
      echo "$pid"; return 0
    fi
  fi
  return 1
}

open_browser() {
  if command -v xdg-open >/dev/null; then (xdg-open "$URL" >/dev/null 2>&1 &) ; fi
  echo "Open: $URL"
}

start() {
  if pid="$(running_pid)"; then
    echo "Script to Video is already running (pid $pid)."
    open_browser; return
  fi
  if curl -s -o /dev/null --max-time 2 "$URL/"; then
    echo "Something is already using port $PORT (maybe the app started another way)."
    open_browser; return
  fi
  setup
  mkdir -p "$LOG_DIR"
  cd "$APP_DIR"
  PORT="$PORT" nohup "$PY" app.py --no-browser >>"$LOG_FILE" 2>&1 &
  echo $! >"$PID_FILE"
  for _ in $(seq 1 40); do
    curl -s -o /dev/null --max-time 1 "$URL/" && break
    sleep 0.25
  done
  if curl -s -o /dev/null --max-time 2 "$URL/"; then
    echo "Script to Video started (pid $(cat "$PID_FILE")). Log: $LOG_FILE"
    open_browser
  else
    echo "The app did not start. Last lines of the log:"; tail -20 "$LOG_FILE"; exit 1
  fi
}

stop() {
  if pid="$(running_pid)"; then
    kill "$pid"; rm -f "$PID_FILE"
    echo "Script to Video stopped."
  else
    rm -f "$PID_FILE"
    echo "Script to Video is not running (if the page still opens, it was started another way - press Ctrl+C in that terminal)."
  fi
}

status() {
  if pid="$(running_pid)"; then echo "Running (pid $pid) at $URL"
  else echo "Not running. Start it with: script2video"; fi
}

make_cartoon() {
  local file="${1:-}"; shift || true
  [ -f "$file" ] || { echo "Usage: script2video cartoon SCRIPT_FILE [--hindi|--english] [--drawn] [--vertical]"; exit 1; }
  local lang=auto bg=ai size=720p
  for a in "$@"; do
    case "$a" in
      --hindi) lang=hi ;; --english) lang=en ;; --drawn) bg=drawn ;; --ai) bg=ai ;;
      --vertical) size=vertical ;; --1080p) size=1080p ;;
      *) echo "Unknown option: $a"; exit 1 ;;
    esac
  done
  setup
  local abs; abs="$(readlink -f "$file")"
  cd "$APP_DIR" && "$PY" cartoon.py "$abs" -l "$lang" -b "$bg" -s "$size"
}

make_slides() {
  local file="${1:-}"; shift || true
  [ -f "$file" ] || { echo "Usage: script2video slides SCRIPT_FILE"; exit 1; }
  setup
  local abs; abs="$(readlink -f "$file")"
  cd "$APP_DIR" && "$PY" script2video.py "$abs" "$@"
}

case "${1:-start}" in
  start) start ;;
  stop) stop ;;
  restart) stop; start ;;
  status) status ;;
  logs) mkdir -p "$LOG_DIR"; touch "$LOG_FILE"; tail -f "$LOG_FILE" ;;
  open) open_browser ;;
  cartoon) shift; make_cartoon "$@" ;;
  slides) shift; make_slides "$@" ;;
  help|-h|--help) grep '^#' "$0" | sed -n '2,$p' | sed 's/^# \{0,1\}//' ;;
  *) echo "Unknown command: $1"; grep '^#' "$0" | sed -n '2,$p' | sed 's/^# \{0,1\}//'; exit 1 ;;
esac
