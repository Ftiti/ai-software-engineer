"""Plan validation. Works on any plan: one the planner just built or one edited by hand.

Errors make a plan invalid; warnings are reported but do not. Rules:

* structure: tasks present when the plan is ready, unique ids, at most ``max_tasks`` tasks;
* dependencies: every reference exists, no cycle, tasks listed in an executable order;
* approval: every task that modifies the project requires approval and is listed in ``approvals``;
* verification: every code change is followed by a test, a verification or a review;
* capabilities: every required capability exists (a disabled one is only a warning);
* status: a ready plan has no blocking question.
"""

from app.planning.context import CapabilityCatalog
from app.planning.schemas import ExecutionPlan, PlanStatus, ValidationIssue, ValidationReport
from app.planning.task import CODE_CHANGE_KINDS, VERIFICATION_KINDS
from app.planning.task_graph import TaskGraph


class PlanValidator:
    def __init__(self, catalog: CapabilityCatalog, *, max_tasks: int = 60) -> None:
        self._catalog = catalog
        self._max_tasks = max_tasks

    def validate(self, plan: ExecutionPlan) -> ValidationReport:
        errors: list[ValidationIssue] = []
        warnings: list[ValidationIssue] = []

        def error(code: str, message: str, task: str | None = None) -> None:
            errors.append(ValidationIssue(code=code, message=message, task=task))

        if plan.status is PlanStatus.NEEDS_CLARIFICATION:
            if not plan.questions:
                error("missing_questions", "The plan needs clarification but asks no question")
            return ValidationReport(valid=not errors, errors=errors)

        if not plan.tasks:
            error("empty", "The plan has no task")
        if len(plan.tasks) > self._max_tasks:
            error("too_many_tasks", f"{len(plan.tasks)} tasks exceed the maximum of {self._max_tasks}")
        if any(q.blocking for q in plan.questions):
            error("blocking_questions", "A plan with unanswered blocking questions cannot be ready")

        ids = [t.id for t in plan.tasks]
        for duplicate in sorted({i for i in ids if ids.count(i) > 1}):
            error("duplicate_id", f"Task id {duplicate!r} is used more than once", duplicate)
        known = set(ids)
        graph = TaskGraph(dict.fromkeys(ids))
        for task in plan.tasks:
            for dependency in task.depends_on:
                if dependency not in known:
                    error("unknown_dependency", f"{task.id} depends on unknown task {dependency!r}", task.id)
                elif dependency != task.id:
                    graph.link(task.id, dependency, "plan")
                else:
                    error("self_dependency", f"{task.id} depends on itself", task.id)
        cycle = graph.cycle()
        if cycle:
            error("cycle", f"Dependency cycle: {' -> '.join(cycle)}")
        else:
            position = {task_id: index for index, task_id in enumerate(ids)}
            for task in plan.tasks:
                late = [d for d in task.depends_on if d in position and position[d] > position[task.id]]
                if late:
                    error("order", f"{task.id} is listed before its dependencies {', '.join(late)}", task.id)

        approved = {a.task for a in plan.approvals}
        for task in plan.tasks:
            if task.modifies and not task.requires_approval:
                error(
                    "missing_approval",
                    f"{task.id} modifies the project but does not require approval",
                    task.id,
                )
            if task.modifies and task.id not in approved:
                error("unlisted_approval", f"{task.id} modifies the project but is not in approvals", task.id)
            for capability in task.capabilities:
                if not self._catalog.knows(capability):
                    error("unknown_capability", f"{task.id} needs unknown capability {capability!r}", task.id)
                elif not self._catalog.has(capability):
                    warnings.append(
                        ValidationIssue(
                            code="unavailable_capability",
                            message=f"{task.id} needs {capability!r}, which is disabled",
                            task=task.id,
                        )
                    )

        if not cycle:
            for task in plan.tasks:
                if task.kind in CODE_CHANGE_KINDS and not any(
                    other.kind in VERIFICATION_KINDS and task.id in graph.ancestors(other.id)
                    for other in plan.tasks
                ):
                    error("unverified_change", f"Nothing verifies the change made by {task.id}", task.id)

        if not plan.validation_steps:
            warnings.append(
                ValidationIssue(code="no_validation_steps", message="The plan has no validation step")
            )
        if not plan.expected_result:
            warnings.append(
                ValidationIssue(code="no_expected_result", message="The plan states no expected result")
            )
        return ValidationReport(valid=not errors, errors=errors, warnings=warnings)
