"""The Planner: from a request to a validated execution plan. It plans; it never executes.

    request ─► guard ─► context (read-only) ─► understand (LLM, rules as fallback)
            ─► questions? ─► strategy drafts ─► dependencies ─► schedule ─► estimate
            ─► risks, approvals, validation steps ─► validate ─► ExecutionPlan

Everything after the interpretation is deterministic: the same analysis and the same project state
give the same plan, with the same ``plan_id``. No tool is called, no command run, no file changed:
the only outside input is the project context, read through a port.
"""

import hashlib
import json
from collections.abc import Mapping

from app.planning.context import ContextProvider
from app.planning.dependency_resolver import DependencyResolver
from app.planning.estimator import Estimator
from app.planning.exceptions import DependencyError, InvalidRequest
from app.planning.interpreter import Answer, RequestInterpreter
from app.planning.scheduler import Scheduler
from app.planning.schemas import (
    NO_CONTEXT,
    SCHEMA_VERSION,
    Approval,
    EstimateReport,
    ExecutionPlan,
    PlanContext,
    PlanStatus,
    RequestAnalysis,
    Risk,
    Stage,
    TaskEstimate,
    ValidationReport,
)
from app.planning.strategy import PlanningStrategy, StrategyRegistry
from app.planning.task import Dependency, Task, TaskDraft
from app.planning.validator import PlanValidator

MAX_EXPLANATION_WORDS = 400
_MIN_LETTERS = 3


class Planner:
    def __init__(
        self,
        interpreter: RequestInterpreter,
        strategies: StrategyRegistry,
        validator: PlanValidator,
        *,
        context: ContextProvider | None = None,
        resolver: DependencyResolver | None = None,
        scheduler: Scheduler | None = None,
        estimator: Estimator | None = None,
        max_request_chars: int = 4000,
    ) -> None:
        self._interpreter = interpreter
        self._strategies = strategies
        self._validator = validator
        self._context = context
        self._resolver = resolver or DependencyResolver()
        self._scheduler = scheduler or Scheduler()
        self._estimator = estimator or Estimator()
        self._max_request_chars = max_request_chars

    # -- Public API ------------------------------------------------------------------------------

    @property
    def strategies(self) -> StrategyRegistry:
        """The strategy registry: register a strategy here to extend planning."""
        return self._strategies

    async def analyze(
        self, request: str, path: str = ".", answers: Mapping[str, str] | None = None
    ) -> RequestAnalysis:
        """Understand a request. Raises ``InvalidRequest`` when it cannot be planned."""
        text, warnings = self._guard(request)
        context = await self._read_context(path)
        resolved, unknown = await self._resolve_answers(text, answers or {}, context)
        analysis = await self._interpreter.interpret(text, resolved, context)
        if not analysis.on_topic:
            reason = analysis.rejection_reason or "it is not a software engineering request"
            raise InvalidRequest(f"The request cannot be planned: {reason}")
        warnings += [f"Answer to unknown question {q!r} was ignored" for q in unknown]
        return (
            analysis.model_copy(update={"warnings": [*analysis.warnings, *warnings]})
            if warnings
            else analysis
        )

    async def plan(
        self, request: str, path: str = ".", answers: Mapping[str, str] | None = None
    ) -> ExecutionPlan:
        analysis = await self.analyze(request, path, answers)
        return self.build(analysis, await self._read_context(path))

    async def estimate(
        self, request: str, path: str = ".", answers: Mapping[str, str] | None = None
    ) -> tuple[ExecutionPlan, EstimateReport]:
        plan = await self.plan(request, path, answers)
        report = EstimateReport(
            plan_id=plan.plan_id,
            status=plan.status,
            estimate=plan.estimate,
            tasks=[
                TaskEstimate(id=t.id, title=t.title, estimate=t.estimate) for t in plan.tasks if t.estimate
            ],
            questions=plan.questions,
        )
        return plan, report

    def validate(self, plan: ExecutionPlan) -> ValidationReport:
        return self._validator.validate(plan)

    def explain(self, plan: ExecutionPlan) -> str:
        return explain(plan)

    # -- Deterministic construction --------------------------------------------------------------

    def build(self, analysis: RequestAnalysis, context: PlanContext) -> ExecutionPlan:
        """The plan of an analysis in a context. Pure and deterministic."""
        strategy = self._strategies.select(analysis.kind)
        plan_id = _plan_id(analysis, context, strategy.name)
        base = {
            "plan_id": plan_id,
            "request": analysis.request,
            "analysis": analysis,
            "strategy": strategy.name,
            "goal": analysis.goal,
            "context": context,
            "questions": analysis.questions,
            "assumptions": analysis.assumptions,
            "warnings": analysis.warnings,
        }
        if analysis.blocking_questions:
            return ExecutionPlan(status=PlanStatus.NEEDS_CLARIFICATION, **base)

        drafts = strategy.draft(analysis, context)
        try:
            graph = self._resolver.resolve(drafts)
        except DependencyError as exc:
            return ExecutionPlan(status=PlanStatus.INVALID, errors=[str(exc)], **base)
        order = self._scheduler.order(graph)
        ids = {key: f"T{index:02d}" for index, key in enumerate(order, start=1)}
        by_key = {d.key: d for d in drafts}
        estimates = {key: self._estimator.task(by_key[key], analysis, context) for key in order}
        critical = self._scheduler.critical_path(graph, {k: e.max_minutes for k, e in estimates.items()})
        tasks = [self._task(by_key[key], ids, graph.dependencies(key), estimates[key]) for key in order]

        plan = ExecutionPlan(
            status=PlanStatus.READY,
            required_capabilities=sorted({c for t in tasks for c in t.capabilities}),
            tasks=tasks,
            dependencies=[Dependency(task=ids[n], depends_on=ids[d], reason=r) for n, d, r in graph.edges()],
            stages=[
                Stage(index=i, tasks=[ids[k] for k in stage])
                for i, stage in enumerate(self._scheduler.stages(graph))
            ],
            critical_path=[ids[k] for k in critical],
            risks=self._risks(strategy, analysis, context, ids),
            approvals=[
                Approval(task=t.id, action=f"{t.kind}: {t.title}") for t in tasks if t.requires_approval
            ],
            validation_steps=strategy.validation_steps(analysis, context),
            expected_result=strategy.expected_result(analysis, context),
            estimate=self._estimator.plan([estimates[k] for k in critical], analysis, context, len(tasks)),
            **base,
        )
        report = self._validator.validate(plan)
        update: dict[str, object] = {"warnings": [*plan.warnings, *(w.message for w in report.warnings)]}
        if not report.valid:
            update |= {"status": PlanStatus.INVALID, "errors": [e.message for e in report.errors]}
        return plan.model_copy(update=update)

    # -- Internals -------------------------------------------------------------------------------

    def _guard(self, request: str) -> tuple[str, list[str]]:
        text = request.strip()
        if not text:
            raise InvalidRequest("The request is empty: describe the change you want")
        if sum(c.isalpha() for c in text) < _MIN_LETTERS:
            raise InvalidRequest(f"The request {text!r} has no meaning to plan: describe the change you want")
        if len(text) > self._max_request_chars:
            return text[: self._max_request_chars], [
                f"The request was truncated to {self._max_request_chars} characters "
                "(PLANNING_MAX_REQUEST_CHARS)"
            ]
        return text, []

    async def _read_context(self, path: str) -> PlanContext:
        if self._context is None:
            return NO_CONTEXT
        return await self._context.context(path) or NO_CONTEXT

    async def _resolve_answers(
        self, request: str, answers: Mapping[str, str], context: PlanContext
    ) -> tuple[list[Answer], list[str]]:
        """Pair each answer with the question it answers (asked when the request had no answers)."""
        if not answers:
            return [], []
        asked = {q.id: q.text for q in (await self._interpreter.interpret(request, [], context)).questions}
        resolved = [Answer(q, asked[q], a) for q, a in sorted(answers.items()) if q in asked and a.strip()]
        return resolved, sorted(q for q in answers if q not in asked)

    @staticmethod
    def _task(draft: TaskDraft, ids: Mapping[str, str], dependencies: list[str], estimate: object) -> Task:
        modifies = draft.changes_project
        return Task.model_validate(
            {
                "id": ids[draft.key],
                "key": draft.key,
                "title": draft.title,
                "kind": draft.kind,
                "description": draft.description,
                "targets": draft.targets,
                "capabilities": draft.needed_capabilities,
                "depends_on": sorted(ids[d] for d in dependencies),
                "modifies": modifies,
                "requires_approval": modifies,
                "estimate": estimate,
                "validation": draft.validation,
                "reason": draft.reason,
            }
        )

    @staticmethod
    def _risks(
        strategy: PlanningStrategy, analysis: RequestAnalysis, context: PlanContext, ids: Mapping[str, str]
    ) -> list[Risk]:
        return [
            Risk(
                id=f"R{index}",
                description=risk.description,
                likelihood=risk.likelihood,
                impact=risk.impact,
                mitigation=risk.mitigation,
                tasks=[ids[key] for key in risk.tasks if key in ids],
            )
            for index, risk in enumerate(strategy.risks(analysis, context), start=1)
        ]


def _plan_id(analysis: RequestAnalysis, context: PlanContext, strategy: str) -> str:
    canonical = json.dumps(
        {
            "schema": SCHEMA_VERSION,
            "analysis": analysis.model_dump(mode="json"),
            "context": context.fingerprint or context.model_dump(mode="json"),
            "strategy": strategy,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()[:12]


def explain(plan: ExecutionPlan) -> str:
    """Plain-language explanation of a plan (at most 400 words)."""
    lines = [f"Goal: {plan.goal.rstrip('.')}."]
    if plan.status is PlanStatus.NEEDS_CLARIFICATION:
        lines.append("The plan cannot be built yet. Please answer:")
        lines += [
            f"- {q.id}: {q.text}" + (f" (e.g. {', '.join(q.suggestions[:3])})" if q.suggestions else "")
            for q in plan.questions
            if q.blocking
        ]
        return "\n".join(lines)
    if plan.status is PlanStatus.INVALID:
        lines.append("The plan is invalid: " + "; ".join(plan.errors))
    project = "an unknown project" if not plan.context.available else f"a {plan.context.project_type} project"
    lines.append(
        f"Strategy '{plan.strategy}' for {project}: {len(plan.tasks)} tasks in {len(plan.stages)} stages"
        + (
            f", about {plan.estimate.min_minutes}-{plan.estimate.max_minutes} minutes "
            f"({plan.estimate.complexity} complexity, confidence {plan.estimate.confidence:.0%})."
            if plan.estimate
            else "."
        )
    )
    lines.append("Steps:")
    for task in plan.tasks:
        after = f" after {', '.join(task.depends_on)}" if task.depends_on else ""
        approval = " [needs your approval]" if task.requires_approval else ""
        lines.append(f"{task.id}. {task.title}{after}{approval}")
    if plan.risks:
        lines.append("Risks: " + "; ".join(f"{r.description} ({r.impact} impact)" for r in plan.risks))
    if plan.approvals:
        lines.append(f"Nothing is changed without your approval: {len(plan.approvals)} steps need it.")
    if plan.assumptions:
        lines.append("Assumptions: " + "; ".join(plan.assumptions))
    lines.append(f"Expected result: {plan.expected_result}")
    words = " ".join(lines).split()
    if len(words) > MAX_EXPLANATION_WORDS:
        return " ".join(words[: MAX_EXPLANATION_WORDS - 1]) + " …"
    return "\n".join(lines)
