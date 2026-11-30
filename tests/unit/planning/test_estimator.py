"""Estimation: complexity, duration, confidence, reasons (FR-013)."""

from app.planning import Estimator, RuleBasedInterpreter, TaskDraft, TaskKind
from app.planning.schemas import NO_CONTEXT, WorkKind
from app.planning.task import Complexity
from tests.unit.planning.samples import DJANGO, MIXED


def analysis(kind: WorkKind = WorkKind.FEATURE, confidence: float = 0.9):  # type: ignore[no-untyped-def]
    base = RuleBasedInterpreter().analyze("add a page", [], NO_CONTEXT)
    return base.model_copy(update={"kind": kind, "confidence": confidence})


def test_task_estimate_scales_with_scope() -> None:
    small = Estimator().task(TaskDraft(key="i", title="i", kind=TaskKind.IMPLEMENT), analysis(), DJANGO)
    big = Estimator().task(
        TaskDraft(key="i", title="i", kind=TaskKind.IMPLEMENT, targets=["a", "b", "c"]), analysis(), MIXED
    )
    assert (small.min_minutes, small.max_minutes, small.complexity) == (30, 120, Complexity.HIGH)
    assert big.max_minutes > small.max_minutes
    assert any("3 targets" in r for r in big.reasons) and any("3 project units" in r for r in big.reasons)
    assert any("3000 files" in r for r in big.reasons)


def test_confidence_drops_without_context_and_for_migrations() -> None:
    draft = TaskDraft(key="m", title="m", kind=TaskKind.MIGRATE)
    assert Estimator().task(draft, analysis(), DJANGO).confidence == 0.65
    assert Estimator().task(draft, analysis(), NO_CONTEXT).confidence == 0.45


def test_plan_estimate_follows_the_critical_path() -> None:
    estimator = Estimator()
    critical = [
        estimator.task(TaskDraft(key=k, title=k, kind=k), analysis(), DJANGO) for k in ("analyze", "report")
    ]
    plan = estimator.plan(critical, analysis(), DJANGO, tasks=5)
    assert (plan.min_minutes, plan.max_minutes, plan.complexity, plan.confidence) == (
        10,
        25,
        Complexity.LOW,
        0.9,
    )
    generic = estimator.plan(critical, analysis(), NO_CONTEXT, tasks=5)
    assert generic.confidence == 0.63 and "project unknown: generic plan" in generic.reasons


def test_a_migration_is_never_low_complexity() -> None:
    estimator = Estimator()
    critical = [estimator.task(TaskDraft(key="a", title="a", kind=TaskKind.ANALYZE), analysis(), DJANGO)]
    assert estimator.plan(critical, analysis(WorkKind.MIGRATION), DJANGO, 1).complexity is Complexity.MEDIUM
