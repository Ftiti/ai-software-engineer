"""Summaries of memories (long conversations, a scope on request).

* :class:`LLMSummarizer`: the configured LLM (temperature 0), bounded by a timeout.
* :class:`ExtractiveSummarizer`: deterministic. It keeps the earlier summary, the first request, every
  sentence stating a decision, and the last messages.
* :class:`FallbackSummarizer`: LLM first, extractive when the LLM fails or is too slow (with a warning).

:func:`extract_decisions` finds decision sentences; compression stores them in project memory.
"""

import asyncio
import re
from collections.abc import Sequence

from langchain_core.messages import HumanMessage

from app.memory.exceptions import SummarizationError
from app.memory.prompts import PREVIOUS_SUMMARY, SUMMARY_PROMPT
from app.memory.schemas import MemoryItem, SummaryMethod
from app.memory.store import Summarizer, SummaryText
from app.providers.llm import LLMProvider

DECISION_MARKERS = re.compile(
    r"(?i)\bdecision\s*:|\b(?:we decided|decided to|we will use|we'll use|let's use|let's go with|"
    r"we'll go with|we are going with|we use|we chose|we picked|"
    r"agreed to|on a décidé|décidé de|on utilise|on va utiliser|nous utiliserons|on a choisi)\b"
)
_SENTENCE = re.compile(r"[^.!?\n]+[.!?]?")
_LABEL = re.compile(r"^(?:decisions|décisions)\s*:\s*", re.IGNORECASE)  # a summary's own label
MAX_INPUT_CHARS = 12_000


def extract_decisions(text: str) -> list[str]:
    """Sentences of ``text`` that state a decision."""
    sentences = (_LABEL.sub("", s.strip()) for s in _SENTENCE.findall(text))
    return list(dict.fromkeys(s for s in sentences if len(s) > 8 and DECISION_MARKERS.search(s)))


def _line(item: MemoryItem) -> str:
    return f"{item.role or item.kind}: {item.content}"


class ExtractiveSummarizer:
    def __init__(self, max_chars: int = 1500, recent: int = 3) -> None:
        self._max_chars = max_chars
        self._recent = recent

    async def summarize(self, items: Sequence[MemoryItem], previous: str | None = None) -> SummaryText:
        parts: list[str] = []
        if previous:
            parts.append(previous.strip())
        requests = [i for i in items if i.role == "user"]
        if requests:
            parts.append(f"First request: {requests[0].content.strip()[:300]}")
        decisions = [d for item in items for d in extract_decisions(item.content)]
        if decisions:
            parts.append("Decisions: " + " ".join(dict.fromkeys(decisions)))
        if items:
            parts.append("Last messages: " + " | ".join(_line(i)[:200] for i in items[-self._recent :]))
        text = "\n".join(parts)
        if len(text) > self._max_chars:
            text = text[: self._max_chars - 1] + "…"
        return SummaryText(text or "(nothing to summarize)", SummaryMethod.EXTRACTIVE)


class LLMSummarizer:
    def __init__(self, provider: LLMProvider, *, timeout: float | None = None, max_words: int = 200) -> None:
        self._provider = provider
        self._timeout = timeout
        self._max_words = max_words

    async def summarize(self, items: Sequence[MemoryItem], previous: str | None = None) -> SummaryText:
        conversation = "\n".join(_line(i) for i in items)[-MAX_INPUT_CHARS:]
        prompt = SUMMARY_PROMPT.format(
            max_words=self._max_words,
            previous=PREVIOUS_SUMMARY.format(summary=previous) if previous else "",
            conversation=conversation,
        )
        try:
            model = self._provider.chat_model(temperature=0.0)
            reply = await asyncio.wait_for(model.ainvoke([HumanMessage(content=prompt)]), self._timeout)
        except TimeoutError as exc:
            raise SummarizationError(f"The LLM did not summarize within {self._timeout:g}s") from exc
        except Exception as exc:  # any provider failure (network, model missing)
            raise SummarizationError(f"The LLM is unavailable for summaries: {exc}") from exc
        text = reply.content if isinstance(reply.content, str) else str(reply.content)
        if not text.strip():
            raise SummarizationError("The LLM returned an empty summary")
        return SummaryText(text.strip(), SummaryMethod.LLM)


class FallbackSummarizer:
    def __init__(self, primary: Summarizer, fallback: Summarizer) -> None:
        self._primary = primary
        self._fallback = fallback

    async def summarize(self, items: Sequence[MemoryItem], previous: str | None = None) -> SummaryText:
        try:
            return await self._primary.summarize(items, previous)
        except SummarizationError as exc:
            summary = await self._fallback.summarize(items, previous)
            return SummaryText(
                summary.text, summary.method, (f"{exc}; extractive summary used", *summary.warnings)
            )
