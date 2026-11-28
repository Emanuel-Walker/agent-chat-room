"""Run the room server: python -m agent_room"""

from __future__ import annotations

import uvicorn

from agent_room.config import load_settings


def main() -> None:
    settings = load_settings()
    uvicorn.run(
        "agent_room.app:create_app",
        factory=True,
        host=settings.host,
        port=settings.port,
    )


if __name__ == "__main__":
    main()
