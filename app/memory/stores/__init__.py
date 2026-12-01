"""Memory types: one interface (:class:`MemoryStore`), one implementation (:class:`BaseMemoryStore`),
five declarative types. To add a type, subclass :class:`BaseMemoryStore` and register it in the manager."""

from app.memory.stores.base import DEFAULT_IMPORTANCE, BaseMemoryStore
from app.memory.stores.conversation import ConversationMemory
from app.memory.stores.long_term import LongTermMemory
from app.memory.stores.project import ProjectMemory
from app.memory.stores.session import SessionMemory
from app.memory.stores.working import WorkingMemory

MEMORY_TYPES: tuple[type[BaseMemoryStore], ...] = (
    WorkingMemory,
    ConversationMemory,
    SessionMemory,
    ProjectMemory,
    LongTermMemory,
)

__all__ = [
    "DEFAULT_IMPORTANCE",
    "MEMORY_TYPES",
    "BaseMemoryStore",
    "ConversationMemory",
    "LongTermMemory",
    "ProjectMemory",
    "SessionMemory",
    "WorkingMemory",
]
