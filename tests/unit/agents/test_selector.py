"""Selection: rules first, the LLM on ties or no specialist, a deterministic fallback (FR-003)."""

from app.agents.supervisor import (
    AgentRegistry,
    CompositeSelector,
    FallbackSelection,
    LLMSelector,
    RuleSelector,
    Selection,
    Skip,
)
from tests.unit.agents.conftest import CONTEXT, FakeAgent, chat, profile, task, team


def default(llm=None) -> CompositeSelector:  # type: ignore[no-untyped-def]
    strategies = [RuleSelector(), *([LLMSelector(llm, timeout=1)] if llm else []), FallbackSelection()]
    return CompositeSelector(strategies)


async def choose(registry: AgentRegistry, t, llm=None):  # type: ignore[no-untyped-def]
    return await default(llm).select(t, registry.discover(t.kind, t.capabilities, t.modifies), CONTEXT)


async def test_rules_decide_the_usual_case() -> None:
    registry = AgentRegistry(team().values())
    for kind, expected in [
        ("analyze", "architect"),
        ("fix", "coder"),
        ("verify", "tester"),
        ("review", "reviewer"),
    ]:
        selection = await choose(registry, task("T", kind, modifies=kind == "fix"))
        assert isinstance(selection, Selection) and (selection.agent, selection.selector) == (
            expected,
            "rules",
        )


async def test_a_tie_is_decided_by_the_llm() -> None:
    agents = [FakeAgent(profile("alpha", "review")), FakeAgent(profile("beta", "review"))]
    registry = AgentRegistry(agents)
    llm = chat('Sure: {"agent": "beta", "reason": "beta reviews security"}')
    selection = await choose(registry, task("T", "review"), llm)
    assert isinstance(selection, Selection) and (selection.agent, selection.selector) == ("beta", "llm")
    assert selection.reason == "beta reviews security" and "rules tie" in selection.notes[0]


async def test_no_specialist_asks_the_llm_among_all_allowed_agents() -> None:
    registry = AgentRegistry(team().values())
    selection = await choose(registry, task("T", "translate"), chat('{"agent": "reviewer"}'))
    assert isinstance(selection, Selection) and selection.agent == "reviewer"


async def test_invalid_or_failing_llm_falls_back_deterministically() -> None:
    agents = [FakeAgent(profile("beta", "review")), FakeAgent(profile("alpha", "review"))]
    registry = AgentRegistry(agents)
    for llm in (chat('{"agent": "zeta"}'), chat("no json at all"), chat("")):
        selection = await choose(registry, task("T", "review"), llm)
        assert isinstance(selection, Selection) and (selection.agent, selection.selector) == (
            "alpha",
            "fallback",
        )
        assert any(note.startswith("llm:") for note in selection.notes)


async def test_no_allowed_agent_is_a_skip() -> None:
    registry = AgentRegistry([FakeAgent(profile("reader", "fix"))])  # may not modify
    answer = await choose(registry, task("T", "fix", modifies=True), chat('{"agent": "reader"}'))
    assert isinstance(answer, Skip) and "no agent is allowed" in answer.reason


async def test_strategies_are_replaceable() -> None:
    class Always:
        name = "always"

        async def select(self, t, candidates, context):  # type: ignore[no-untyped-def]
            return Selection(agent="tester", reason="house rule", selector="rules")

    registry = AgentRegistry(team().values())
    t = task("T", "analyze")
    selection = await CompositeSelector([Always(), RuleSelector()]).select(
        t, registry.discover(t.kind), CONTEXT
    )
    assert isinstance(selection, Selection) and selection.agent == "tester"
