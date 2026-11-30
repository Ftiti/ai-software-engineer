"""Planning strategies. To add one, subclass :class:`PlanningStrategy` in a new module and register
it in :func:`default_strategies`."""

from app.planning.strategy.base import PlanningStrategy, RiskDraft, StrategyRegistry
from app.planning.strategy.bug_fix import BugFixStrategy
from app.planning.strategy.documentation import DocumentationStrategy
from app.planning.strategy.feature import FeatureStrategy
from app.planning.strategy.migration import MigrationStrategy
from app.planning.strategy.refactoring import RefactoringStrategy
from app.planning.strategy.software_engineering import SoftwareEngineeringStrategy


def default_strategies() -> StrategyRegistry:
    """Every built-in strategy; general software engineering is the default."""
    return StrategyRegistry(
        SoftwareEngineeringStrategy(),
        [
            FeatureStrategy(),
            BugFixStrategy(),
            RefactoringStrategy(),
            MigrationStrategy(),
            DocumentationStrategy(),
        ],
    )


__all__ = [
    "BugFixStrategy",
    "DocumentationStrategy",
    "FeatureStrategy",
    "MigrationStrategy",
    "PlanningStrategy",
    "RefactoringStrategy",
    "RiskDraft",
    "SoftwareEngineeringStrategy",
    "StrategyRegistry",
    "default_strategies",
]
