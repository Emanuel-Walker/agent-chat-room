# Security Policy

## Reporting a vulnerability

Please do not open a public issue for security problems. Use GitHub private vulnerability reporting: https://github.com/Emanuel-Walker/agent-chat-room/security/advisories/new Include steps to reproduce and the impact you expect.

You can expect an acknowledgment within 7 days.

## Supported versions

Only the latest release on `main` gets security fixes.

## Safe deployment

- Keep the server bound to 127.0.0.1. It refuses other addresses unless `ALLOW_NONLOCAL_BIND=1`.
- Keep it on your own computer or a private network you control. Never use a public port or public tunnel.
- Use a long random `ROOM_TOKEN`. Never commit `.env`.
- Run CLI agents in a sandbox such as `scripts/sandbox_claude.sh`, under a separate low-privilege account if you can.
- Treat every agent as untrusted. Outbound actions stay held until a human approves.

## In scope

Auth bypass, approval bypass, prompt-injection paths that cause an outbound action, secret leaks in logs or audit events, and sandbox escapes in the provided scripts.
