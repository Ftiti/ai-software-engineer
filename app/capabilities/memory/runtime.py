"""Adapters: the Memory Engine for the agent runtime.

* :class:`MemoryContextSource` gives the runtime what the platform remembers (task, conversation,
  decisions, preferences) before planning;
* :class:`MemoryRecorder` subscribes to runtime events and records the request and the response in the
  session's conversation memory (compression and decision extraction then apply). Recording runs in the
  background, in order, so a slow summary never delays an execution.
"""

import asyncio
import logging
from typing import Any

from app.memory import MemoryEngine
from app.memory.exceptions import MemoryEngineError
from app.runtime import (
    ContextPiece,
    EventBus,
    ExecutionContext,
    ExecutionFailed,
    ExecutionFinished,
    ExecutionWaiting,
    RequestStarted,
    RuntimeEvent,
    SourceUnavailable,
)

logger = logging.getLogger(__name__)


class MemoryContextSource:
    """Implements :class:`app.runtime.ContextSource`."""

    name = "memory"
    kind = "memory"

    def __init__(self, engine: MemoryEngine, *, max_chars: int = 2000) -> None:
        self._engine = engine
        self._max_chars = max_chars

    async def load(self, context: ExecutionContext) -> ContextPiece:
        try:
            memory = await self._engine.context(
                context.request,
                session=context.session_id,
                project=context.project_id,
                max_chars=self._max_chars,
            )
        except MemoryEngineError as exc:
            raise SourceUnavailable(str(exc)) from exc
        text = "" if not memory.citations else memory.context
        return ContextPiece(source=self.name, kind=self.kind, text=text, citations=memory.citations)


class MemoryRecorder:
    """Records the conversation of every execution in memory, in the background and in order."""

    def __init__(self, engine: MemoryEngine) -> None:
        self._engine = engine
        self._lock = asyncio.Lock()  # FIFO: messages are recorded in the order of the events
        self._pending: set[asyncio.Task[Any]] = set()
        self._projects: dict[str, str | None] = {}  # execution id -> project id

    def subscribe(self, bus: EventBus) -> None:
        bus.subscribe(RuntimeEvent, self.on_event)

    async def on_event(self, event: RuntimeEvent) -> None:
        if isinstance(event, RequestStarted):
            self._projects[event.execution_id] = event.project_id
            self._record(event, "user", event.request)
        elif isinstance(event, ExecutionFinished | ExecutionFailed) and event.response:
            self._record(event, "assistant", event.response)
            self._projects.pop(event.execution_id, None)
        elif isinstance(event, ExecutionWaiting) and event.message:
            self._record(event, "assistant", event.message)

    async def flush(self) -> None:
        """Wait until every message has been recorded."""
        while self._pending:
            await asyncio.gather(*list(self._pending), return_exceptions=True)

    def _record(self, event: RuntimeEvent, role: str, content: str) -> None:
        project = self._projects.get(event.execution_id)
        task = asyncio.create_task(self._write(event.session_id, role, content, project))
        self._pending.add(task)
        task.add_done_callback(self._pending.discard)

    async def _write(self, session: str, role: str, content: str, project: str | None) -> None:
        async with self._lock:
            try:
                await self._engine.record_message(session, role, content, project=project)
            except Exception:  # memory is an aid: never fatal to the runtime
                logger.exception("Could not record a %s message in memory", role)
