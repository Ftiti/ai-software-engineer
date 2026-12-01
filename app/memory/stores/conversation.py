"""Messages of a session, compressed into a rolling summary when long (see compression)."""

from app.memory.schemas import MemoryKind, MemoryType
from app.memory.stores.base import BaseMemoryStore


class ConversationMemory(BaseMemoryStore):
    type = MemoryType.CONVERSATION
    kinds = frozenset({MemoryKind.MESSAGE, MemoryKind.SUMMARY})
    scope_rule = "session"
