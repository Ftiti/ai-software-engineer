"""Notes and state of a session: what is in progress, what was tried."""

from app.memory.schemas import MemoryKind, MemoryType
from app.memory.stores.base import BaseMemoryStore


class SessionMemory(BaseMemoryStore):
    type = MemoryType.SESSION
    kinds = frozenset({MemoryKind.NOTE, MemoryKind.FACT, MemoryKind.TASK, MemoryKind.SUMMARY})
    scope_rule = "session"
