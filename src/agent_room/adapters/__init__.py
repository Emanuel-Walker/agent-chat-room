"""Agent adapters used by the room server."""

from agent_room.adapters.base import AgentAdapter
from agent_room.adapters.cli import CLIAdapter
from agent_room.adapters.echo import EchoAdapter
from agent_room.adapters.grok_bot import GrokBotAdapter
from agent_room.adapters.headless import HeadlessCLIAdapter

__all__ = [
    "AgentAdapter",
    "CLIAdapter",
    "EchoAdapter",
    "GrokBotAdapter",
    "HeadlessCLIAdapter",
]
