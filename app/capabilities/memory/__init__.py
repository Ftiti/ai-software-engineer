"""Memory capability: exposes the memory engine (``app/memory``) as tools.

tool.py ─► MemoryEngine        capability.py builds it; scope.py resolves the project of a tool call.
"""

from app.capabilities.memory.capability import (
    assemble_memory_engine,
    build_memory_capability,
    build_memory_engine,
)
from app.capabilities.memory.scope import ProjectScopes

__all__ = ["ProjectScopes", "assemble_memory_engine", "build_memory_capability", "build_memory_engine"]
