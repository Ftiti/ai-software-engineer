"""Sessions: one running execution per session, and cooperative cancellation."""

import asyncio
from collections.abc import Coroutine
from typing import Any, TypeVar

from app.runtime.exceptions import SessionBusy

T = TypeVar("T")


class Cancelled(Exception):
    """Raised inside an execution when it was cancelled."""


class CancellationToken:
    def __init__(self) -> None:
        self.reason = ""
        self._cancelled = False
        self._running: set[asyncio.Task[Any]] = set()

    @property
    def cancelled(self) -> bool:
        return self._cancelled

    def cancel(self, reason: str = "cancelled by the developer") -> None:
        self._cancelled, self.reason = True, reason
        for task in list(self._running):
            task.cancel()

    def check(self) -> None:
        if self._cancelled:
            raise Cancelled(self.reason)

    async def guard(self, work: Coroutine[Any, Any, T]) -> T:
        """Run ``work`` so that :meth:`cancel` interrupts it; raises :class:`Cancelled` then."""
        self.check()
        task = asyncio.ensure_future(work)
        self._running.add(task)
        try:
            return await task
        except asyncio.CancelledError:
            if self._cancelled:
                raise Cancelled(self.reason) from None
            raise
        finally:
            self._running.discard(task)


class SessionManager:
    def __init__(self) -> None:
        self._active: dict[str, str] = {}  # session -> execution id
        self._tokens: dict[str, CancellationToken] = {}  # execution id -> token

    def begin(self, session: str, execution_id: str) -> CancellationToken:
        running = self._active.get(session)
        if running is not None and running != execution_id:
            raise SessionBusy(
                f"Session {session!r} already runs execution {running}: wait for it, cancel it, "
                "or use another session"
            )
        self._active[session] = execution_id
        return self._tokens.setdefault(execution_id, CancellationToken())

    def end(self, session: str, execution_id: str) -> None:
        if self._active.get(session) == execution_id:
            del self._active[session]
        self._tokens.pop(execution_id, None)

    def token(self, execution_id: str) -> CancellationToken | None:
        """The token of a running execution (None when it is not running)."""
        return self._tokens.get(execution_id)

    def active(self, session: str) -> str | None:
        return self._active.get(session)
