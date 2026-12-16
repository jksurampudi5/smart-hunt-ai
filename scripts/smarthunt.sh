#!/usr/bin/env bash
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PLIST_SRC="$ROOT_DIR/scripts/com.smarthunt.daily.plist"
PLIST_DST="$HOME/Library/LaunchAgents/com.smarthunt.daily.plist"

case "${1:-help}" in
  start)
    mkdir -p "$ROOT_DIR/logs"
    "$ROOT_DIR/.venv/bin/uvicorn" backend.app.main:app --host 127.0.0.1 --port 8000 &
    echo $! > "$ROOT_DIR/logs/backend.pid"
    echo "Backend started on http://127.0.0.1:8000"
    ;;
  stop)
    if [[ -f "$ROOT_DIR/logs/backend.pid" ]]; then
      kill "$(cat "$ROOT_DIR/logs/backend.pid")" 2>/dev/null || true
      rm -f "$ROOT_DIR/logs/backend.pid"
      echo "Backend stopped."
    fi
    ;;
  search)
    curl -s -X POST http://127.0.0.1:8000/api/jobs/discover | python3 -m json.tool
    ;;
  daily)
    cd "$ROOT_DIR" && "$ROOT_DIR/.venv/bin/python" -m scripts.daily_run
    ;;
  logs)
    tail -n 50 "$ROOT_DIR/logs/daily_run.log" "$ROOT_DIR/logs/daily_run.err" 2>/dev/null || echo "No logs yet."
    ;;
  restart-scheduler)
    mkdir -p "$HOME/Library/LaunchAgents" "$ROOT_DIR/logs"
    cp "$PLIST_SRC" "$PLIST_DST"
    launchctl unload "$PLIST_DST" 2>/dev/null || true
    launchctl load "$PLIST_DST"
    echo "Scheduler loaded (8:00 AM IST daily)."
    ;;
  *)
    echo "Usage: $0 {start|stop|search|daily|logs|restart-scheduler}"
    ;;
esac
