"""The developer's preferences and lessons learned, across projects. Kept."""

from app.memory.schemas import MemoryKind, MemoryType
from app.memory.stores.base import BaseMemoryStore


class LongTermMemory(BaseMemoryStore):
    type = MemoryType.LONG_TERM
    kinds = frozenset({MemoryKind.PREFERENCE, MemoryKind.FACT, MemoryKind.NOTE})
    scope_rule = "global"
