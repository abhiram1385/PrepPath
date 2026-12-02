"""Attempt limits and session expiry for login (our own code).

Supabase limits requests per IP address, but every student reaches Supabase
from the app host's address, so those limits are shared by everyone. These
limits are per username instead. They live in the app's memory: one copy per
server process, emptied when the app restarts. That is enough to stop someone
guessing a password or code, but it is not a database record.

Supabase's own session limits (time-box, inactivity timeout) need a paid
plan, so SessionClock signs a student out after a quiet hour or a long day.
"""

import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field

from preppath import config


class Limiter:
    """At most `limit` events per key in a sliding window of `window` seconds."""

    def __init__(self, limit: int, window: float, clock=time.monotonic):
        self.limit, self.window, self.clock = limit, window, clock
        self._events: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()  # shared by every session in the process

    def wait_seconds(self, key: str) -> int:
        """0 if the key may try now, else the seconds until it may."""
        with self._lock:
            events = self._recent(key)
            if len(events) < self.limit:
                return 0
            return max(1, int(events[0] + self.window - self.clock() + 0.999))

    def record(self, key: str) -> None:
        with self._lock:
            self._recent(key).append(self.clock())

    def clear(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)

    def _recent(self, key: str) -> deque:
        events, now = self._events[key], self.clock()
        while events and events[0] <= now - self.window:
            events.popleft()
        return events


@dataclass
class Limits:
    failures: Limiter = field(default_factory=lambda: Limiter(
        config.FAILED_LOGIN_LIMIT, config.FAILED_LOGIN_WINDOW_MINUTES * 60))
    emails: Limiter = field(default_factory=lambda: Limiter(config.CODE_EMAIL_LIMIT, 3600))


def wait_text(seconds: int) -> str:
    minutes = (seconds + 59) // 60
    return f"Too many attempts for this username. Try again in {minutes} minute{'s' if minutes != 1 else ''}."


class SessionClock:
    """Tracks one browser session's login time and last activity."""

    def __init__(self, clock=time.time):
        self.clock = clock
        self.started = self.last_seen = clock()

    def expired(self) -> bool:
        now = self.clock()
        return (now - self.last_seen > config.SESSION_IDLE_MINUTES * 60
                or now - self.started > config.SESSION_MAX_HOURS * 3600)

    def touch(self) -> None:
        self.last_seen = self.clock()
