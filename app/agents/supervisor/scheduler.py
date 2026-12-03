"""Scheduling help for delegation (the Runtime schedules the tasks themselves):

* :class:`Deadline`: one time budget per task, shared by every attempt;
* :class:`AgentSlots`: at most ``max_concurrency`` tasks at once per agent, when the Runtime runs tasks in
  parallel;
* :func:`preassign`: the plan review's pass, which names an agent for every task that rules can decide.
"""

import asyncio
import contextlib
import time
from collections.abc import AsyncIterator, Callable

from app.agents.base.specialist import AgentProfile
from app.agents.supervisor.registry import AgentRegistry
from app.agents.supervisor.selector import contenders
from app.runtime import WorkPlan

MUTATING_KINDS = {"implement", "fix", "migrate", "configure"}
VERIFYING_KINDS = {"test", "verify", "review"}


class Deadline:
    def __init__(self, seconds: float, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._end = clock() + seconds

    def remaining(self) -> float:
        return max(0.0, self._end - self._clock())


class AgentSlots:
    def __init__(self) -> None:
        self._slots: dict[str, asyncio.Semaphore] = {}

    @contextlib.asynccontextmanager
    async def slot(self, profile: AgentProfile) -> AsyncIterator[None]:
        semaphore = self._slots.setdefault(profile.name, asyncio.Semaphore(profile.max_concurrency))
        async with semaphore:
            yield


def preassign(plan: WorkPlan, registry: AgentRegistry) -> tuple[dict[str, str], list[str]]:
    """Task id -> agent (or why it is decided later), and the plan review's warnings."""
    assignments: dict[str, str] = {}
    warnings: list[str] = []
    for task in plan.tasks:
        candidates = registry.discover(task.kind, task.capabilities, task.modifies)
        pool = contenders(candidates)
        if not candidates:
            assignments[task.id] = "none"
            warnings.append(f"{task.id}: no agent can do a {task.kind!r} task that changes the project")
        elif len(pool) == 1 and pool[0].handles_kind:
            assignments[task.id] = pool[0].agent
        else:
            assignments[task.id] = f"decided at run time ({', '.join(c.agent for c in pool)})"
    kinds = {t.kind for t in plan.tasks}
    if kinds & MUTATING_KINDS and not kinds & VERIFYING_KINDS:
        warnings.append("The plan changes code but has no test, verification or review task")
    return assignments, warnings
