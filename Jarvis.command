#!/bin/zsh
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"
cd "/Users/drlucas/Documents/New project"

if [ -r ".env" ]; then
  ENV_HOST="$(grep -m1 '^QUICKSTART_HOST=' .env | cut -d= -f2- | tr -d '\r' || true)"
  ENV_PORT="$(grep -m1 '^QUICKSTART_PORT=' .env | cut -d= -f2- | tr -d '\r' || true)"
fi

HOST="${QUICKSTART_HOST:-${ENV_HOST:-127.0.0.1}}"
PORT="${QUICKSTART_PORT:-${ENV_PORT:-8787}}"
URL="http://${HOST}:${PORT}/"
API_URL="http://${HOST}:${PORT}/api/runtime"

port_in_use() {
  local p="$1"
  lsof -nP -iTCP:"$p" -sTCP:LISTEN >/dev/null 2>&1
}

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
  echo "Nenhum interpretador Python funcional foi encontrado."
  echo "Instale Python 3 e rode novamente."
  exit 1
fi

# Se o quickstart já estiver ativo, não reinicia (preserva sessão WhatsApp).
if command -v curl >/dev/null 2>&1; then
  if curl -fsS --max-time 1 "$API_URL" >/dev/null 2>&1; then
    if command -v open >/dev/null 2>&1; then
      open "$URL" >/dev/null 2>&1 || true
    fi
    exit 0
  fi
fi

# Se a porta está ocupada mas não responde /api/runtime, escolhe uma porta livre.
if port_in_use "$PORT"; then
  for candidate_port in $(seq $((PORT + 1)) $((PORT + 20))); do
    if ! port_in_use "$candidate_port"; then
      PORT="$candidate_port"
      URL="http://${HOST}:${PORT}/"
      API_URL="http://${HOST}:${PORT}/api/runtime"
      export QUICKSTART_PORT="$PORT"
      echo "Porta original ocupada. Iniciando Quickstart em ${HOST}:${PORT}."
      break
    fi
  done
fi

"$PYTHON_EXEC" -u main.py --mode quickstart
code=$?
if [ "$code" -ne 0 ]; then
  echo ""
  echo "Erro ao iniciar Quickstart (exit $code)."
  echo "Pressione Enter para fechar..."
  read
fi
