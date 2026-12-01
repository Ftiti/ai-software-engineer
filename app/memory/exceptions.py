"""Errors of the memory engine. Messages are written for the LLM and the developer."""


class MemoryEngineError(Exception):
    """Base class: an expected failure reported to the caller, never a crash."""


class MemoryNotFound(MemoryEngineError):
    """No living memory has this id (unknown, deleted or expired)."""


class InvalidMemory(MemoryEngineError):
    """The memory or the query is invalid (empty content, kind not allowed for the type, bad k...)."""


class MemoryStorageUnavailable(MemoryEngineError):
    """The memory storage is unavailable or corrupted."""


class SummarizationError(MemoryEngineError):
    """No summary could be produced."""
