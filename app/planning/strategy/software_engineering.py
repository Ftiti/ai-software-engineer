"""Default strategy: general software engineering work (testing, analysis and anything else)."""

from app.planning.schemas import PlanContext, RequestAnalysis, WorkKind
from app.planning.strategy.base import (
    PlanningStrategy,
    analyze_task,
    inspection_targets,
    report_task,
    review_task,
    test_command,
    verify_task,
)
from app.planning.task import TaskDraft, TaskKind


class SoftwareEngineeringStrategy(PlanningStrategy):
    name = "software_engineering"
    kinds = frozenset({WorkKind.TESTING, WorkKind.ANALYSIS, WorkKind.OTHER})

    def draft(self, analysis: RequestAnalysis, context: PlanContext) -> list[TaskDraft]:
        inspect = TaskDraft(
            key="inspect",
            title="Inspect the areas concerned",
            kind=TaskKind.INSPECT,
            targets=inspection_targets(analysis, context),
            validation=["The code involved and its dependencies are known"],
            reason="Understand before acting",
        )
        if analysis.kind is WorkKind.ANALYSIS:
            return [analyze_task(context), inspect, report_task("Report the findings")]
        if analysis.kind is WorkKind.TESTING:
            return [
                analyze_task(context),
                inspect,
                TaskDraft(
                    key="design",
                    title="Choose the cases to test",
                    kind=TaskKind.DESIGN,
                    validation=["Each behaviour to cover has a test case"],
                    reason="Tests must cover the behaviour that matters",
                ),
                TaskDraft(
                    key="write-tests",
                    title="Write the tests",
                    kind=TaskKind.TEST,
                    targets=inspection_targets(analysis, context),
                    validation=["The new tests follow the project's test conventions"],
                    reason="The requested work",
                ),
                verify_task("run-tests", "Run the test suite", context),
                report_task(),
            ]
        return [
            analyze_task(context),
            inspect,
            TaskDraft(
                key="design", title="Design the change", kind=TaskKind.DESIGN, reason="Decide before changing"
            ),
            TaskDraft(
                key="implement",
                title=f"Carry out: {analysis.goal.rstrip('.')}",
                kind=TaskKind.IMPLEMENT,
                targets=analysis.targets,
                validation=["The change matches the design"],
                reason="The requested work",
            ),
            TaskDraft(
                key="tests",
                title="Add or update tests",
                kind=TaskKind.TEST,
                validation=[f"New behaviour is covered and runs with {test_command(context)}"],
                reason="Changes must be verifiable",
            ),
            verify_task("run-tests", "Run the test suite", context),
            review_task(),
            report_task(),
        ]
