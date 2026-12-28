"""Rate limits and clean-up, so that quotas and memory do not run out."""

import asyncio
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass, field


class RateLimit:
    """Allow a number of events per key within a sliding time window."""

    def __init__(
        self, events: int, seconds: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._events = events
        self._seconds = seconds
        self._clock = clock
        self._seen: dict[str, deque[float]] = {}

    def allow(self, key: str) -> bool:
        now = self._clock()
        seen = self._seen.setdefault(key, deque())
        while seen and seen[0] <= now - self._seconds:
            seen.popleft()
        if len(seen) >= self._events:
            return False
        seen.append(now)
        return True

    def forget(self, key: str) -> None:
        self._seen.pop(key, None)


@dataclass
class Session:
    last_used: float
    # Two questions in one conversation are answered one after the other.
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class Sessions:
    """Known conversations. Forgets idle ones, and the oldest when there are too many."""

    def __init__(
        self,
        forget: Callable[[str], None],
        *,
        idle_seconds: float = 1800,
        most: int = 1000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._forget = forget
        self._idle = idle_seconds
        self._most = most
        self._clock = clock
        self._sessions: OrderedDict[str, Session] = OrderedDict()  # oldest first

    def use(self, key: str) -> Session:
        now = self._clock()
        session = self._sessions.setdefault(key, Session(now))
        session.last_used = now
        self._sessions.move_to_end(key)
        for old, other in list(self._sessions.items()):
            too_many = len(self._sessions) > self._most
            if not too_many and other.last_used > now - self._idle:
                break
            if old != key and not other.lock.locked():
                del self._sessions[old]
                self._forget(old)
        return session

    def __len__(self) -> int:
        return len(self._sessions)
