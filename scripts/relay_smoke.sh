#!/usr/bin/env bash
# Curl a running Agent Room through a full relay: post, mention, echo, hold, approve.
set -euo pipefail

BASE="${BASE:-http://127.0.0.1:8080}"
TOKEN="${ROOM_TOKEN:?Set ROOM_TOKEN}"

auth_curl() {
  curl -sS -H "Authorization: Bearer ${TOKEN}" -H "Content-Type: application/json" "$@"
}

echo "== health"
auth_curl "$BASE/api/health" | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d["ok"] is True; print(d)'

echo
echo "== post hello"
auth_curl -d '{"author":"operator","body":"hello room"}' "$BASE/api/rooms/main/messages" \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d["message"]["body"]=="hello room"; print(d["message"])'

echo
echo "== mention echo with outbound hold"
auth_curl -d '{"author":"operator","body":"@echo hello agents outbound: notify test"}' "$BASE/api/rooms/main/messages" \
  | python3 -c '
import json, sys
data = json.load(sys.stdin)
print("reply:", data["replies"][0]["body"])
print("approval:", data["approvals"][0]["id"], data["approvals"][0]["status"], data["approvals"][0]["summary"])
assert data["replies"][0]["body"] == "echo: hello agents", data["replies"]
assert data["approvals"][0]["status"] == "pending"
assert data["approvals"][0]["summary"] == "notify test"
print(data["approvals"][0]["id"])
' | tee /tmp/agent_room_approval.txt

APPROVAL_ID="$(tail -n 1 /tmp/agent_room_approval.txt)"
echo "approval id: $APPROVAL_ID"

echo
echo "== approve"
auth_curl -X POST -d '{"decided_by":"operator"}' "$BASE/api/approvals/${APPROVAL_ID}/approve" \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d["approval"]["status"]=="approved"; assert d["executed"] is False; print(d["approval"]["status"], "executed=", d["executed"])'

echo
echo "== audit"
auth_curl "$BASE/api/rooms/main/audit" | python3 -c '
import json, sys
events = json.load(sys.stdin)["events"]
types = [e["event_type"] for e in events]
needed = ["message_posted", "handoff", "agent_reply", "outbound_held", "outbound_approved"]
missing = [n for n in needed if n not in types]
assert not missing, (missing, types)
print("audit types ok:", ", ".join(needed))
'

echo
echo "RELAY SMOKE PASSED"
