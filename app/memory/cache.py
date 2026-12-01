"""Recall cache: results are cached under the memory *version*, which every write increases, so a
cached answer never outlives a change (NFR-004)."""

from collections import OrderedDict
from collections.abc import Hashable

from app.memory.schemas import RecallResult


class MemoryVersion:
    def __init__(self) -> None:
        self.value = 0

    def bump(self) -> None:
        self.value += 1


class RecallCache:
    def __init__(self, version: MemoryVersion, max_entries: int = 256) -> None:
        self._version = version
        self._max_entries = max_entries
        self._entries: OrderedDict[Hashable, RecallResult] = OrderedDict()

    def get(self, key: Hashable) -> RecallResult | None:
        value = self._entries.get((self._version.value, key))
        if value is not None:
            self._entries.move_to_end((self._version.value, key))
        return value

    def put(self, key: Hashable, result: RecallResult) -> None:
        self._entries[(self._version.value, key)] = result
        while len(self._entries) > self._max_entries:
            self._entries.popitem(last=False)
