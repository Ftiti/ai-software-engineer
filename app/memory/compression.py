"""Compression of long conversations: old messages become a rolling summary; their decisions survive.

When a session has more than ``max_messages`` messages, every message except the ``keep_recent`` most
recent ones is summarized, together with the previous summary. The new summary replaces the previous one
and the old messages. Decisions stated in those messages are stored as project decisions, so they are
never lost to summarization, and the context stays bounded however long the session lasts.
"""

from app.memory.schemas import CompressionReport, MemoryItem, MemoryKind, NewMemory
from app.memory.store import Summarizer
from app.memory.stores import ConversationMemory, ProjectMemory
from app.memory.summarizer import extract_decisions


class CompressionPolicy:
    def __init__(
        self,
        conversation: ConversationMemory,
        project: ProjectMemory,
        summarizer: Summarizer,
        *,
        max_messages: int = 60,
        keep_recent: int = 20,
    ) -> None:
        if keep_recent >= max_messages:
            raise ValueError("keep_recent must be lower than max_messages")
        self._conversation = conversation
        self._project = project
        self._summarizer = summarizer
        self._max = max_messages
        self._keep = keep_recent

    async def maybe_compress(self, session: str, project: str | None = None) -> CompressionReport | None:
        messages = list(reversed(await self._conversation.list(session, kinds=[MemoryKind.MESSAGE])))
        if len(messages) <= self._max:
            return None
        old, recent = messages[: -self._keep], messages[-self._keep :]
        previous = await self._conversation.list(session, kinds=[MemoryKind.SUMMARY], limit=1)
        summary = await self._summarizer.summarize(old, previous[0].content if previous else None)
        await self._conversation.store(
            NewMemory(
                content=summary.text,
                type=self._conversation.type,
                kind=MemoryKind.SUMMARY,
                metadata={
                    "covered": len(old) + (int(previous[0].metadata.get("covered", 0)) if previous else 0),
                    "method": str(summary.method),
                    "from": old[0].created_at.isoformat(),
                    "to": old[-1].created_at.isoformat(),
                },
            ),
            session,
        )
        await self._conversation.delete_many([m.id for m in old] + [p.id for p in previous])
        saved = await self._save_decisions(old, project)
        return CompressionReport(
            scope=session,
            summarized=len(old),
            kept=len(recent),
            decisions_saved=saved,
            method=summary.method,
            warnings=list(summary.warnings),
        )

    async def _save_decisions(self, messages: list[MemoryItem], project: str | None) -> int:
        if project is None:
            return 0
        known = {
            d.content.strip().lower() for d in await self._project.list(project, kinds=[MemoryKind.DECISION])
        }
        saved = 0
        for message in messages:
            for decision in extract_decisions(message.content):
                if decision.lower() in known:
                    continue
                known.add(decision.lower())
                await self._project.store(
                    NewMemory(
                        content=decision,
                        type=self._project.type,
                        kind=MemoryKind.DECISION,
                        metadata={"source": "conversation", "message": message.id},
                    ),
                    project,
                )
                saved += 1
        return saved
