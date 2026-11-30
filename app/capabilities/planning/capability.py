"""Assembles the planning capability:

LLM provider ─► interpreter (LLM, rules fallback, cache) ─┐
strategies, resolver, scheduler, estimator, validator ─────┼─► Planner ─► tools
project service ─► ProjectContextProvider (read-only) ─────┘
"""

from collections.abc import Iterable

from app.capabilities.base import Capability
from app.capabilities.planning.context import PlanStore, ProjectContextProvider
from app.capabilities.planning.prompts import PLANNING_PROMPT
from app.capabilities.planning.tool import planning_tools
from app.capabilities.project import ProjectService
from app.config import Settings
from app.planning import (
    KNOWN_CAPABILITIES,
    CachedInterpreter,
    CapabilityCatalog,
    FallbackInterpreter,
    LLMRequestInterpreter,
    Planner,
    PlanValidator,
    RequestInterpreter,
    RuleBasedInterpreter,
    default_strategies,
)
from app.providers.llm import LLMProvider


def build_planner(
    settings: Settings,
    *,
    llm: LLMProvider | None = None,
    project: ProjectService | None = None,
    capabilities: Iterable[str] = KNOWN_CAPABILITIES,
) -> Planner:
    """``llm`` understands requests (rules only when None or PLANNING_USE_LLM=false); ``project``
    gives read-only project context; ``capabilities`` are the names the executing agents have."""
    interpreter: RequestInterpreter = RuleBasedInterpreter()
    if llm is not None and settings.planning_use_llm:
        interpreter = FallbackInterpreter(
            LLMRequestInterpreter(
                llm, retries=settings.planning_llm_retries, timeout=settings.planning_llm_timeout
            ),
            RuleBasedInterpreter(),
        )
    return Planner(
        CachedInterpreter(interpreter),
        default_strategies(),
        PlanValidator(CapabilityCatalog(capabilities), max_tasks=settings.planning_max_tasks),
        context=ProjectContextProvider(project) if project is not None else None,
        max_request_chars=settings.planning_max_request_chars,
    )


def build_planning_capability(planner: Planner, *, store_size: int = 32) -> Capability:
    return Capability(
        name="planning", tools=planning_tools(planner, PlanStore(store_size)), prompt=PLANNING_PROMPT
    )
