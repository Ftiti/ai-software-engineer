"""The current task: notes and facts the agent needs now.

In-process (lost at restart), short-lived, bounded."""

from app.memory.schemas import MemoryKind, MemoryType
from app.memory.stores.base import BaseMemoryStore


class WorkingMemory(BaseMemoryStore):
    type = MemoryType.WORKING
    kinds = frozenset({MemoryKind.TASK, MemoryKind.NOTE, MemoryKind.FACT})
    scope_rule = "task"
    capacity = 50
