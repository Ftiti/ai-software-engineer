"""Compression of long conversations (US2, SC-003)."""

from app.memory import MemoryKind, MemoryQuery, MemoryType, SummaryMethod
from tests.conftest import FakeProvider, fake_llm
from tests.unit.memory.conftest import PROJECT, SESSION, FakeClock


async def conversation(engine):  # type: ignore[no-untyped-def]
    return engine._manager.store_for(MemoryType.CONVERSATION)


async def test_rolling_summary_replaces_old_messages(engine, clock: FakeClock) -> None:  # type: ignore[no-untyped-def]
    reports = []
    for i in range(11):  # max 10 messages, keep 4
        clock.advance(seconds=1)
        content = "We decided to use JWT tokens." if i == 1 else f"message {i}"
        recorded = await engine.record_message(SESSION, "user", content, project=PROJECT)
        reports.append(recorded.compression)
    assert reports[:10] == [None] * 10
    report = reports[10]
    assert report is not None and (report.summarized, report.kept, report.decisions_saved) == (7, 4, 1)
    store = await conversation(engine)
    messages = await store.list(SESSION, kinds=[MemoryKind.MESSAGE])
    assert [m.content for m in reversed(messages)] == ["message 7", "message 8", "message 9", "message 10"]
    [summary] = await store.list(SESSION, kinds=[MemoryKind.SUMMARY])
    assert (
        summary.metadata["covered"] == 7
        and summary.metadata["method"] == "extractive"
        and "JWT" in summary.content
    )
    decisions = (await engine.recall(MemoryQuery(text="JWT", types=[MemoryType.PROJECT]))).hits
    assert (
        decisions[0].item.kind is MemoryKind.DECISION
        and decisions[0].item.metadata["source"] == "conversation"
    )


async def test_500_messages_stay_within_budget_and_keep_every_decision(engine, clock: FakeClock) -> None:  # type: ignore[no-untyped-def]
    decisions = {i: f"We decided to use tool number {i} for step {i}." for i in range(0, 500, 50)}
    for i in range(500):
        clock.advance(seconds=1)
        await engine.record_message(
            SESSION, "user" if i % 2 else "assistant", decisions.get(i, f"chat line {i}"), project=PROJECT
        )
    store = await conversation(engine)
    assert len(await store.list(SESSION, kinds=[MemoryKind.MESSAGE])) <= 10
    [summary] = await store.list(SESSION, kinds=[MemoryKind.SUMMARY])
    assert summary.metadata["covered"] >= 490
    saved = await engine._manager.store_for(MemoryType.PROJECT).list(PROJECT, kinds=[MemoryKind.DECISION])
    assert {d.content for d in saved} == set(decisions.values())  # no decision is lost (none duplicated)
    context = await engine.context("tool", session=SESSION, project=PROJECT, max_chars=2000)
    assert context.characters <= 2000


async def test_llm_summary_is_used_when_available(make_engine, clock: FakeClock) -> None:  # type: ignore[no-untyped-def]
    from app.memory import ExtractiveSummarizer, FallbackSummarizer, LLMSummarizer

    summarizer = FallbackSummarizer(
        LLMSummarizer(FakeProvider(fake_llm("LLM summary of the chat")), timeout=5), ExtractiveSummarizer()
    )
    engine = make_engine(summarizer=summarizer)
    for i in range(11):
        clock.advance(seconds=1)
        recorded = await engine.record_message(SESSION, "user", f"line {i}")
    assert recorded.compression is not None and recorded.compression.method is SummaryMethod.LLM
    assert recorded.compression.decisions_saved == 0  # no project given: nothing to save to
    summary = await engine.summarize(MemoryType.CONVERSATION, SESSION)
    assert summary.covered >= 1
