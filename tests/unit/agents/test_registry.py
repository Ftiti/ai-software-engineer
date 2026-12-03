"""The Agent Registry: registration, discovery by scanning, scoring, capabilities, events (FR-002)."""

import pytest

from app.agents.base.discovery import discover_profiles
from app.agents.supervisor import (
    AgentAlreadyRegistered,
    AgentNotFound,
    AgentRegistered,
    AgentRegistry,
    AgentUnregistered,
)
from app.runtime import EventBus, RuntimeEvent
from tests.unit.agents.conftest import FakeAgent, profile, team


def test_agents_are_found_by_scanning_their_packages() -> None:
    found = {p.name: p for p, prompt in discover_profiles()}
    assert set(found) == {"architect", "coder", "tester", "reviewer"}
    assert not found["architect"].may_modify and not found["reviewer"].may_modify
    assert found["coder"].may_modify and "fix" in found["coder"].handles
    assert all(prompt.strip() for _, prompt in discover_profiles())


async def test_register_unregister_and_events() -> None:
    bus, seen = EventBus(), []

    async def keep(event: RuntimeEvent) -> None:
        seen.append((event.type, getattr(event, "agent", "")))

    bus.subscribe(RuntimeEvent, keep)
    registry = AgentRegistry(bus=bus)
    agent = FakeAgent(profile("linter", "review"))
    await registry.register(agent)
    assert registry.get("linter") is agent and "linter" in registry
    with pytest.raises(AgentAlreadyRegistered):
        await registry.register(FakeAgent(profile("linter")))
    await registry.register(FakeAgent(profile("linter", "lint")), replace=True)
    await registry.unregister("linter")
    with pytest.raises(AgentNotFound, match="registered: \\[\\]"):
        registry.get("linter")
    assert seen == [(AgentRegistered.__name__, "linter")] * 2 + [(AgentUnregistered.__name__, "linter")]


def test_discovery_scores_and_permissions() -> None:
    registry = AgentRegistry(team().values())
    best = registry.discover("fix", ["filesystem", "code_intelligence"], modifies=True)
    assert [c.agent for c in best] == ["coder", "tester"]  # read-only agents never modify
    assert best[0].score == 120 and best[0].handles_kind and best[0].reasons[0] == "handles fix"
    inspect = registry.discover("inspect", [], modifies=False)
    assert inspect[0].agent == "architect" and not inspect[1].handles_kind
    assert registry.kinds()["verify"] == ["tester"]
    assert set(registry.capabilities()["filesystem"]) == {"architect", "coder", "tester", "reviewer"}
    assert [p.name for p in registry.profiles()] == ["architect", "coder", "reviewer", "tester"]
