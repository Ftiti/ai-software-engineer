"""Refactoring strategy: change the structure, never the behaviour, under the protection of tests."""

from app.planning.schemas import Level, PlanContext, RequestAnalysis, WorkKind
from app.planning.strategy.base import (
    PlanningStrategy,
    RiskDraft,
    analyze_task,
    common_risks,
    inspection_targets,
    report_task,
    review_task,
    subject,
    test_command,
    verify_task,
)
from app.planning.task import TaskDraft, TaskKind


class RefactoringStrategy(PlanningStrategy):
    name = "refactoring"
    kinds = frozenset({WorkKind.REFACTORING})

    def draft(self, analysis: RequestAnalysis, context: PlanContext) -> list[TaskDraft]:
        return [
            analyze_task(context),
            TaskDraft(
                key="inspect",
                title="Map the code to refactor and its users",
                kind=TaskKind.INSPECT,
                targets=inspection_targets(analysis, context),
                validation=["Every caller of the code to change is known"],
                reason="Refactoring must not break callers",
            ),
            verify_task("baseline", "Run the tests before refactoring", context, depends_on=["inspect"]),
            TaskDraft(
                key="design",
                title=f"Plan the refactoring in small steps: {subject(analysis)}",
                kind=TaskKind.DESIGN,
                depends_on=["baseline"],
                validation=["Each step keeps the behaviour unchanged"],
                reason="Small steps keep the project working at all times",
            ),
            TaskDraft(
                key="refactor",
                title=f"Refactor: {subject(analysis)}",
                kind=TaskKind.IMPLEMENT,
                targets=analysis.targets,
                validation=["The structure matches the plan; the behaviour is unchanged"],
                reason="The requested refactoring",
            ),
            verify_task("run-tests", "Run the tests after refactoring", context),
            review_task(),
            report_task(),
        ]

    def risks(self, analysis: RequestAnalysis, context: PlanContext) -> list[RiskDraft]:
        return [
            RiskDraft(
                "The refactoring may change behaviour",
                Level.MEDIUM,
                Level.HIGH,
                f"Run {test_command(context)} before and after; compare the results",
                ("baseline", "run-tests"),
            ),
            *common_risks(analysis, context),
        ]

    def expected_result(self, analysis: RequestAnalysis, context: PlanContext) -> str:
        return (
            f"{subject(analysis)} restructured as requested, with the same behaviour and every test passing."
        )
