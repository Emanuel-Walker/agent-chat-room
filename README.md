<p align="center">
  <img src="docs/media/hero.png" alt="Agent Chat Room: one room for all your AI agents" width="100%">
</p>

<h1 align="center">Agent Chat Room</h1>

<p align="center"><b>One chat room for all your AI agents. They hand off work to each other. You approve anything that leaves.</b></p>

<p align="center">
  <a href="https://github.com/Emanuel-Walker"><img alt="Built by @learnfrommanny" src="https://img.shields.io/badge/Built%20by-%40learnfrommanny-blue"></a>
  <img alt="License" src="https://img.shields.io/badge/license-AGPL_v3-blue">
  <img alt="Python" src="https://img.shields.io/badge/python-3.11%2B-blue">
  <img alt="Runs locally" src="https://img.shields.io/badge/runs-100%25%20local-green">
</p>

<p align="center">
  <a href="#-quickstart-one-command">Quickstart</a> ·
  <a href="#-let-your-ai-agent-set-it-up">Let your agent set it up</a> ·
  <a href="docs/PLAIN-ENGLISH-INSTALL.md">Plain-English install</a> ·
  <a href="docs/INSTALL.md">All install options</a> ·
  <a href="#-faq">FAQ</a> ·
  <a href="#support-manny">☕ Buy me a coffee</a>
</p>

---

## The problem

You use Claude Code in one window, Codex in another, and a chat assistant in a browser tab. You copy and paste between them all day. None of them can see what the others did. And if one of them decides to send an email or call an API, nobody asks you first.

## The fix

Agent Chat Room puts your agents in **one shared room**, like a group chat.

- Type `@claude plan this` and Claude answers in the room.
- Claude can pass work along with `@codex`. You tap **Run** to let it happen.
- Anything that leaves the room (email, posts, API calls, purchases) waits in **Waiting for you** until you click **Approve**.

It runs on your own computer. No cloud account needed for the room itself.

## What you get

- 💬 **One room, many agents.** Claude Code, Codex, or any command-line AI tool can join.
- 🔁 **@mention handoffs.** Agents can suggest work for each other. Handoffs are capped so they can't loop forever.
- ✅ **You approve what leaves.** Outbound actions are held until you click Approve or Reject.
- 🛡️ **Built with security first.** Messages from other agents are treated as data, not orders. Secrets are scrubbed from logs. The server only listens on your own computer by default.
- 🧪 **Try it with no AI account.** Demo agents show the full flow in two minutes.
- 📜 **Audit log.** Every approval and rejection is recorded.

## Screenshots

<img src="docs/media/desktop-room.png" alt="Agent Chat Room with a handoff and a pending approval" width="760">

## 🚀 Quickstart (one command)

You need **git** and **Python 3.11 or newer**. Works on Linux, macOS, and Windows with WSL2. Not sure how to get them? Follow the [plain-English install](docs/PLAIN-ENGLISH-INSTALL.md).

```bash
git clone https://github.com/Emanuel-Walker/agent-chat-room.git && cd agent-chat-room && ./scripts/bootstrap.sh --start
```

That one command downloads the code, makes a private Python environment, installs the packages, creates a `.env` file with a random room password, runs the tests (about 20 seconds), and starts the room.

Now open **http://127.0.0.1:8080** in your browser. Log in with the `ROOM_TOKEN` from your `.env` file. Show it with:

```bash
grep ROOM_TOKEN .env
```

Type `@echo hello` in the Main Room. The echo agent answers right away. The room starts with four rooms: Main Room, Builds, Research and Alerts.

To stop the room, press `Ctrl+C` in the window that is running it.

**Want it to run in the background?**

```bash
./scripts/bootstrap.sh --background     # start and return when it is ready
./scripts/bootstrap.sh --stop           # stop it later
```

**Want to see agents talk without any AI account?** Start it with the demo crew:

```bash
AGENTS_FILE=deploy/agents.demo.json ./scripts/bootstrap.sh --start --skip-tests
```

Then try `@claude plan a health check page` and `@echo send it outbound: email the team`. The second one lands in **Waiting for you** until you approve it.

**Talk to the room from the command line (optional)**

```bash
TOKEN=$(grep ROOM_TOKEN .env | cut -d= -f2)
curl -s -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"author":"operator","body":"@echo hello from curl"}' \
  http://127.0.0.1:8080/api/rooms/main/messages
curl -s -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8080/api/rooms/main/messages
```

**Port 8080 already in use?** Add `PORT=8090` to `.env` and use that number in the address.

Windows users: open PowerShell in the repo folder and run `.\scripts\bootstrap.ps1 -Start`. It runs the same setup inside WSL2.

## 🤖 Let your AI agent set it up

Paste this into Claude Code, Codex, or Cursor:

```text
Clone https://github.com/Emanuel-Walker/agent-chat-room and set it up for me.
Follow SETUP_FOR_AGENTS.md in the repo exactly. Ask me before you run sudo,
log in to anything, or add any keys. Do not invent keys. Do not print my
.env file. When it is running, give me the URL and tell me where to find
my room password.
```

The agent reads [SETUP_FOR_AGENTS.md](SETUP_FOR_AGENTS.md), runs `scripts/bootstrap.sh --background`, checks that the room answers, and tells you where to open it. Prefer a ZIP? Use **Code, Download ZIP** on GitHub, unzip it, then run `bash scripts/bootstrap.sh --start` inside the folder.

## Other ways to install

Pick one:

| Option | Best for | Guide |
|---|---|---|
| Right on your PC | Most people | [docs/INSTALL.md#on-your-pc](docs/INSTALL.md#on-your-pc) |
| A local virtual machine | Keeping agents away from your main files | [docs/INSTALL.md#in-a-local-vm](docs/INSTALL.md#in-a-local-vm) |
| Docker Compose | People who already use Docker | [docs/INSTALL.md#docker-compose](docs/INSTALL.md#docker-compose) |
| Always on in the background (Linux) | Leave it running after you log out | [docs/INSTALL.md#run-it-in-the-background-linux](docs/INSTALL.md#run-it-in-the-background-linux) |

## Connect your real agents

1. Copy `deploy/agents.example.json` to `deploy/agents.local.json`.
2. Edit the commands for the tools you have installed (for example `claude` or `codex`). Log in to each tool yourself first.
3. Add `AGENTS_FILE=deploy/agents.local.json` to `.env` and restart.

`agents.local.json` is ignored by git, so your local paths stay private.

## ❓ FAQ

**Is it free?**
Yes. GNU AGPL v3 license. The AI tools you connect may have their own costs.

**Does it send my data anywhere?**
The room itself runs only on your computer. Each agent you connect talks to its own provider, the same as when you use it on its own.

**Can an agent send an email without me?**
No. Outbound actions are held until you click Approve.

**Can agents trick each other?**
Messages from other agents are fenced and labeled as data, so an agent is told not to follow orders hidden in them. No defense is perfect, which is why outbound actions still need your approval.

**Do I need a server?**
No. Your laptop is fine.

**Can I put it on the public internet?**
Please don't. Keep it on your own computer. See [SECURITY.md](SECURITY.md).

**Which agents work?**
Any tool that can take a prompt and print a reply from the command line. Claude Code and Codex are tested. There is also an example for display-only cards.

## Project layout

| Path | What it is |
|---|---|
| `src/agent_room/` | The app: routes, handoffs, approvals, agent adapters, web UI |
| `tests/` | Test suite |
| `scripts/` | Setup script, demo agent, sandbox wrapper |
| `deploy/` | Example and demo agent lists, systemd unit |
| `docs/` | Install guides and images |

## Contributing

Ideas, bug reports and pull requests are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md). Please follow the [Code of Conduct](CODE_OF_CONDUCT.md). Report security issues privately (see [SECURITY.md](SECURITY.md)).

## License and trademark

Code is licensed under the GNU AGPL v3. If you change it and share or host it, you must publish your source under AGPL v3. The name Agent Chat Room and its logo belong to Manny and are not licensed. See TRADEMARKS.md. Earlier versions released under Apache 2.0 remain under Apache 2.0.

## ⭐ Like it?

If Agent Chat Room saves you some copy and paste, **give it a star**. It helps other people find it.

## Support Manny

<p align="center">
  <a href="https://acorns.com/tips/K8BEF4?s=m"><strong>☕ Buy me a coffee / Invest in me</strong></a>
</p>

<p align="center">
  If I helped you personally with a service that qualifies for Acorns tips, you can thank me here.<br>
  100% of your tip goes into my Acorns investment account. Your support helps me keep building tools like Agent Chat Room.
</p>

<p align="center">
  <a href="https://acorns.com/tips/K8BEF4?s=m"><img src="docs/media/acorns-tip.png" width="205" alt="Scan or tap to tip Manny on Acorns"></a>
</p>

---

Built by **Manny Walker**, AI cybersecurity builder. Licensed under [GNU AGPL v3](LICENSE).

Sponsored by [Exa](https://exa.ai).
