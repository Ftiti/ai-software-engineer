"""Health of MCP servers and the retry strategy.

* :class:`HealthTracker` turns successes, failures and latencies into a status: ``ready``; ``degraded``
  when slow (latency average above the threshold) or after a failure; ``unavailable`` after
  ``max_failures`` failures in a row. Availability is the success ratio of the last 50 operations.
* :class:`RetryPolicy` says when to retry: connections and reads always; a tool call only when it was not
  sent or the tool is read-only (a write that may have happened is never repeated).
* :class:`HealthMonitor` runs the heartbeat: a callback every ``interval`` seconds.
"""

import asyncio
import contextlib
import logging
import random
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from app.mcp.schemas import HealthReport, ServerStatus

logger = logging.getLogger(__name__)
WINDOW = 50
EWMA = 0.3


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 2
    base_delay: float = 0.5
    max_delay: float = 8.0
    jitter: float = 0.1

    def delay(self, attempt: int) -> float:
        """Seconds to wait before attempt ``attempt + 1`` (attempts count from 1)."""
        base = min(self.max_delay, self.base_delay * 2 ** (attempt - 1))
        return base * (1 + random.uniform(-self.jitter, self.jitter)) if base else 0.0

    @staticmethod
    def retryable_call(*, sent: bool, read_only: bool) -> bool:
        """Whether a failed tool call may be repeated without risking a second side effect."""
        return not sent or read_only


class HealthTracker:
    def __init__(
        self,
        *,
        degraded_latency_ms: float = 2000,
        max_failures: int = 3,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._degraded = degraded_latency_ms
        self._max_failures = max_failures
        self._now = now
        self._window: deque[bool] = deque(maxlen=WINDOW)
        self.latency_ms: float | None = None
        self.latency_avg_ms: float | None = None
        self.consecutive_failures = 0
        self.last_ok: datetime | None = None
        self.last_error: str | None = None
        self.checked_at: datetime | None = None

    def success(self, latency_ms: float | None = None) -> None:
        self._window.append(True)
        self.consecutive_failures = 0
        self.last_ok = self.checked_at = self._now()
        if latency_ms is not None:
            self.latency_ms = round(latency_ms, 2)
            previous = self.latency_avg_ms
            average = latency_ms if previous is None else EWMA * latency_ms + (1 - EWMA) * previous
            self.latency_avg_ms = round(average, 2)

    def failure(self, error: str) -> None:
        self._window.append(False)
        self.consecutive_failures += 1
        self.last_error = error
        self.checked_at = self._now()

    @property
    def availability(self) -> float | None:
        return round(sum(self._window) / len(self._window), 3) if self._window else None

    def status(self) -> ServerStatus:
        if self.consecutive_failures >= self._max_failures:
            return ServerStatus.UNAVAILABLE
        if self.consecutive_failures or (self.latency_avg_ms or 0) > self._degraded:
            return ServerStatus.DEGRADED
        return ServerStatus.READY

    def report(self, status: ServerStatus) -> HealthReport:
        return HealthReport(
            status=status,
            latency_ms=self.latency_ms,
            latency_avg_ms=self.latency_avg_ms,
            availability=self.availability,
            consecutive_failures=self.consecutive_failures,
            last_ok=self.last_ok,
            last_error=self.last_error,
            checked_at=self.checked_at,
        )


class HealthMonitor:
    """Calls ``beat`` every ``interval`` seconds until stopped (0 = disabled)."""

    def __init__(self, beat: Callable[[], Awaitable[None]], interval: float) -> None:
        self._beat = beat
        self._interval = interval
        self._task: asyncio.Task[None] | None = None

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self) -> None:
        if self._interval > 0 and not self.running:
            self._task = asyncio.create_task(self._run(), name="mcp-heartbeat")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _run(self) -> None:
        while True:
            await asyncio.sleep(self._interval)
            try:
                await self._beat()
            except Exception:  # the heartbeat never dies
                logger.exception("MCP heartbeat failed")
