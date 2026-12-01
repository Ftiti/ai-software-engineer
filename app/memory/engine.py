"""The Memory Engine: the one entry point agents and orchestration use for memory.

remember(new)          store a memory in the scope its type requires (secrets redacted)
record_message(...)    add a conversation message; compress the session when it grows too long
recall(query)          ranked, explained memories (meaning, keywords, recency, importance)
update / forget        change or delete a memory
summarize(type, scope) a summary of a scope
context(...)           the memory context of an agent, cited, within a character budget
purge_expired()        delete expired memories (also done lazily)
"""

from datetime import datetime

from app.memory.compression import CompressionPolicy
from app.memory.exceptions import InvalidMemory
from app.memory.manager import MemoryManager
from app.memory.retriever import MemoryRetriever
from app.memory.schemas import (
    MemoryContext,
    MemoryHit,
    MemoryItem,
    MemoryKind,
    MemoryPatch,
    MemoryQuery,
    MemoryType,
    NewMemory,
    RecallResult,
    RecordedMessage,
    Summary,
)

# Share of the context budget per section, in order; an unused share passes to the next sections.
CONTEXT_SECTIONS: tuple[tuple[str, float], ...] = (
    ("Current task", 0.15),
    ("Conversation summary", 0.20),
    ("Recent messages", 0.30),
    ("Project decisions and facts", 0.25),
    ("Developer preferences", 0.10),
)
RECENT_MESSAGES = 10


class MemoryEngine:
    def __init__(
        self,
        manager: MemoryManager,
        retriever: MemoryRetriever,
        compression: CompressionPolicy | None = None,
        *,
        top_k: int = 8,
        max_top_k: int = 50,
        context_chars: int = 4000,
    ) -> None:
        self._manager = manager
        self._retriever = retriever
        self._compression = compression
        self._top_k = top_k
        self._max_top_k = max_top_k
        self._context_chars = context_chars

    async def remember(
        self,
        new: NewMemory,
        *,
        session: str | None = None,
        project: str | None = None,
        task: str | None = None,
    ) -> MemoryItem:
        await self._manager.maybe_purge()
        scope = new.scope or self._manager.scope_for(new.type, session=session, project=project, task=task)
        return await self._manager.store_for(new.type).store(new, scope)

    async def record_message(
        self, session: str, role: str, content: str, *, project: str | None = None
    ) -> RecordedMessage:
        item = await self.remember(
            NewMemory(content=content, type=MemoryType.CONVERSATION, kind=MemoryKind.MESSAGE, role=role),
            session=session,
        )
        report = await self._compression.maybe_compress(session, project) if self._compression else None
        return RecordedMessage(item=item, compression=report)

    async def recall(self, query: MemoryQuery) -> RecallResult:
        k = query.k or self._top_k
        if k > self._max_top_k:
            raise InvalidMemory(f"k must be at most {self._max_top_k} (MEMORY_MAX_TOP_K)")
        await self._manager.maybe_purge()
        return await self._retriever.recall(query.model_copy(update={"k": k}))

    async def get(self, memory_id: str) -> MemoryItem:
        return (await self._manager.locate(memory_id))[1]

    async def update(self, memory_id: str, patch: MemoryPatch) -> MemoryItem:
        store, _ = await self._manager.locate(memory_id)
        return await store.update(memory_id, patch)

    async def forget(self, memory_id: str) -> None:
        store, _ = await self._manager.locate(memory_id)
        await store.delete(memory_id)

    async def summarize(self, memory_type: MemoryType, scope: str) -> Summary:
        return await self._manager.store_for(memory_type).summarize(scope)

    async def purge_expired(self) -> int:
        return await self._manager.purge_expired()

    async def embed_pending(self) -> int:
        return sum([await store.embed_pending() for store in self._manager.stores])

    async def context(
        self,
        query: str,
        *,
        session: str | None = None,
        project: str | None = None,
        task: str | None = None,
        max_chars: int | None = None,
    ) -> MemoryContext:
        budget = self._context_chars if max_chars is None else max_chars
        if budget < 200:
            raise InvalidMemory("max_chars must be at least 200")
        sections = await self._sections(query, session=session, project=project, task=task)
        text, truncated = "", False
        used: dict[str, int] = {}
        citations: list[str] = []
        carried = 0
        for (title, share), items in zip(CONTEXT_SECTIONS, sections, strict=True):
            allowance = int(budget * share) + carried
            block, count = f"## {title}\n", 0
            for item in items:
                number = len(citations) + 1
                line = f"[m{number}] {_describe(item)}: {item.content.strip()}\n"
                if len(block) + len(line) > allowance:
                    truncated = True
                    continue
                block += line
                citations.append(f"m{number}={item.id}")
                count += 1
            if count:
                text += block + "\n"
                used[title] = len(block)
                carried = max(0, allowance - len(block))
            else:
                carried = allowance
        if not text:
            text = "No memory is relevant yet."
        return MemoryContext(
            context=text.strip(),
            sections=used,
            citations=citations,
            characters=len(text.strip()),
            truncated=truncated,
        )

    async def _sections(
        self, query: str, *, session: str | None, project: str | None, task: str | None
    ) -> list[list[MemoryItem]]:
        stores = {s.type: s for s in self._manager.stores}
        working = stores.get(MemoryType.WORKING)
        conversation = stores.get(MemoryType.CONVERSATION)
        task_items = await working.list(task or session or "default", limit=5) if working else []
        summaries, recent = [], []
        if conversation and session:
            summaries = await conversation.list(session, kinds=[MemoryKind.SUMMARY], limit=1)
            recent = list(
                reversed(await conversation.list(session, kinds=[MemoryKind.MESSAGE], limit=RECENT_MESSAGES))
            )
        decisions = await self._recalled(query, MemoryType.PROJECT, project) if project else []
        preferences = await self._recalled(query, MemoryType.LONG_TERM, "global")
        return [task_items, summaries, recent, decisions, preferences]

    async def _recalled(self, query: str, memory_type: MemoryType, scope: str | None) -> list[MemoryItem]:
        if memory_type not in {s.type for s in self._manager.stores}:
            return []
        result = await self._retriever.recall(
            MemoryQuery(text=query, types=[memory_type], scopes=[scope] if scope else [], k=self._top_k)
        )
        return [hit.item for hit in result.hits]


def _describe(item: MemoryItem) -> str:
    when: datetime = item.created_at
    who = f"{item.role} " if item.role else ""
    return f"{item.type}/{item.kind} {who}{when:%Y-%m-%d %H:%M}"


__all__ = ["CONTEXT_SECTIONS", "MemoryEngine", "MemoryHit"]
