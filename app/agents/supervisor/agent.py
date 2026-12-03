"""The Supervisor Agent: orchestrates the specialized agents inside the Agent Runtime. It never writes.

It plugs into three Runtime extension points (the Runtime keeps scheduling, approvals, cancellation,
history and events):

* :meth:`review_plan` (hook ``after_planning``): validates the plan, names an agent for every task the rules
  can decide, routes the tasks to itself (handler ``supervisor``), announces the assignments;
* :meth:`run` (task handler ``supervisor``): one task through the :class:`Coordinator` (select, delegate,
  validate, retry when safe);
* :attr:`reporter` (response writer): the consolidated execution report.

It knows agents only through the :class:`AgentRegistry` and the shared contract.
"""

from app.agents.supervisor.coordinator import Coordinator
from app.agents.supervisor.monitor import ExecutionMonitor
from app.agents.supervisor.registry import AgentRegistry
from app.agents.supervisor.reporter import SupervisorReporter
from app.agents.supervisor.scheduler import preassign
from app.runtime import (
    ExecutionContext,
    HookPoint,
    PlanStatus,
    TaskOutcome,
    ToolInvoker,
    WorkTask,
)
from app.runtime.schemas import DEFAULT_HANDLER


class SupervisorAgent:
    name = "supervisor"

    def __init__(
        self,
        registry: AgentRegistry,
        coordinator: Coordinator,
        monitor: ExecutionMonitor,
        reporter: SupervisorReporter,
    ) -> None:
        self.registry = registry
        self.coordinator = coordinator
        self.monitor = monitor
        self.reporter = reporter

    async def review_plan(self, point: HookPoint, context: ExecutionContext) -> ExecutionContext | None:
        plan = context.plan
        if plan is None or plan.status is not PlanStatus.READY:
            return None
        assignments, warnings = preassign(plan, self.registry)
        tasks = [self._equip(task, assignments.get(task.id)) for task in plan.tasks]
        await self.monitor.plan_reviewed(context, assignments, warnings)
        reviewed = plan.model_copy(update={"tasks": tasks, "warnings": [*plan.warnings, *warnings]})
        return context.evolve(plan=reviewed, warnings=(*context.warnings, *warnings))

    def _equip(self, task: WorkTask, agent: str | None) -> WorkTask:
        """Route the task to the Supervisor and give it the tools of its agent's capabilities (a design
        task has none in the plan). Read-only rules are unchanged: they depend on the task, not on this."""
        if task.handler != DEFAULT_HANDLER:
            return task
        capabilities = list(task.capabilities)
        if agent is not None and agent in self.registry:
            extra = self.registry.get(agent).profile.capabilities
            capabilities += [c for c in extra if c not in capabilities]
        return task.model_copy(update={"handler": self.name, "capabilities": capabilities})

    async def run(self, task: WorkTask, context: ExecutionContext, tools: ToolInvoker) -> TaskOutcome:
        return await self.coordinator.run(task, context, tools)
