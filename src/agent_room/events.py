"""In-memory fan-out for Server-Sent Events."""

from __future__ import annotations

import asyncio
import threading
from typing import Any


# Live streams at once. A phone and a laptop with a few tabs fit well under this.
MAX_SUBSCRIBERS = 10


class TooManyStreams(Exception):
    pass


class EventHub:
    def __init__(self, max_subscribers: int = MAX_SUBSCRIBERS) -> None:
        self.max_subscribers = max_subscribers
        self._subs: list[asyncio.Queue] = []
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None

    def set_loop(self, loop: asyncio.AbstractEventLoop | None) -> None:
        self._loop = loop

    def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=100)
        with self._lock:
            if len(self._subs) >= self.max_subscribers:
                raise TooManyStreams()
            self._subs.append(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        with self._lock:
            if queue in self._subs:
                self._subs.remove(queue)

    def publish(self, event: dict[str, Any]) -> None:
        with self._lock:
            subs = list(self._subs)
        loop = self._loop
        for queue in subs:
            if loop is not None:
                loop.call_soon_threadsafe(self._put, queue, event)
            else:
                self._put(queue, event)

    @staticmethod
    def _put(queue: asyncio.Queue, event: dict[str, Any]) -> None:
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            try:
                queue.get_nowait()
                queue.put_nowait(event)
            except Exception:
                pass
