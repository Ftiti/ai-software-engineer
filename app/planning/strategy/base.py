"""Planning strategies: how a kind of work is broken into tasks.

A :class:`PlanningStrategy` turns an analysis and a project context into task drafts, risks,
validation steps and an expected result. It knows kinds of *work* (feature, bug fix...), never
languages or frameworks: project specifics come from the :class:`PlanContext` (real test command,
units, entry points), so one strategy serves every kind of project.

To add a strategy, subclass :class:`PlanningStrategy` and register it in
:func:`app.planning.strategy.default_strategies` (or on a :class:`StrategyRegistry`).
"""

from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import ClassVar

from app.planning.schemas import Level, PlanContext, RequestAnalysis, WorkKind
from app.planning.task import TaskDraft, TaskKind

MAX_INSPECTED_TARGETS = 4


@dataclass(frozen=True)
class RiskDraft:
    description: str
    likelihood: Level
    impact: Level
    mitigation: str
    tasks: tuple[str, ...] = field(default_factory=tuple)  # task keys


class PlanningStrategy(ABC):
    name: ClassVar[str]
    kinds: ClassVar[frozenset[WorkKind]]

    @abstractmethod
    def draft(self, analysis: RequestAnalysis, context: PlanContext) -> list[TaskDraft]:
        """The tasks, in the order a developer would do them."""

    def risks(self, analysis: RequestAnalysis, context: PlanContext) -> list[RiskDraft]:
        return common_risks(analysis, context)

    def validation_steps(self, analysis: RequestAnalysis, context: PlanContext) -> list[str]:
        return [f"Run {test_command(context)} and check every test passes", "Review the final diff"]

    def expected_result(self, analysis: RequestAnalysis, context: PlanContext) -> str:
        return f"{analysis.goal.rstrip('.')}, with every check passing."


class StrategyRegistry:
    """Chooses the strategy of a kind of work; the default strategy handles the rest."""

    def __init__(self, default: PlanningStrategy, strategies: Iterable[PlanningStrategy] = ()) -> None:
        self._default = default
        self._by_kind: dict[WorkKind, PlanningStrategy] = {}
        for strategy in strategies:
            self.register(strategy)

    def register(self, strategy: PlanningStrategy) -> None:
        for kind in strategy.kinds:
            current = self._by_kind.get(kind)
            if current is not None and current is not strategy:
                raise ValueError(f"{kind} work is already planned by the {current.name!r} strategy")
            self._by_kind[kind] = strategy

    def select(self, kind: WorkKind) -> PlanningStrategy:
        return self._by_kind.get(kind, self._default)

    @property
    def strategies(self) -> list[PlanningStrategy]:
        return [self._default, *dict.fromkeys(self._by_kind.values())]


# -- Helpers shared by strategies ------------------------------------------------------------------


def test_command(context: PlanContext) -> str:
    command = context.command("test")
    return f"`{command}`" if command else "the project's test suite"


def subject(analysis: RequestAnalysis) -> str:
    """What the work is about, for titles: the technologies or targets named, else the goal."""
    named = analysis.technologies or analysis.targets
    if named:
        return ", ".join(named[:3])
    goal = analysis.goal.rstrip(".")
    return goal[:1].lower() + goal[1:]


def inspection_targets(analysis: RequestAnalysis, context: PlanContext) -> list[str]:
    """Areas to inspect: what the request names, else the project's entry points."""
    if analysis.targets:
        return analysis.targets[:MAX_INSPECTED_TARGETS]
    if context.entry_points:
        return ["entry points: " + ", ".join(context.entry_points[:5])]
    return ["the code affected by the request"]


def project_summary(context: PlanContext) -> str:
    if not context.available:
        return "the project (unknown until analyzed)"
    frameworks = ", ".join(f.name for f in context.frameworks) or context.primary_language or "no framework"
    return f"the {context.project_type} project ({frameworks})"


def common_risks(analysis: RequestAnalysis, context: PlanContext) -> list[RiskDraft]:
    risks = []
    if context.available and not context.test_frameworks:
        risks.append(
            RiskDraft(
                "The project has no automated tests: changes cannot be verified automatically",
                Level.HIGH,
                Level.HIGH,
                "Write tests for the affected behaviour before changing it",
            )
        )
    if not context.available:
        risks.append(
            RiskDraft(
                "The project was not analyzed: the plan is generic",
                Level.MEDIUM,
                Level.MEDIUM,
                "Run the analysis step first and adjust the plan to what it finds",
                ("analyze",),
            )
        )
    if len(context.units) > 1:
        risks.append(
            RiskDraft(
                f"The repository has {len(context.units)} units: a change may affect other units",
                Level.MEDIUM,
                Level.MEDIUM,
                "Check the dependencies between units and run the tests of every affected unit",
            )
        )
    if analysis.confidence < 0.6:
        risks.append(
            RiskDraft(
                "The request may have been misunderstood (low confidence)",
                Level.MEDIUM,
                Level.HIGH,
                "Confirm the goal with the developer before implementing",
            )
        )
    return risks


def analyze_task(context: PlanContext) -> TaskDraft:
    return TaskDraft(
        key="analyze",
        title="Analyze the project",
        kind=TaskKind.ANALYZE,
        description=f"Read the project model of {project_summary(context)}: structure, conventions.",
        validation=["The affected units and conventions are known"],
        reason="Every change starts from an up-to-date view of the project",
    )


def verify_task(key: str, title: str, context: PlanContext, *, depends_on: Iterable[str] = ()) -> TaskDraft:
    command = test_command(context)
    return TaskDraft(
        key=key,
        title=title,
        kind=TaskKind.VERIFY,
        description=f"Run {command}.",
        depends_on=list(depends_on),
        targets=[context.command("test")] if context.command("test") else [],
        validation=["Every test passes"],
        reason="Prove the project still works",
    )


def review_task() -> TaskDraft:
    return TaskDraft(
        key="review",
        title="Review the changes",
        kind=TaskKind.REVIEW,
        description="Review the diff: correctness, conventions, no unrelated change, no secret.",
        validation=["The diff only contains intended changes"],
        reason="A second look catches what tests miss",
    )


def report_task(title: str = "Report the result") -> TaskDraft:
    return TaskDraft(
        key="report",
        title=title,
        kind=TaskKind.REPORT,
        description="Summarize what was done, what was verified and what remains.",
        validation=["The developer knows what changed and how it was checked"],
        reason="The developer approves the result knowingly",
    )
