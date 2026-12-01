"""Summaries: the LLM within its time limit, the extractive fallback, decision markers."""

import asyncio
from typing import Any

import pytest
from langchain_core.language_models import BaseChatModel

from app.memory import (
    ExtractiveSummarizer,
    FallbackSummarizer,
    LLMSummarizer,
    MemoryItem,
    MemoryKind,
    MemoryType,
    SummaryMethod,
)
from app.memory.exceptions import SummarizationError
from app.memory.summarizer import extract_decisions
from tests.conftest import FakeProvider, fake_llm
from tests.unit.memory.conftest import START


def message(content: str, role: str = "user") -> MemoryItem:
    return MemoryItem(
        id=content[:8],
        type=MemoryType.CONVERSATION,
        scope="s",
        kind=MemoryKind.MESSAGE,
        content=content,
        role=role,
        importance=0.3,
        created_at=START,
        updated_at=START,
    )


CONVERSATION = [
    message("Add login to the shop"),
    message("Which auth do you want?", "assistant"),
    message("We decided to use JWT tokens. Also the weather is nice."),
    message("On a décidé de garder PostgreSQL."),
]


def test_decision_markers_in_english_and_french() -> None:
    assert extract_decisions("We decided to use JWT tokens. Also the weather is nice.") == [
        "We decided to use JWT tokens."
    ]
    assert extract_decisions("On a décidé de garder PostgreSQL.") == ["On a décidé de garder PostgreSQL."]
    assert extract_decisions("Let's go with Redis for caching! ok") == ["Let's go with Redis for caching!"]
    assert extract_decisions("Nothing decided here.") == []
    assert extract_decisions("Decision: Redis for the cache.") == ["Decision: Redis for the cache."]
    assert extract_decisions("Decisions: We decided to use uv.") == ["We decided to use uv."]  # re-summarized


async def test_extractive_summary() -> None:
    summary = await ExtractiveSummarizer().summarize(CONVERSATION, previous="Earlier: set up the repo.")
    assert summary.method is SummaryMethod.EXTRACTIVE
    for expected in ("Earlier: set up the repo.", "First request: Add login", "JWT", "PostgreSQL"):
        assert expected in summary.text


async def test_llm_summary_gets_the_conversation_and_previous_summary() -> None:
    llm = fake_llm("The user wants login with JWT on PostgreSQL.")
    summary = await LLMSummarizer(FakeProvider(llm), timeout=5).summarize(CONVERSATION, "Earlier summary")
    assert summary == summary.__class__("The user wants login with JWT on PostgreSQL.", SummaryMethod.LLM)
    prompt = str(llm.received[0][0].content)
    assert "Earlier summary" in prompt and "We decided to use JWT" in prompt


class SlowModel(BaseChatModel):
    @property
    def _llm_type(self) -> str:
        return "slow"

    def _generate(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError

    async def _agenerate(self, *args: Any, **kwargs: Any) -> Any:
        await asyncio.sleep(5)


async def test_timeout_falls_back_to_extractive() -> None:
    summarizer = FallbackSummarizer(
        LLMSummarizer(FakeProvider(SlowModel()), timeout=0.05), ExtractiveSummarizer()
    )
    summary = await summarizer.summarize(CONVERSATION)
    assert summary.method is SummaryMethod.EXTRACTIVE and "JWT" in summary.text
    assert "did not summarize within" in summary.warnings[0] and "extractive" in summary.warnings[0]


async def test_empty_or_failing_llm_raises_summarization_error() -> None:
    with pytest.raises(SummarizationError, match="empty"):
        await LLMSummarizer(FakeProvider(fake_llm("   "))).summarize(CONVERSATION)
    with pytest.raises(SummarizationError, match="unavailable"):
        await LLMSummarizer(FakeProvider(fake_llm())).summarize(CONVERSATION)  # no reply left
