"""Bug fix strategy: reproduce, find the root cause, prove it with a test, fix, verify."""

from app.planning.schemas import Level, PlanContext, RequestAnalysis, WorkKind
from app.planning.strategy.base import (
    PlanningStrategy,
    RiskDraft,
    analyze_task,
    common_risks,
    inspection_targets,
    report_task,
    review_task,
    test_command,
    verify_task,
)
from app.planning.task import TaskDraft, TaskKind


class BugFixStrategy(PlanningStrategy):
    name = "bug_fix"
    kinds = frozenset({WorkKind.BUG_FIX})

    def draft(self, analysis: RequestAnalysis, context: PlanContext) -> list[TaskDraft]:
        return [
            analyze_task(context),
            TaskDraft(
                key="reproduce",
                title="Reproduce the bug",
                kind=TaskKind.VERIFY,
                depends_on=["analyze"],
                description=f"Reproduce: {analysis.goal.rstrip('.')}.",
                validation=["The bug is observed with known steps"],
                reason="A bug that cannot be reproduced cannot be proven fixed",
            ),
            TaskDraft(
                key="locate",
                title="Locate the faulty code",
                kind=TaskKind.INSPECT,
                depends_on=["reproduce"],
                targets=inspection_targets(analysis, context),
                validation=["The code path producing the bug is identified"],
                reason="Fix the cause, not the symptom",
            ),
            TaskDraft(
                key="root-cause",
                title="Identify the root cause",
                kind=TaskKind.DESIGN,
                validation=["The cause explains every observed symptom"],
                reason="A wrong diagnosis leads to a wrong fix",
            ),
            TaskDraft(
                key="failing-test",
                title="Write a test that fails because of the bug",
                kind=TaskKind.TEST,
                validation=["The new test fails before the fix"],
                reason="Proves the bug and guards against its return",
            ),
            TaskDraft(
                key="fix",
                title="Fix the bug",
                kind=TaskKind.FIX,
                depends_on=["failing-test"],
                targets=analysis.targets,
                validation=["The failing test now passes"],
                reason="The requested fix",
            ),
            verify_task("regression", "Run the regression tests", context),
            review_task(),
            report_task(),
        ]

    def risks(self, analysis: RequestAnalysis, context: PlanContext) -> list[RiskDraft]:
        return [
            RiskDraft(
                "The bug may not be reproducible in the agent's environment",
                Level.MEDIUM,
                Level.MEDIUM,
                "Ask the developer for the exact steps, inputs and environment",
                ("reproduce",),
            ),
            RiskDraft(
                "The fix may hide the symptom without removing the cause",
                Level.MEDIUM,
                Level.HIGH,
                "Check the root cause explains every symptom; keep the failing test",
                ("root-cause", "fix"),
            ),
            *common_risks(analysis, context),
        ]

    def validation_steps(self, analysis: RequestAnalysis, context: PlanContext) -> list[str]:
        return [
            "The test written for the bug fails before the fix and passes after it",
            f"Run {test_command(context)}: no regression",
            "Review the final diff",
        ]

    def expected_result(self, analysis: RequestAnalysis, context: PlanContext) -> str:
        return f"The bug is fixed ({analysis.goal.rstrip('.')}), proven by a new test, with no regression."
