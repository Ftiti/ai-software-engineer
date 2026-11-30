"""Feature strategy: add a new capability to the project."""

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


class FeatureStrategy(PlanningStrategy):
    name = "feature"
    kinds = frozenset({WorkKind.FEATURE})

    def draft(self, analysis: RequestAnalysis, context: PlanContext) -> list[TaskDraft]:
        inspections = [
            TaskDraft(
                key=f"inspect-{index}",
                title=f"Inspect {target}",
                kind=TaskKind.INSPECT,
                targets=[target],
                validation=[f"How {target} works today is known"],
                reason="The feature must fit the existing code",
            )
            for index, target in enumerate(inspection_targets(analysis, context), start=1)
        ]
        return [
            analyze_task(context),
            *inspections,
            TaskDraft(
                key="design",
                title=f"Design: {subject(analysis)}",
                kind=TaskKind.DESIGN,
                description="Decide the components, data and interfaces to add, following the conventions.",
                validation=["The design names every file or component to create or change"],
                reason="Decide before changing",
            ),
            TaskDraft(
                key="implement",
                title=f"Implement: {subject(analysis)}",
                kind=TaskKind.IMPLEMENT,
                targets=analysis.targets,
                validation=["The feature works as designed"],
                reason="The requested feature",
            ),
            TaskDraft(
                key="tests",
                title="Write tests for the feature",
                kind=TaskKind.TEST,
                validation=[f"The feature's behaviour is covered and runs with {test_command(context)}"],
                reason="The feature must be verifiable",
            ),
            verify_task("run-tests", "Run the test suite", context),
            TaskDraft(
                key="document",
                title="Document the feature",
                kind=TaskKind.DOCUMENT,
                validation=["Usage and configuration of the feature are documented"],
                reason="Others must be able to use the feature",
            ),
            review_task(),
            report_task(),
        ]

    def risks(self, analysis: RequestAnalysis, context: PlanContext) -> list[RiskDraft]:
        return [
            RiskDraft(
                "The feature may break existing behaviour",
                Level.MEDIUM,
                Level.HIGH,
                "Run the whole test suite, not only the new tests",
                ("run-tests",),
            ),
            *common_risks(analysis, context),
        ]
