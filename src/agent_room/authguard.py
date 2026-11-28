"""Count failed sign-ins across the whole room and slow down a guesser.

Why one global counter and not one per IP: behind a local reverse proxy every
caller looks like 127.0.0.1, so a per-IP limit would lock out the owner
together with the guesser.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from typing import Callable

log = logging.getLogger("agent_room")

WINDOW_SECONDS = 60.0
FREE_FAILURES = 10        # failures in the window before any slowdown
MAX_DELAY_SECONDS = 5.0   # cap, so a burst cannot tie up the server for long


class AuthGuard:
    def __init__(
        self,
        on_alert: Callable[[int], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._fails: deque[float] = deque()
        self._lock = threading.Lock()
        self._alerted_until = 0.0
        self.on_alert = on_alert
        self.clock = clock
        self.sleep = sleep

    def recent_failures(self) -> int:
        with self._lock:
            self._expire(self.clock())
            return len(self._fails)

    def failed(self, kind: str) -> None:
        """Record one failure. Past 10 in 60 s, wait 1 s per extra failure (up to 5 s).

        The log line holds the kind and the count only. Never the value that was tried.
        """
        now = self.clock()
        with self._lock:
            self._expire(now)
            self._fails.append(now)
            count = len(self._fails)
            alert = count >= FREE_FAILURES and now >= self._alerted_until
            if alert:
                # One #alerts notice per window, not one per failure.
                self._alerted_until = now + WINDOW_SECONDS
        log.warning("failed %s: %d in the last 60 s", kind, count)
        if alert and self.on_alert is not None:
            self.on_alert(count)
        extra = count - FREE_FAILURES
        if extra > 0:
            self.sleep(min(float(extra), MAX_DELAY_SECONDS))

    def _expire(self, now: float) -> None:
        while self._fails and now - self._fails[0] > WINDOW_SECONDS:
            self._fails.popleft()
