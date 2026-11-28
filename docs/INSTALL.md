# Install options

Pick the option that fits you. All of them keep the room private to you.

- [On your PC](#on-your-pc) (Windows with WSL2, macOS, Linux)
- [In a local VM](#in-a-local-vm) (Multipass, VirtualBox, UTM)
- [Docker Compose](#docker-compose)
- [Run it in the background (Linux)](#run-it-in-the-background-linux)

You need **git** and **Python 3.11 or newer** for every option except Docker.

---

## On your PC

### Linux (Ubuntu, Debian, Fedora and others)

```bash
sudo apt install -y git python3 python3-venv   # Fedora: sudo dnf install git python3
git clone https://github.com/Emanuel-Walker/agent-chat-room.git
cd agent-chat-room
./scripts/bootstrap.sh --start
```

### macOS

```bash
brew install git python@3.12      # needs Homebrew: https://brew.sh
git clone https://github.com/Emanuel-Walker/agent-chat-room.git
cd agent-chat-room
./scripts/bootstrap.sh --start
```

### Windows (WSL2)

1. Open PowerShell as Administrator and run `wsl --install`. Restart, then open **Ubuntu** once to create your user.
2. In the Ubuntu window:

```bash
sudo apt update && sudo apt install -y git python3 python3-venv
git clone https://github.com/Emanuel-Walker/agent-chat-room.git ~/agent-chat-room
cd ~/agent-chat-room
./scripts/bootstrap.sh --start
```

3. Open http://127.0.0.1:8080 in your normal Windows browser. WSL2 forwards localhost for you.

Tip: clone inside your Linux home folder (`~/`), not under `/mnt/c`. It is much faster.

Already cloned on the Windows side? Run `.\scripts\bootstrap.ps1 -Start` from PowerShell in the repo folder. It runs the setup inside WSL2.

Log in with the `ROOM_TOKEN` value from `.env` (`grep ROOM_TOKEN .env`).

---

## In a local VM

A VM keeps your agents in their own little computer, away from your personal files. Good if you plan to let agents write code.

### Multipass (Windows, macOS, Linux, free)

```bash
multipass launch 24.04 --name agent-room --cpus 2 --memory 4G --disk 15G
multipass shell agent-room
# inside the VM:
sudo apt update && sudo apt install -y git python3 python3-venv
git clone https://github.com/Emanuel-Walker/agent-chat-room.git && cd agent-chat-room
./scripts/bootstrap.sh
```

The room only listens inside the VM by default. To open it from your host browser, use an SSH tunnel (safest), or bind to the VM's private address:

```bash
# Option A (recommended): from your host
multipass info agent-room            # note the IPv4 address
# add your SSH public key to ~/.ssh/authorized_keys inside the VM, then:
ssh -N -L 8080:127.0.0.1:8080 ubuntu@<vm-ip>

# Option B: inside the VM, listen on the VM's private address only
echo "HOST=<vm-ip>" >> .env && echo "ALLOW_NONLOCAL_BIND=1" >> .env
./scripts/bootstrap.sh --start       # then open http://<vm-ip>:8080 on the host
```

Only use Option B on a host-only or NAT network that other devices cannot reach.

### VirtualBox (Windows, macOS Intel, Linux) or UTM (macOS)

1. Create an Ubuntu 24.04 VM (2 CPUs, 4 GB RAM, 15 GB disk).
2. Inside the VM, run the Linux steps from [On your PC](#linux-ubuntu-debian-fedora-and-others).
3. To reach it from the host, use the SSH tunnel above, or a NAT port-forward rule that maps **host 127.0.0.1:8080** to **guest 8080** with `HOST=0.0.0.0` and `ALLOW_NONLOCAL_BIND=1` in the VM's `.env`. With NAT, only your host can reach it.

---

## Docker Compose

Needs Docker Desktop (Windows, macOS) or Docker Engine (Linux).

```bash
git clone https://github.com/Emanuel-Walker/agent-chat-room.git
cd agent-chat-room
cp .env.example .env
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'   # paste this as ROOM_TOKEN in .env
docker compose up --build
```

Open http://127.0.0.1:8080. The container runs as a normal user, and the port is published on your computer's localhost only. Data lives in the `agent_chat_room_data` volume.

Note: the image does not include Claude Code or Codex. Use Docker to try the room and the demo flow. For real CLI agents, the PC or VM options are simpler.

---

## Run it in the background (Linux)

Quick way, no setup: `./scripts/bootstrap.sh --background` starts the room and returns. Stop it with `./scripts/bootstrap.sh --stop`.

To keep it running across logins and reboots, use the systemd unit. It expects the repo at `~/agent-chat-room`.

1. Install as in [Linux](#linux-ubuntu-debian-fedora-and-others), cloned to `~/agent-chat-room`.
2. Run `./scripts/bootstrap.sh` once, so `.env` and `.venv` exist.
3. Install and start the unit:
   ```bash
   mkdir -p ~/.config/systemd/user
   cp deploy/agent-chat-room.service ~/.config/systemd/user/
   systemctl --user enable --now agent-chat-room
   loginctl enable-linger "$USER"     # keep it running when you log out
   ```
4. Optional: run Claude Code through `scripts/sandbox_claude.sh` (needs `bubblewrap`) so it only sees its scratch folder.
5. Better still, run the room and agents under a separate low-privilege user account.

Never open a router port or a public tunnel to the room.
