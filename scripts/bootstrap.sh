#!/usr/bin/env bash
# One-command setup for Agent Chat Room. Safe to run again: it skips steps that are already done.
#
# Usage: ./scripts/bootstrap.sh [--start | --background | --stop] [--skip-tests]
#   --start       start the server in this window when setup is done (Ctrl+C stops it)
#   --background  start the server in the background, wait until it answers, then return
#   --stop        stop a server that was started with --background, then exit
#   --skip-tests  skip the test run
# Set PORT in .env (default 8080) to use another port.
#
# It never invents keys. The only secret it creates is ROOM_TOKEN, the room
# password, generated locally with Python's secrets module and saved to .env.
set -euo pipefail

START=0; BG=0; STOP=0; TESTS=1
for arg in "$@"; do
  case "$arg" in
    --start) START=1 ;;
    --background) START=1; BG=1 ;;
    --stop) STOP=1 ;;
    --skip-tests) TESTS=0 ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; exit 64 ;;
  esac
done

cd "$(dirname "$(realpath "$0")")/.."
say() { printf '\n==> %s\n' "$*"; }

if [[ "$STOP" == 1 ]]; then
  if [[ -f data/server.pid ]] && kill -0 "$(cat data/server.pid)" 2>/dev/null; then
    kill "$(cat data/server.pid)" && rm -f data/server.pid
    echo "Stopped the room."
  else
    echo "No background room is running."
  fi
  exit 0
fi

say "1/6 Checking prerequisites"
PY=""
for c in python3.13 python3.12 python3.11 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
    PY="$c"; break
  fi
done
if [[ -z "$PY" ]]; then
  echo "Python 3.11 or newer is required. Install it, then run this again." >&2
  echo "  Ubuntu/WSL: sudo apt install python3 python3-venv" >&2
  echo "  macOS:      brew install python@3.12" >&2
  exit 1
fi
echo "Using $($PY --version)"
if ! "$PY" -c 'import venv, ensurepip' 2>/dev/null; then
  echo "Python venv support is missing. On Ubuntu/WSL run: sudo apt install python3-venv" >&2
  exit 1
fi

say "2/6 Creating the virtual environment (.venv)"
if [[ -x .venv/bin/python ]]; then
  echo ".venv already exists. Keeping it."
else
  "$PY" -m venv .venv
fi

say "3/6 Installing pinned dependencies"
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet --require-hashes -r requirements-dev.txt

say "4/6 Preparing .env"
if [[ -f .env ]]; then
  echo ".env already exists. Keeping it."
else
  cp .env.example .env
  chmod 600 .env
  echo "Created .env from .env.example."
fi
if grep -Eq '^ROOM_TOKEN=(change-me.*)?$' .env; then
  TOKEN="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))')"
  .venv/bin/python - "$TOKEN" <<'PYEOF'
import re, sys
p = ".env"
t = open(p).read()
t = re.sub(r"(?m)^ROOM_TOKEN=.*$", "ROOM_TOKEN=" + sys.argv[1], t)
open(p, "w").write(t)
PYEOF
  echo "Generated a random ROOM_TOKEN and saved it in .env."
else
  echo "ROOM_TOKEN is already set. Keeping it."
fi
mkdir -p data scratch

say "5/6 Running tests"
if [[ "$TESTS" == 1 ]]; then
  run_tests() { env -u ROOM_TOKEN PYTHONPATH=src .venv/bin/python -m pytest -q -p no:cacheprovider -W ignore; }
  if ! run_tests; then
    echo "Some tests failed. Running them once more in case it was a timing hiccup."
    run_tests || { echo "Tests failed twice. Setup stopped. Open an issue and include the output above." >&2; exit 1; }
  fi
else
  echo "Skipped."
fi

say "6/6 Done"
SHOW_PORT="$(sed -n 's/^PORT=//p' .env | tail -1)"; SHOW_PORT="${SHOW_PORT:-8080}"
cat <<MSG
Agent Chat Room is ready.

  Start it:   ./scripts/bootstrap.sh --start
  Open:       http://127.0.0.1:${SHOW_PORT}
  Log in:     use the ROOM_TOKEN value in .env (run: grep ROOM_TOKEN .env)
  Try:        @echo hello
  Rooms:      Main Room, Builds, Research and Alerts are created for you
MSG

if [[ "$START" == 1 ]]; then
  set -a; . ./.env; set +a
  HOST="${HOST:-127.0.0.1}"; PORT="${PORT:-8080}"
  if .venv/bin/python - "$HOST" "$PORT" <<'PYEOF'
import socket, sys
s = socket.socket()
s.settimeout(1)
busy = s.connect_ex((sys.argv[1], int(sys.argv[2]))) == 0
sys.exit(0 if busy else 1)
PYEOF
  then
    echo "Port $PORT is already in use. Add PORT=8090 (or another free number) to .env and run this again." >&2
    exit 1
  fi
  RUN=(env PYTHONPATH=src .venv/bin/python -m uvicorn agent_room.app:create_app --factory --host "$HOST" --port "$PORT")
  if [[ "$BG" == 1 ]]; then
    nohup "${RUN[@]}" > data/server.log 2>&1 &
    echo $! > data/server.pid
    for _ in $(seq 1 30); do
      if .venv/bin/python -c 'import sys, urllib.request; urllib.request.urlopen(sys.argv[1], timeout=2)' "http://$HOST:$PORT/" 2>/dev/null; then
        echo
        echo "The room is running in the background at http://$HOST:$PORT"
        echo "Log: data/server.log    Stop it: ./scripts/bootstrap.sh --stop"
        exit 0
      fi
      sleep 1
    done
    echo "The room did not start in 30 seconds. See data/server.log" >&2
    exit 1
  fi
  echo
  echo "Starting on http://$HOST:$PORT (Ctrl+C to stop)"
  exec "${RUN[@]}"
fi
