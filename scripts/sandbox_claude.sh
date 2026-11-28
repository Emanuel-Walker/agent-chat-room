#!/usr/bin/env bash
# Run one room-triggered claude command inside a bubblewrap sandbox.
#
# Usage: sandbox_claude.sh <work_dir> -- <command> [args...]
#
# What the agent can see:
#   /                  read-only (system files and tools)
#   <work_dir>         read-write (its scratch folder, for example scratch/claude)
#   a private HOME     read-write, holding only a copy of the Claude login files
#   /tmp, /var/tmp     empty and private
# What it cannot see: the rest of the real home folder (the repo folder and its
# .env, ~/.ssh, other repos, ~/.claude history), /run (the systemd user bus,
# docker sockets) and every host process.
#
# Why a copy of the login: the agent needs the login to talk to Claude, but it
# must not read the rest of ~/.claude. If the CLI refreshes the login during a
# run, the newer copy is written back, so the host login never goes stale.
set -euo pipefail

if [[ $# -lt 3 || "$2" != "--" ]]; then
  echo "usage: sandbox_claude.sh <work_dir> -- <command> [args...]" >&2
  exit 64
fi
WORK_DIR="$(realpath -e "$1")"
shift 2

REAL_HOME="$(getent passwd "$(id -u)" | cut -d: -f6)"
STATE_DIR="${XDG_STATE_HOME:-$REAL_HOME/.local/state}/agent-room"
SANDBOX_HOME="${ROOM_SANDBOX_HOME:-$STATE_DIR/claude-home}"
CLAUDE_INSTALL="$REAL_HOME/.local/share/claude"
CLAUDE_LINK="$REAL_HOME/.local/bin/claude"
REAL_CREDS="$REAL_HOME/.claude/.credentials.json"
BOX_CREDS="$SANDBOX_HOME/.claude/.credentials.json"

# The work dir must be a scratch folder. The adapter already confines it to the
# scratch root. This is a second check, so the wrapper is safe to call by hand.
SCRATCH_ROOT="$(realpath -m "${SCRATCH_ROOT:-$(dirname "$(realpath "$0")")/../scratch}")"
case "$WORK_DIR" in
  "$SCRATCH_ROOT"/*) ;;
  *)
    if [[ -z "${ROOM_SANDBOX_ALLOW_ANY_DIR:-}" ]]; then
      echo "sandbox: work dir is outside the scratch root" >&2
      exit 65
    fi
    ;;
esac

umask 077
mkdir -p "$SANDBOX_HOME/.claude"
chmod 700 "$SANDBOX_HOME" "$SANDBOX_HOME/.claude"

# Copy the login in when the host copy is newer, or the box has none yet.
# ROOM_SANDBOX_SKIP_LOGIN=1 skips it (tests use it so no login copy lands in /tmp).
if [[ -n "${ROOM_SANDBOX_SKIP_LOGIN:-}" ]]; then
  REAL_CREDS=/nonexistent
fi
if [[ -f "$REAL_CREDS" &&( ! -f "$BOX_CREDS" || "$REAL_CREDS" -nt "$BOX_CREDS" ) ]]; then
  cp -p "$REAL_CREDS" "$BOX_CREDS"
fi

ARGS=(
  --die-with-parent
  --unshare-user-try --unshare-pid --unshare-ipc --unshare-uts --unshare-cgroup-try
  --ro-bind / /
  --dev /dev
  --proc /proc
  --tmpfs /tmp
  --tmpfs /var/tmp
  --tmpfs /run
  --tmpfs "$REAL_HOME"
)
# /run is hidden above because it holds the systemd user bus, which could start
# programs outside the box. DNS still needs /run/systemd/resolve.
if [[ -d /run/systemd/resolve ]]; then
  ARGS+=(--ro-bind /run/systemd/resolve /run/systemd/resolve)
fi
# The real home is hidden above. Add back only the claude program itself.
if [[ -d "$CLAUDE_INSTALL" ]]; then
  ARGS+=(--ro-bind "$CLAUDE_INSTALL" "$CLAUDE_INSTALL")
fi
if [[ -e "$CLAUDE_LINK" ]]; then
  ARGS+=(--ro-bind "$CLAUDE_LINK" "$CLAUDE_LINK")
fi
ARGS+=(
  --bind "$SANDBOX_HOME" "$SANDBOX_HOME"
  --bind "$WORK_DIR" "$WORK_DIR"
  --chdir "$WORK_DIR"
  --setenv HOME "$SANDBOX_HOME"
  --setenv TMPDIR /tmp
  --unsetenv XDG_RUNTIME_DIR
  --unsetenv DBUS_SESSION_BUS_ADDRESS
  --unsetenv SSH_AUTH_SOCK
)

status=0
bwrap "${ARGS[@]}" -- "$@" || status=$?

# Write a refreshed login back, so the host does not keep a stale one.
# Only a newer, different, valid JSON object is copied back.
if [[ -f "$BOX_CREDS" && -f "$REAL_CREDS" && "$BOX_CREDS" -nt "$REAL_CREDS" ]] \
   && ! cmp -s "$BOX_CREDS" "$REAL_CREDS" \
   && python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if isinstance(d, dict) and d else 1)' "$BOX_CREDS" 2>/dev/null; then
  cp -p "$BOX_CREDS" "$REAL_CREDS.room-tmp"
  mv -f "$REAL_CREDS.room-tmp" "$REAL_CREDS"
fi
exit "$status"
