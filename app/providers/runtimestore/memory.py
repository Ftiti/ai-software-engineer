"""In-process execution store: tests, and ``RUNTIME_STORE=memory`` (lost at exit)."""

from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime

from app.providers.runtimestore.base import ExecutionStore, StoredEvent, StoredExecution


class InProcessExecutionStore(ExecutionStore):
    name = "memory"

    def __init__(self) -> None:
        self._executions: dict[str, StoredExecution] = {}
        self._events: dict[str, list[StoredEvent]] = defaultdict(list)

    async def save(self, execution: StoredExecution) -> None:
        self._executions[execution.id] = execution

    async def load(self, execution_id: str) -> StoredExecution | None:
        return self._executions.get(execution_id)

    async def recent(self, session: str | None = None, limit: int = 20) -> list[StoredExecution]:
        found = [e for e in self._executions.values() if session is None or e.session == session]
        return sorted(found, key=lambda e: e.updated_at, reverse=True)[:limit]

    async def append_events(self, execution_id: str, events: Sequence[StoredEvent]) -> None:
        self._events[execution_id].extend(events)

    async def events(self, execution_id: str) -> list[StoredEvent]:
        return list(self._events.get(execution_id, []))

    async def delete_older_than(self, when: datetime) -> int:
        old = [i for i, e in self._executions.items() if e.updated_at < when]
        for execution_id in old:
            del self._executions[execution_id]
            self._events.pop(execution_id, None)
        return len(old)
