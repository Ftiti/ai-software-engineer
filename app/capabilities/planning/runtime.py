"""Adapter: the Planner Engine as the agent runtime's plan source.

The planner's ``ExecutionPlan`` is mapped to the runtime's ``WorkPlan`` (what execution needs). A request
the planner refuses (off topic, empty) becomes a *rejected* plan; a planning failure an *invalid* one.
"""

from app.planning import ExecutionPlan, Planner
from app.planning.exceptions import InvalidRequest, PlanningError
from app.runtime import ExecutionContext, PlanQuestion, PlanStatus, WorkPlan, WorkTask


class PlannerPlanSource:
    """Implements :class:`app.runtime.PlanSource`."""

    name = "planner"

    def __init__(self, planner: Planner) -> None:
        self._planner = planner

    async def plan(self, context: ExecutionContext) -> WorkPlan:
        try:
            plan = await self._planner.plan(context.request, context.project_path, context.answers or None)
        except InvalidRequest as exc:
            return WorkPlan(plan_id="", status=PlanStatus.REJECTED, errors=[str(exc)], source=self.name)
        except PlanningError as exc:
            return WorkPlan(plan_id="", status=PlanStatus.INVALID, errors=[str(exc)], source=self.name)
        return to_work_plan(plan, source=self.name)


def to_work_plan(plan: ExecutionPlan, *, source: str = "planner") -> WorkPlan:
    return WorkPlan(
        plan_id=plan.plan_id,
        status=PlanStatus(str(plan.status)),
        goal=plan.goal,
        tasks=[
            WorkTask(
                id=task.id,
                title=task.title,
                description=task.description,
                kind=str(task.kind),
                capabilities=task.capabilities,
                depends_on=task.depends_on,
                modifies=task.modifies,
                requires_approval=task.requires_approval,
                targets=task.targets,
                validation=task.validation,
            )
            for task in plan.tasks
        ],
        stages=[stage.tasks for stage in plan.stages],
        questions=[
            PlanQuestion(id=q.id, text=q.text, suggestions=q.suggestions, blocking=q.blocking)
            for q in plan.questions
        ],
        approvals={a.task: a.action for a in plan.approvals},
        errors=plan.errors,
        warnings=plan.warnings,
        source=source,
    )
