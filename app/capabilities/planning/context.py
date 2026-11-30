"""Adapters of the planning capability.

* :class:`ProjectContextProvider` implements the planner's read-only ``ContextProvider`` port with
  the Project Understanding Engine: the planner sees the real project (frameworks, units, commands)
  without depending on the project capability.
* :class:`PlanStore` keeps recent plans so ``explain_plan`` / ``validate_plan`` accept a ``plan_id``.
"""

import threading
from collections import OrderedDict

from app.capabilities.project import ProjectService
from app.capabilities.project.exceptions import InvalidProject, ProjectError
from app.capabilities.project.schemas import LanguageKind, ProjectModel
from app.planning.exceptions import InvalidRequest, PlanNotFound
from app.planning.schemas import ExecutionPlan, FrameworkInfo, PlanContext

_MAX_ENTRY_POINTS = 20


class ProjectContextProvider:
    def __init__(self, project: ProjectService) -> None:
        self._project = project

    async def context(self, path: str) -> PlanContext | None:
        try:
            model = await self._project.model(path)
        except InvalidProject as exc:
            raise InvalidRequest(str(exc)) from exc
        except ProjectError:
            return None  # analysis unavailable: the planner makes a generic plan
        return to_context(model)


def to_context(model: ProjectModel) -> PlanContext:
    """The compact view of a Project Model the planner works with."""
    commands: dict[str, list[str]] = {}
    for command in model.build.commands:
        bucket = commands.setdefault(str(command.purpose), [])
        if command.command not in bucket:
            bucket.append(command.command)
    conventions = model.conventions
    rules = [f"{kind} names: {style}" for kind, style in conventions.naming.items()]
    if conventions.line_length:
        rules.append(f"line length {conventions.line_length}")
    rules += [f"linter {name}" for name in conventions.linters + conventions.formatters]
    return PlanContext(
        root=model.project.root,
        name=model.project.name,
        project_type=str(model.project.type),
        primary_language=model.project.primary_language,
        languages=[lang.name for lang in model.languages if lang.kind is LanguageKind.PROGRAMMING],
        frameworks=[FrameworkInfo(name=f.name, version=f.version, unit=f.unit) for f in model.frameworks],
        units=[u.path for u in model.units],
        entry_points=[e.path for e in model.entry_points][:_MAX_ENTRY_POINTS],
        commands=commands,
        test_frameworks=[d.name for d in model.tests.frameworks],
        conventions=rules,
        files=model.scan.files,
        fingerprint=model.fingerprint,
    )


class PlanStore:
    """The most recent plans, by id (thread-safe LRU)."""

    def __init__(self, max_entries: int = 32) -> None:
        self._max_entries = max_entries
        self._plans: OrderedDict[str, ExecutionPlan] = OrderedDict()
        self._lock = threading.Lock()

    def put(self, plan: ExecutionPlan) -> None:
        with self._lock:
            self._plans[plan.plan_id] = plan
            self._plans.move_to_end(plan.plan_id)
            while len(self._plans) > self._max_entries:
                self._plans.popitem(last=False)

    def get(self, plan_id: str) -> ExecutionPlan:
        with self._lock:
            plan = self._plans.get(plan_id)
        if plan is None:
            raise PlanNotFound(f"No plan {plan_id!r}: create it with create_plan, or pass the plan itself")
        return plan
