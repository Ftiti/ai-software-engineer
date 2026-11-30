"""Documentation strategy: document what exists, accurately."""

from app.planning.schemas import Level, PlanContext, RequestAnalysis, WorkKind
from app.planning.strategy.base import (
    PlanningStrategy,
    RiskDraft,
    analyze_task,
    common_risks,
    inspection_targets,
    review_task,
    subject,
)
from app.planning.task import TaskDraft, TaskKind


class DocumentationStrategy(PlanningStrategy):
    name = "documentation"
    kinds = frozenset({WorkKind.DOCUMENTATION})

    def draft(self, analysis: RequestAnalysis, context: PlanContext) -> list[TaskDraft]:
        return [
            analyze_task(context),
            TaskDraft(
                key="existing-docs",
                title="Inventory the existing documentation",
                kind=TaskKind.INSPECT,
                targets=["README and docs"],
                validation=["What is documented and what is missing are known"],
                reason="Extend the documentation instead of duplicating it",
            ),
            TaskDraft(
                key="inspect",
                title="Read the code to document",
                kind=TaskKind.INSPECT,
                targets=inspection_targets(analysis, context),
                validation=["The documented behaviour matches the code"],
                reason="Documentation must describe what the code really does",
            ),
            TaskDraft(
                key="outline",
                title="Outline the documentation",
                kind=TaskKind.DESIGN,
                validation=["The outline answers the readers' questions"],
                reason="Structure before writing",
            ),
            TaskDraft(
                key="write",
                title=f"Write the documentation: {subject(analysis)}",
                kind=TaskKind.DOCUMENT,
                validation=["Every outline section is written; examples are correct"],
                reason="The requested documentation",
            ),
            review_task(),
        ]

    def risks(self, analysis: RequestAnalysis, context: PlanContext) -> list[RiskDraft]:
        return [
            RiskDraft(
                "The documentation may describe the code inaccurately or drift from it",
                Level.MEDIUM,
                Level.MEDIUM,
                "Check every statement and example against the code during the review",
                ("inspect", "review"),
            ),
            *common_risks(analysis, context),
        ]

    def validation_steps(self, analysis: RequestAnalysis, context: PlanContext) -> list[str]:
        return ["Every example in the documentation matches the code", "Links and paths exist"]

    def expected_result(self, analysis: RequestAnalysis, context: PlanContext) -> str:
        return f"Accurate documentation of {subject(analysis)}, consistent with the code."
