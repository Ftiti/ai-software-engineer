"""Migration strategy: move a project to another version of a technology (framework, language,
library), from a passing baseline, through the breaking changes, to a passing project."""

from app.planning.schemas import Level, PlanContext, RequestAnalysis, WorkKind
from app.planning.strategy.base import (
    PlanningStrategy,
    RiskDraft,
    analyze_task,
    common_risks,
    report_task,
    test_command,
    verify_task,
)
from app.planning.task import TaskDraft, TaskKind


def _move(analysis: RequestAnalysis) -> str:
    technology = ", ".join(analysis.technologies[:2]) or "the project"
    versions = analysis.versions
    if versions is not None and versions.current and versions.target:
        return f"{technology} {versions.current} -> {versions.target}"
    if versions is not None and versions.target:
        return f"{technology} to {versions.target}"
    return technology


class MigrationStrategy(PlanningStrategy):
    name = "migration"
    kinds = frozenset({WorkKind.MIGRATION})

    def draft(self, analysis: RequestAnalysis, context: PlanContext) -> list[TaskDraft]:
        move = _move(analysis)
        return [
            analyze_task(context),
            TaskDraft(
                key="dependencies",
                title="Inventory the dependencies affected",
                kind=TaskKind.INSPECT,
                targets=["dependency manifests", *analysis.technologies[:2]],
                validation=[
                    "Every dependency constrained by the migration is listed with a compatible version"
                ],
                reason="Dependencies often block a migration",
            ),
            TaskDraft(
                key="breaking-changes",
                title=f"Estimate the breaking changes of {move}",
                kind=TaskKind.DESIGN,
                validation=["Every breaking change is mapped to the code it affects"],
                reason="Know the work before starting it",
            ),
            verify_task(
                "baseline", "Run the tests before migrating", context, depends_on=["breaking-changes"]
            ),
            TaskDraft(
                key="upgrade",
                title=f"Upgrade versions ({move})",
                kind=TaskKind.MIGRATE,
                depends_on=["baseline"],
                targets=["dependency manifests"],
                validation=["The new versions install without conflict"],
                reason="The requested migration",
            ),
            TaskDraft(
                key="adapt",
                title="Adapt code and configuration to the breaking changes",
                kind=TaskKind.CONFIGURE,
                depends_on=["upgrade"],
                targets=analysis.targets,
                validation=["No use of removed or changed APIs remains"],
                reason="Make the project work on the new version",
            ),
            TaskDraft(
                key="tests",
                title="Update tests affected by the migration",
                kind=TaskKind.TEST,
                validation=["Tests use the new APIs"],
                reason="Tests must run on the new version",
            ),
            verify_task("run-tests", "Run the test suite on the new version", context),
            report_task("Write the migration report"),
        ]

    def risks(self, analysis: RequestAnalysis, context: PlanContext) -> list[RiskDraft]:
        return [
            RiskDraft(
                "Breaking changes may be missed and fail at run time",
                Level.HIGH,
                Level.HIGH,
                "Follow the official upgrade guide version by version; compare test results",
                ("breaking-changes", "adapt"),
            ),
            RiskDraft(
                "Third-party dependencies may not support the target version",
                Level.MEDIUM,
                Level.HIGH,
                "Check every dependency's compatibility before upgrading",
                ("dependencies", "upgrade"),
            ),
            *common_risks(analysis, context),
        ]

    def validation_steps(self, analysis: RequestAnalysis, context: PlanContext) -> list[str]:
        return [
            "Dependencies install without conflict on the target version",
            f"Run {test_command(context)}: the same tests pass as before the migration",
            "The report lists every breaking change handled",
        ]

    def expected_result(self, analysis: RequestAnalysis, context: PlanContext) -> str:
        return f"The project runs on {_move(analysis)} with every test passing, and a migration report."
