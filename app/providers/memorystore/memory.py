"""In-process memory repository: no persistence. Used by working memory and tests."""

import asyncio
import re
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import datetime
from typing import Any

from app.providers.memorystore.base import MemoryRecord, MemoryRepository, RecordFilter, check_fields

_WORD = re.compile(r"\w+")


class InProcessMemoryRepository(MemoryRepository):
    name = "memory"

    def __init__(self) -> None:
        self._records: dict[str, MemoryRecord] = {}
        self._lock = asyncio.Lock()

    async def add(self, record: MemoryRecord) -> None:
        async with self._lock:
            self._records[record.id] = record

    async def get(self, record_id: str) -> MemoryRecord | None:
        return self._records.get(record_id)

    async def update(self, record_id: str, fields: Mapping[str, Any]) -> MemoryRecord | None:
        check_fields(fields)
        async with self._lock:
            record = self._records.get(record_id)
            if record is None:
                return None
            values: dict[str, Any] = {k: tuple(v) if k == "tags" else v for k, v in fields.items()}
            updated = replace(record, **values)
            self._records[record_id] = updated
            return updated

    async def delete(self, record_ids: Sequence[str]) -> int:
        async with self._lock:
            return sum(self._records.pop(i, None) is not None for i in record_ids)

    async def query(
        self, where: RecordFilter, *, oldest_first: bool = False, limit: int | None = None
    ) -> list[MemoryRecord]:
        found = sorted(
            (r for r in self._records.values() if where.matches(r)),
            key=lambda r: (r.created_at, r.id),
            reverse=not oldest_first,
        )
        return found[:limit] if limit is not None else found

    async def keyword(self, text: str, where: RecordFilter, limit: int) -> list[tuple[MemoryRecord, float]]:
        terms = {t.lower() for t in _WORD.findall(text)}
        if not terms:
            return []
        scored = []
        for record in self._records.values():
            if not where.matches(record):
                continue
            words = [w.lower() for w in _WORD.findall(record.content)]
            matched = terms & set(words)
            if matched:
                score = len(matched) / len(terms) + 0.01 * sum(words.count(t) for t in matched)
                scored.append((record, round(score, 4)))
        return sorted(scored, key=lambda item: (-item[1], item[0].id))[:limit]

    async def count(self, where: RecordFilter) -> int:
        return sum(where.matches(r) for r in self._records.values())

    async def purge_expired(self, now: datetime) -> list[str]:
        async with self._lock:
            expired = [
                i for i, r in self._records.items() if r.expires_at is not None and r.expires_at <= now
            ]
            for record_id in expired:
                del self._records[record_id]
            return expired
