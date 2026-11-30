"""Cache of analyzed projects.

A model is stored with the *fingerprint* of the files it was computed from (see
:meth:`ProjectAnalyzer.snapshot`); it is served only while a fresh scan gives the same fingerprint,
so an edited project is never answered from a stale analysis. :class:`ProjectCache` is the
interface; :class:`InMemoryProjectCache` keeps the most recently used models of the process.
A persistent cache can be plugged in through the interface without changing the engine.
"""

import threading
from abc import ABC, abstractmethod
from collections import OrderedDict

from app.capabilities.project.schemas import ProjectModel


class ProjectCache(ABC):
    @abstractmethod
    def get(self, root: str, fingerprint: str) -> ProjectModel | None:
        """The model of ``root`` if it was computed from files with this fingerprint."""

    @abstractmethod
    def put(self, root: str, fingerprint: str, model: ProjectModel) -> None: ...

    @abstractmethod
    def clear(self) -> None: ...


class InMemoryProjectCache(ProjectCache):
    """Thread-safe LRU cache of at most ``max_entries`` projects (tools run in worker threads)."""

    def __init__(self, max_entries: int = 8) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be at least 1")
        self._max_entries = max_entries
        self._entries: OrderedDict[str, tuple[str, ProjectModel]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, root: str, fingerprint: str) -> ProjectModel | None:
        with self._lock:
            entry = self._entries.get(root)
            if entry is None or entry[0] != fingerprint:
                return None
            self._entries.move_to_end(root)
            return entry[1]

    def put(self, root: str, fingerprint: str, model: ProjectModel) -> None:
        with self._lock:
            self._entries[root] = (fingerprint, model)
            self._entries.move_to_end(root)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)
