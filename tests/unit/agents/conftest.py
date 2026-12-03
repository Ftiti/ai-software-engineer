"""Fake specialized agents and helpers for the Supervisor's tests."""

import asyncio
from collections.abc import Callable
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage

from app.agents.base.discovery import discover_profiles
from app.agents.base.specialist import AgentProfile, AgentResult, Assignment
from app.agents.supervisor import (
    AgentRegistry,
    CompositeSelector,
    Coordinator,
    ExecutionMonitor,
    FallbackSelection,
    LLMSelector,
    RetryPolicy,
    RuleSelector,
    SupervisorAgent,
    SupervisorReporter,
)
from app.runtime import EventBus, ExecutionContext, ToolInvoker, WorkTask
from app.tools import ToolRequest, ToolResult, ToolSpec
from tests.conftest import FakeProvider
from tests.unit.runtime.conftest import ScriptedToolModel

Behaviour = Callable[[Assignment], Any]
REAL = {profile.name: profile for profile, _ in discover_profiles()}


class FakeAgent:
    """A specialized agent whose behaviour is scripted; records its assignments."""

    def __init__(self, profile: AgentProfile, behaviour: Behaviour | None = None) -> None:
        self.profile = profile
        self.behaviour = behaviour
        self.assignments: list[Assignment] = []
        self.running = 0
        self.peak = 0

    async def run(self, assignment: Assignment, context: ExecutionContext, tools: ToolInvoker) -> AgentResult:
        self.assignments.append(assignment)
        self.running += 1
        self.peak = max(self.peak, self.running)
        try:
            if self.behaviour is not None:
                result = self.behaviour(assignment)
                if asyncio.iscoroutine(result):
                    result = await result
                return result  # type: ignore[no-any-return]
            changes = ["app/login.py"] if assignment.task.modifies else []
            return AgentResult(
                ok=True, summary=f"{self.profile.name} did {assignment.task.id}", changes=changes
            )
        finally:
            self.running -= 1


def profile(
    name: str, *handles: str, may_modify: bool = False, capabilities: tuple[str, ...] = ()
) -> AgentProfile:
    return AgentProfile(
        name=name,
        role=name.title(),
        description=f"the {name}",
        handles=list(handles),
        capabilities=list(capabilities),
        may_modify=may_modify,
    )


def team(**behaviours: Behaviour) -> dict[str, FakeAgent]:
    """Fake agents with the real profiles of app/agents (architect, coder, tester, reviewer)."""
    return {name: FakeAgent(p, behaviours.get(name)) for name, p in REAL.items()}


def task(
    task_id: str, kind: str, *depends_on: str, modifies: bool = False, caps: tuple[str, ...] = ()
) -> WorkTask:
    return WorkTask(
        id=task_id,
        title=f"{kind} {task_id}",
        kind=kind,
        capabilities=list(caps),
        depends_on=list(depends_on),
        modifies=modifies,
        requires_approval=modifies,
    )


CONTEXT = ExecutionContext(execution_id="e1", request="fix the login bug", metadata={"trace_id": "t1"})


class NoTools:
    def specs(self) -> list[ToolSpec]:
        return []

    async def call(self, request: ToolRequest) -> ToolResult:
        return ToolResult.failure(request, "no tools")


def chat(*replies: str) -> FakeProvider:
    answers = list(replies)

    def script(messages: list[BaseMessage]) -> AIMessage:
        return AIMessage(content=answers.pop(0) if answers else "")

    return FakeProvider(ScriptedToolModel(script=script))


def supervisor(
    agents: dict[str, FakeAgent] | list[FakeAgent],
    *,
    llm: FakeProvider | None = None,
    bus: EventBus | None = None,
    max_attempts: int = 2,
    task_timeout: float = 30.0,
) -> SupervisorAgent:
    registry = AgentRegistry(agents.values() if isinstance(agents, dict) else agents, bus=bus)
    monitor = ExecutionMonitor(bus)
    strategies: list[Any] = [RuleSelector()]
    if llm is not None:
        strategies.append(LLMSelector(llm, timeout=1))
    strategies.append(FallbackSelection())
    coordinator = Coordinator(
        registry,
        CompositeSelector(strategies),
        monitor,
        retry=RetryPolicy(max_attempts),
        task_timeout=task_timeout,
    )
    return SupervisorAgent(registry, coordinator, monitor, SupervisorReporter(monitor, llm=llm))
