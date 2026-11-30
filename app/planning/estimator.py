"""Estimation: complexity, duration range and confidence, each with its reasons.

Durations are rough ranges for an AI agent working with a developer. They come from a base effort per
kind of task, scaled by the scope (number of targets, size of the project, number of units). The
plan's duration follows its critical path; its confidence follows how well the request was
understood and whether the real project was known.
"""

from collections.abc import Sequence

from app.planning.schemas import PlanContext, RequestAnalysis, WorkKind
from app.planning.task import Complexity, Estimate, TaskDraft, TaskKind

# Base effort per kind of task, in minutes (min, max).
BASE_MINUTES: dict[TaskKind, tuple[int, int]] = {
    TaskKind.ANALYZE: (5, 15),
    TaskKind.INSPECT: (5, 20),
    TaskKind.DESIGN: (10, 30),
    TaskKind.IMPLEMENT: (30, 120),
    TaskKind.FIX: (15, 60),
    TaskKind.MIGRATE: (30, 180),
    TaskKind.CONFIGURE: (10, 40),
    TaskKind.TEST: (15, 60),
    TaskKind.VERIFY: (5, 15),
    TaskKind.REVIEW: (10, 30),
    TaskKind.DOCUMENT: (10, 45),
    TaskKind.REPORT: (5, 10),
}
_SCALED = frozenset({TaskKind.IMPLEMENT, TaskKind.FIX, TaskKind.MIGRATE, TaskKind.CONFIGURE, TaskKind.TEST})
# Upper bound (max minutes) of each complexity level, for a task and for a plan.
_TASK_LEVELS = ((30, Complexity.LOW), (90, Complexity.MEDIUM), (240, Complexity.HIGH))
_PLAN_LEVELS = ((60, Complexity.LOW), (240, Complexity.MEDIUM), (600, Complexity.HIGH))
NO_CONTEXT_FACTOR = 0.7


class Estimator:
    def task(self, draft: TaskDraft, analysis: RequestAnalysis, context: PlanContext) -> Estimate:
        low, high = BASE_MINUTES[draft.kind]
        factor, reasons = 1.0, [f"{draft.kind} task: {low}-{high} min base"]
        if draft.kind in _SCALED:
            if len(draft.targets) > 1:
                factor += 0.25 * (len(draft.targets) - 1)
                reasons.append(f"{len(draft.targets)} targets")
            size = _size_factor(context)
            if size > 1:
                factor *= size
                reasons.append(f"project of {context.files} files")
            if len(context.units) > 1:
                factor += 0.2
                reasons.append(f"{len(context.units)} project units")
        confidence = 0.8 if context.available else 0.6
        if draft.kind is TaskKind.MIGRATE:
            confidence -= 0.15
            reasons.append("migrations hide breaking changes")
        maximum = round(high * factor)
        return Estimate(
            complexity=_level(maximum, _TASK_LEVELS),
            min_minutes=round(low * factor),
            max_minutes=maximum,
            confidence=round(confidence, 2),
            reasons=reasons,
        )

    def plan(
        self, critical: Sequence[Estimate], analysis: RequestAnalysis, context: PlanContext, tasks: int
    ) -> Estimate:
        low = sum(e.min_minutes for e in critical)
        high = sum(e.max_minutes for e in critical)
        complexity = _level(high, _PLAN_LEVELS)
        reasons = [f"{tasks} tasks, critical path of {len(critical)} tasks: {low}-{high} min"]
        if analysis.kind is WorkKind.MIGRATION and complexity is Complexity.LOW:
            complexity = Complexity.MEDIUM
            reasons.append("a migration is at least of medium complexity")
        confidence = analysis.confidence * (1.0 if context.available else NO_CONTEXT_FACTOR)
        reasons.append(f"request understood with confidence {analysis.confidence:.2f}")
        if not context.available:
            reasons.append("project unknown: generic plan")
        return Estimate(
            complexity=complexity,
            min_minutes=low,
            max_minutes=high,
            confidence=round(confidence, 2),
            reasons=reasons,
        )


def _size_factor(context: PlanContext) -> float:
    if context.files > 2000:
        return 1.6
    if context.files > 200:
        return 1.3
    return 1.0


def _level(minutes: int, levels: tuple[tuple[int, Complexity], ...]) -> Complexity:
    return next((level for bound, level in levels if minutes <= bound), Complexity.VERY_HIGH)
