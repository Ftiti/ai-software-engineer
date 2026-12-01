"""Caches of the knowledge engine.

* :class:`LRUCache`: a small bounded mapping (query embeddings, search results).
* :class:`IndexVersions`: a counter per collection, increased on every write. Search results are
  cached under the version they were computed for, so an index change makes them unreachable: no
  stale result is ever served (NFR-004).
"""

from collections import OrderedDict
from collections.abc import Hashable
from typing import Generic, TypeVar

V = TypeVar("V")


class LRUCache(Generic[V]):
    def __init__(self, max_entries: int = 256) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be at least 1")
        self._max_entries = max_entries
        self._entries: OrderedDict[Hashable, V] = OrderedDict()

    def get(self, key: Hashable) -> V | None:
        value = self._entries.get(key)
        if value is not None:
            self._entries.move_to_end(key)
        return value

    def put(self, key: Hashable, value: V) -> None:
        self._entries[key] = value
        self._entries.move_to_end(key)
        while len(self._entries) > self._max_entries:
            self._entries.popitem(last=False)

    def clear(self) -> None:
        self._entries.clear()

    def __len__(self) -> int:
        return len(self._entries)


class IndexVersions:
    def __init__(self) -> None:
        self._versions: dict[str, int] = {}

    def get(self, collection: str) -> int:
        return self._versions.get(collection, 0)

    def bump(self, collection: str) -> None:
        self._versions[collection] = self.get(collection) + 1
