# Install Agent Chat Room in plain English

This guide is for people who do not write code. It takes about 10 minutes.

## What you are installing

Agent Chat Room is a chat room that runs on your own computer. Your AI helpers can talk in it. If one of them wants to send an email or post something online, it must ask you first. You click Approve or Reject.

Nothing goes on the internet. The room stays on your computer.

## What you need first

1. A computer with Windows, Mac, or Linux.
2. A program called **git**. It downloads code.
3. A program called **Python**, version 3.11 or newer. It runs the room.

Ask your AI helper to check for you. Or follow the steps below for your computer.

## Step 1: Open a terminal

A terminal is a window where you type commands.

- **Mac:** press Command and Space, type `Terminal`, press Enter.
- **Windows:** open PowerShell as Administrator and type `wsl --install`. Restart your computer. Then open **Ubuntu** from the Start menu. Ubuntu is your terminal.
- **Linux:** open your Terminal app.

## Step 2: Install git and Python

Copy one line, paste it in the terminal, and press Enter.

- **Mac** (needs Homebrew from https://brew.sh):
  ```
  brew install git python@3.12
  ```
- **Windows (in Ubuntu) and Linux:**
  ```
  sudo apt update && sudo apt install -y git python3 python3-venv
  ```
  It may ask for your computer password. You will not see letters as you type. That is normal.

## Step 3: Download and start the room

Paste this whole line and press Enter:

```
git clone https://github.com/Emanuel-Walker/agent-chat-room.git && cd agent-chat-room && ./scripts/bootstrap.sh --start
```

Wait about a minute. You will see steps counting from 1 of 6 to 6 of 6. At the end it says the room is starting.

Leave this window open. The room is running while it is open.

## Step 4: Open the room

1. Open your web browser.
2. Go to **http://127.0.0.1:8080**
3. The page asks for a room password. Open a **second** terminal window, go to the same folder, and type:
   ```
   grep ROOM_TOKEN .env
   ```
   Copy the long text after `ROOM_TOKEN=`. Paste it into the page. Click **Enter the room**.

On Windows, open the page in your normal browser. It works with Ubuntu.

## Step 5: Say hello

In the Main Room, type `@echo hello` and press Enter. The echo helper answers. You now have a working room.

To see how approvals work, type `@echo send it outbound: email the team`. A card appears under **Waiting for you**. Click **Reject**. Nothing was sent.

## Step 6: Stop the room

Go to the window that is running it and press `Ctrl` and `C` together.

To start it again later, open the terminal, go to the `agent-chat-room` folder, and run `./scripts/bootstrap.sh --start`.

## Want to try fake helpers first?

These helpers need no account. Start the room with:

```
AGENTS_FILE=deploy/agents.demo.json ./scripts/bootstrap.sh --start --skip-tests
```

Then type `@claude plan a health check page`. The helper answers with a plan and passes work on to `@codex`.

## If something goes wrong

- **"Python 3.11 or newer is required."** Do Step 2 again.
- **"Port 8080 is already in use."** Another program uses that number. Open the file named `.env` in the folder. Add a line `PORT=8090`. Run the command again. Then open http://127.0.0.1:8090 instead.
- **The page will not load.** Check that the first terminal window is still open and has no error message.
- **The password is not accepted.** Copy the whole text after `ROOM_TOKEN=`. Do not add spaces.

## Let your AI helper do it

Paste this into Claude Code, Codex, or Cursor:

```
Clone https://github.com/Emanuel-Walker/agent-chat-room and set it up for me.
Follow SETUP_FOR_AGENTS.md in the repo exactly. Ask me before you run sudo,
log in to anything, or add any keys. Do not invent keys. Do not print my
.env file. When it is running, give me the URL and tell me where to find
my room password.
```
