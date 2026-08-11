#!/bin/zsh

set -u

PROJECT_DIR="${0:A:h}"
RUNTIME_DIR="${TMPDIR:-/tmp}/open-notebook-local"
LOG_DIR="$RUNTIME_DIR/logs"
PID_DIR="$RUNTIME_DIR/pids"
DB_PATH="$PROJECT_DIR/surreal_data/open-notebook-local.db"
NODE_BIN="/Users/guozhenhua/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node"
FRONTEND_PORT=4173

if [[ -x "$PROJECT_DIR/.tools/surrealdb/surreal" ]]; then
  SURREAL_BIN="$PROJECT_DIR/.tools/surrealdb/surreal"
else
  SURREAL_BIN="$(command -v surreal 2>/dev/null || true)"
fi

mkdir -p "$LOG_DIR" "$PID_DIR" "$PROJECT_DIR/surreal_data"

cd "$PROJECT_DIR"
set -a
[[ -f "$PROJECT_DIR/.env" ]] && source "$PROJECT_DIR/.env"
set +a

pid_is_running() {
  local name="$1"
  local pid_file="$PID_DIR/$name.pid"
  [[ -f "$pid_file" ]] || return 1
  local pid
  pid="$(<"$pid_file")"
  kill -0 "$pid" 2>/dev/null
}

wait_for_port() {
  local port="$1"
  local attempts="${2:-40}"
  local count=0
  while (( count < attempts )); do
    if nc -z 127.0.0.1 "$port" 2>/dev/null; then
      return 0
    fi
    sleep 0.25
    (( count += 1 ))
  done
  return 1
}

start_service() {
  local name="$1"
  shift
  if pid_is_running "$name"; then
    return 0
  fi
  nohup "$@" >>"$LOG_DIR/$name.log" 2>&1 &
  echo $! >"$PID_DIR/$name.pid"
}

start_all() {
  echo "Starting Open Notebook..."

  [[ -n "$SURREAL_BIN" ]] || { echo "SurrealDB is missing. Install the surreal CLI or place it at .tools/surrealdb/surreal"; return 1; }

  start_service database "$SURREAL_BIN" start --no-banner --bind 127.0.0.1:8000 --user root --pass root "rocksdb:$DB_PATH"
  wait_for_port 8000 || { echo "Database failed. See $LOG_DIR/database.log"; return 1; }
  echo "  ✓ Database: 8000"

  start_service api /usr/bin/env API_RELOAD=false "$PROJECT_DIR/.venv/bin/python" "$PROJECT_DIR/run_api.py"
  wait_for_port 5055 || { echo "API failed. See $LOG_DIR/api.log"; return 1; }
  echo "  ✓ API: 5055"

  start_service worker "$PROJECT_DIR/.venv/bin/surreal-commands-worker" --import-modules commands --max-tasks 5
  sleep 1
  pid_is_running worker || { echo "Worker failed. See $LOG_DIR/worker.log"; return 1; }
  echo "  ✓ Worker"

  start_service frontend "$NODE_BIN" "$PROJECT_DIR/frontend/node_modules/next/dist/bin/next" dev "$PROJECT_DIR/frontend" --webpack --hostname 127.0.0.1 --port "$FRONTEND_PORT"
  wait_for_port "$FRONTEND_PORT" 80 || { echo "Frontend failed. See $LOG_DIR/frontend.log"; return 1; }
  echo "  ✓ Frontend: $FRONTEND_PORT"

  echo ""
  echo "Open Notebook: http://127.0.0.1:$FRONTEND_PORT/notebooks"
}

stop_one() {
  local name="$1"
  local pid_file="$PID_DIR/$name.pid"
  [[ -f "$pid_file" ]] || return 0
  local pid
  pid="$(<"$pid_file")"
  if kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null || true
  fi
  rm -f "$pid_file"
}

stop_all() {
  echo "Stopping Open Notebook..."
  stop_one frontend
  stop_one worker
  stop_one api
  stop_one database
  echo "Stopped."
}

status_all() {
  local name
  for name in database api worker frontend; do
    if pid_is_running "$name"; then
      echo "$name: running (PID $(<"$PID_DIR/$name.pid"))"
    else
      echo "$name: stopped"
    fi
  done
}

case "${1:-start}" in
  start)
    start_all
    ;;
  stop)
    stop_all
    ;;
  restart)
    stop_all
    start_all
    ;;
  serve)
    start_all || exit 1
    exec tail -f /dev/null
    ;;
  status)
    status_all
    ;;
  *)
    echo "Usage: $0 {start|stop|restart|serve|status}"
    exit 1
    ;;
esac
