"""Decisions, conventions and facts of a project.

Kept across sessions; a decision with the same subject supersedes older ones."""

from app.memory.schemas import MemoryKind, MemoryType
from app.memory.stores.base import BaseMemoryStore


class ProjectMemory(BaseMemoryStore):
    type = MemoryType.PROJECT
    kinds = frozenset({MemoryKind.DECISION, MemoryKind.FACT, MemoryKind.NOTE, MemoryKind.SUMMARY})
    scope_rule = "project"
