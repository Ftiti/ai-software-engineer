"""Strategy selection and the plans of each kind of work (FR-008, SC-001, US5)."""

import pytest

from app.planning import PlanningStrategy, StrategyRegistry, TaskDraft, TaskKind, default_strategies
from app.planning.schemas import PlanContext, PlanStatus, RequestAnalysis, WorkKind
from app.planning.strategy import FeatureStrategy, SoftwareEngineeringStrategy
from tests.unit.planning.conftest import MakePlanner
from tests.unit.planning.samples import DJANGO, llm_answer


@pytest.mark.parametrize(
    ("kind", "strategy"),
    [
        (WorkKind.FEATURE, "feature"),
        (WorkKind.BUG_FIX, "bug_fix"),
        (WorkKind.REFACTORING, "refactoring"),
        (WorkKind.MIGRATION, "migration"),
        (WorkKind.DOCUMENTATION, "documentation"),
        (WorkKind.TESTING, "software_engineering"),
        (WorkKind.ANALYSIS, "software_engineering"),
        (WorkKind.OTHER, "software_engineering"),
    ],
)
def test_strategy_selection(kind: WorkKind, strategy: str) -> None:
    assert default_strategies().select(kind).name == strategy


# Expected task sequence (keys in execution order) per kind of work.
SEQUENCES = {
    "feature": (
        llm_answer(),
        [
            "analyze",
            "inspect-1",
            "inspect-2",
            "inspect-3",
            "design",
            "implement",
            "tests",
            "run-tests",
            "document",
            "review",
            "report",
        ],
    ),
    "bug_fix": (
        llm_answer(goal="Fix the crash when the cart is empty", kind="bug_fix", targets=["cart"]),
        [
            "analyze",
            "reproduce",
            "locate",
            "root-cause",
            "failing-test",
            "fix",
            "regression",
            "review",
            "report",
        ],
    ),
    "refactoring": (
        llm_answer(goal="Refactor the payment service", kind="refactoring", targets=["payment service"]),
        ["analyze", "inspect", "baseline", "design", "refactor", "run-tests", "review", "report"],
    ),
    "migration": (
        llm_answer(
            goal="Migrate Django to 5.1", kind="migration", technologies=["Django"], target_version="5.1"
        ),
        [
            "analyze",
            "dependencies",
            "breaking-changes",
            "baseline",
            "upgrade",
            "adapt",
            "tests",
            "run-tests",
            "report",
        ],
    ),
    "documentation": (
        llm_answer(goal="Document the REST API", kind="documentation", targets=["REST API"]),
        ["analyze", "existing-docs", "inspect", "outline", "write", "review"],
    ),
}


@pytest.mark.parametrize("name", sorted(SEQUENCES))
async def test_each_kind_of_work_gets_a_valid_plan(make_planner: MakePlanner, name: str) -> None:
    answer, keys = SEQUENCES[name]
    plan = await make_planner(answer, context=DJANGO).plan("some request")
    assert plan.status is PlanStatus.READY, plan.errors
    assert plan.strategy == name
    assert [t.key for t in plan.tasks] == keys
    assert all(t.requires_approval == t.modifies for t in plan.tasks)
    assert {a.task for a in plan.approvals} == {t.id for t in plan.tasks if t.modifies}
    assert plan.risks and plan.validation_steps and plan.expected_result


async def test_migration_plan_names_the_versions_and_its_risks(make_planner: MakePlanner) -> None:
    answer = llm_answer(
        goal="Migrate Django from 5.0 to 5.1",
        kind="migration",
        technologies=["Django"],
        current_version="5.0",
        target_version="5.1",
    )
    plan = await make_planner(answer, context=DJANGO).plan("migrate")
    titles = {t.key: t.title for t in plan.tasks}
    assert titles["upgrade"] == "Upgrade versions (Django 5.0 -> 5.1)"
    assert "Breaking changes may be missed" in plan.risks[0].description
    assert plan.estimate is not None and plan.estimate.complexity != "low"


class AuditStrategy(PlanningStrategy):
    name = "security_audit"
    kinds = frozenset({WorkKind.ANALYSIS})

    def draft(self, analysis: RequestAnalysis, context: PlanContext) -> list[TaskDraft]:
        return [
            TaskDraft(key="scan", title="Scan dependencies for vulnerabilities", kind=TaskKind.ANALYZE),
            TaskDraft(key="report", title="Write the audit report", kind=TaskKind.REPORT),
        ]


async def test_a_new_strategy_is_one_class_and_one_registration(make_planner: MakePlanner) -> None:
    planner = make_planner(llm_answer(goal="Audit security", kind="analysis"), context=DJANGO)
    planner.strategies.register(AuditStrategy())
    plan = await planner.plan("audit the security")
    assert plan.strategy == "security_audit" and [t.key for t in plan.tasks] == ["scan", "report"]


def test_a_kind_cannot_have_two_strategies() -> None:
    registry = StrategyRegistry(SoftwareEngineeringStrategy(), [FeatureStrategy()])
    with pytest.raises(ValueError, match="already planned by the 'feature' strategy"):
        registry.register(type("Other", (FeatureStrategy,), {"name": "other"})())
