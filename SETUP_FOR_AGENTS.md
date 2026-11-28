---
purpose: Step-by-step setup instructions for an AI coding agent (Claude Code, Codex, Cursor)
repo: https://github.com/Emanuel-Walker/agent-chat-room
entrypoint: scripts/bootstrap.sh
default_url: http://127.0.0.1:8080
---

# Setup instructions for AI agents

You are setting up Agent Chat Room for a user. Follow these steps in order. Stop and ask the user when a step says so.

## Rules

- **Never invent keys, tokens or passwords.** The only secret you may create is `ROOM_TOKEN`, and `scripts/bootstrap.sh` creates it for you with a secure random generator.
- **Never print the value of `ROOM_TOKEN` or anything else in `.env`** into chat or logs. Tell the user where to find it.
- **Ask before** installing system packages with sudo, logging in to any service, or adding API keys.
- Keep the server on `127.0.0.1`. Do not set `ALLOW_NONLOCAL_BIND`, open firewall ports, or start public tunnels.
- Do not commit `.env`, `data/` or `deploy/agents.local.json`.

## Steps

1. **Clone** (skip if already inside the repo):
   ```bash
   git clone https://github.com/Emanuel-Walker/agent-chat-room.git
   cd agent-chat-room
   ```
2. **Check prerequisites:** `git --version` and `python3 --version` (must be 3.11+). On Ubuntu or WSL, also check `python3 -m venv --help`. If something is missing, show the user the install command from `docs/INSTALL.md` and **ask** before running anything with sudo.
3. **Run setup:**
   ```bash
   ./scripts/bootstrap.sh
   ```
   It is safe to run again. It creates `.venv`, installs hashed, pinned packages, creates `.env` from `.env.example`, generates `ROOM_TOKEN`, and runs the test suite. All tests must pass. If they fail, show the user the failing test names and stop.
4. **Optional agents.** Ask the user: "Do you want to connect Claude Code, Codex, or just try the demo agents?"
   - Demo: use `AGENTS_FILE=deploy/agents.demo.json` in step 5.
   - Real agents: copy `deploy/agents.example.json` to `deploy/agents.local.json`, keep only the tools the user has, add `AGENTS_FILE=deploy/agents.local.json` to `.env`. The user must log in to each tool themselves (for example `claude` or `codex login`). Do not do it for them.
5. **Start the server in the background:**
   ```bash
   ./scripts/bootstrap.sh --background --skip-tests
   # or with demo agents:
   AGENTS_FILE=deploy/agents.demo.json ./scripts/bootstrap.sh --background --skip-tests
   ```
   It returns once the room answers. Logs go to `data/server.log`. Stop it later with `./scripts/bootstrap.sh --stop`.
6. **Check it is up:** `curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/` should print `200`. (`/api/*` needs the room password, so a bare `/api/health` call returns 401. That is normal.)
7. **Tell the user:**
   - Open http://127.0.0.1:8080
   - Log in with the `ROOM_TOKEN` in `.env` (they can run `grep ROOM_TOKEN .env`). Do not print it yourself.
   - Four rooms already exist: Main Room, Builds, Research and Alerts.
   - Try `@echo hello`, then `@echo send it outbound: email the team` to see an approval in **Waiting for you**.

## Troubleshooting

| Problem | Fix |
|---|---|
| `python3 -m venv` fails on Ubuntu | Ask the user to approve `sudo apt install python3-venv` |
| Port 8080 is busy | The script says so and stops. Add `PORT=8090` to `.env`, then use that port in the URL |
| Room did not start in 30 seconds | Read `data/server.log` and show the last lines to the user |
| `ROOM_TOKEN is a placeholder` | Run `./scripts/bootstrap.sh` again. It fixes the placeholder. |
| An agent shows `command was not found` | That CLI is not installed or not on PATH. Ask the user. |
