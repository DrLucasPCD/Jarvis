#!/bin/zsh
set -euo pipefail
setopt NO_BG_NICE

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../../.." && pwd)"
FALLBACK_ROOT="/Users/drlucas/Documents/New project"

export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"
if [ ! -f "$PROJECT_ROOT/main.py" ] && [ -f "$FALLBACK_ROOT/main.py" ]; then
  PROJECT_ROOT="$FALLBACK_ROOT"
fi

LOG_DIR="$HOME/Library/Logs/Jarvis"
mkdir -p "$LOG_DIR" >/dev/null 2>&1 || true
LOG_FILE="$LOG_DIR/quickstart.log"
if ! ( : >>"$LOG_FILE" ) >/dev/null 2>&1; then
  LOG_FILE="/tmp/Jarvis_quickstart.log"
  : >>"$LOG_FILE" 2>/dev/null || true
fi
exec >>"$LOG_FILE" 2>&1

echo ""
echo "===== $(date '+%Y-%m-%d %H:%M:%S') Jarvis.app ====="
echo "PROJECT_ROOT=$PROJECT_ROOT"

if [ ! -f "$PROJECT_ROOT/main.py" ]; then
  /usr/bin/osascript -e "display alert \"Jarvis não encontrou o projeto\" message \"main.py não encontrado em $PROJECT_ROOT\" as critical" >/dev/null 2>&1 || true
  exit 1
fi

cd "$PROJECT_ROOT"

PYTHON_EXEC=""
for candidate in ".venv/bin/python" "python3" "/opt/homebrew/bin/python3" "/usr/bin/python3"; do
  if command -v "$candidate" >/dev/null 2>&1 || [ -x "$candidate" ]; then
    if "$candidate" -c "import sys; print(sys.version_info[0])" >/dev/null 2>&1; then
      PYTHON_EXEC="$candidate"
      break
    fi
  fi
done
if [ -z "$PYTHON_EXEC" ]; then
  /usr/bin/osascript -e "display alert \"Jarvis não abriu\" message \"Python 3 não encontrado ou não executável.\" as critical" >/dev/null 2>&1 || true
  exit 1
fi
echo "PYTHON_EXEC=$PYTHON_EXEC"

# Garante instância única do Quickstart.
pkill -f "main.py --mode quickstart" >/dev/null 2>&1 || true
sleep 0.2

# Evita estado antigo de runtime do bridge.
rm -f "bridge/wa_qr_bridge/runtime_status.json" >/dev/null 2>&1 || true

HOST="127.0.0.1"
PORT="8787"
if [ -r ".env" ]; then
  ENV_HOST="$(grep -m1 '^QUICKSTART_HOST=' .env | cut -d= -f2- | tr -d '\r' || true)"
  ENV_PORT="$(grep -m1 '^QUICKSTART_PORT=' .env | cut -d= -f2- | tr -d '\r' || true)"
  [ -n "${ENV_HOST:-}" ] && HOST="$ENV_HOST"
  [ -n "${ENV_PORT:-}" ] && PORT="$ENV_PORT"
fi
URL="http://$HOST:$PORT/"
PING_URL="http://$HOST:$PORT/api/runtime"
echo "URL=$URL"

port_in_use() {
  local p="$1"
  lsof -nP -iTCP:"$p" -sTCP:LISTEN >/dev/null 2>&1
}

if ! /usr/bin/curl -fsS --max-time 1 "$PING_URL" >/dev/null 2>&1 && port_in_use "$PORT"; then
  for candidate_port in $(seq $((PORT + 1)) $((PORT + 20))); do
    if ! port_in_use "$candidate_port"; then
      PORT="$candidate_port"
      URL="http://$HOST:$PORT/"
      PING_URL="http://$HOST:$PORT/api/runtime"
      export QUICKSTART_PORT="$PORT"
      echo "Porta original ocupada. Iniciando Quickstart em ${HOST}:${PORT}."
      break
    fi
  done
fi

export JARVIS_SKIP_BROWSER_AUTOOPEN=1
"$PYTHON_EXEC" -u main.py --mode quickstart &
PY_PID=$!
echo "PID=$PY_PID"

STARTUP_TIMEOUT_SEC="${JARVIS_STARTUP_TIMEOUT_SEC:-60}"
if ! [[ "$STARTUP_TIMEOUT_SEC" =~ ^[0-9]+$ ]]; then
  STARTUP_TIMEOUT_SEC=60
fi
CHECK_INTERVAL_SEC=0.2
MAX_CHECKS=$(( STARTUP_TIMEOUT_SEC * 5 ))

for ((i=1; i<=MAX_CHECKS; i++)); do
  if /usr/bin/curl -fsS "$PING_URL" >/dev/null 2>&1; then
    /usr/bin/open "$URL" >/dev/null 2>&1 || true
    wait "$PY_PID"
    exit $?
  fi
  if ! kill -0 "$PY_PID" >/dev/null 2>&1; then
    break
  fi
  sleep "$CHECK_INTERVAL_SEC"
done

echo "Quickstart não respondeu em $PING_URL"
if [ -x "$PROJECT_ROOT/Jarvis.command" ]; then
  echo "Fallback: abrindo Jarvis.command no Terminal..."
  /usr/bin/open -a Terminal "$PROJECT_ROOT/Jarvis.command" >/dev/null 2>&1 || true
fi
/usr/bin/osascript -e "display alert \"Jarvis não abriu\" message \"Falha ao iniciar Quickstart. Veja $LOG_FILE\" as critical" >/dev/null 2>&1 || true
exit 1
