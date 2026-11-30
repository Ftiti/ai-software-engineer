"""Planner engine: turn a request into a validated execution plan, without executing anything.

planner.py ─► interpreter.py (LLM understands the request; rules as fallback)
           ─► context.py      (read-only project context, capability names: ports)
           ─► strategy/       (how each kind of work is broken into tasks)
           ─► dependency_resolver.py ─► task_graph.py ◄─ scheduler.py
           ─► estimator.py, validator.py

It depends on no capability, tool or OS provider: execution belongs to the future Supervisor.
"""

from app.planning.context import KNOWN_CAPABILITIES, CapabilityCatalog, ContextProvider
from app.planning.dependency_resolver import DependencyResolver
from app.planning.estimator import Estimator
from app.planning.interpreter import (
    Answer,
    CachedInterpreter,
    FallbackInterpreter,
    LLMRequestInterpreter,
    RequestInterpreter,
    RuleBasedInterpreter,
)
from app.planning.planner import Planner, explain
from app.planning.scheduler import Scheduler
from app.planning.schemas import ExecutionPlan, PlanContext, PlanStatus, RequestAnalysis, WorkKind
from app.planning.strategy import PlanningStrategy, StrategyRegistry, default_strategies
from app.planning.task import Task, TaskDraft, TaskKind
from app.planning.task_graph import TaskGraph
from app.planning.validator import PlanValidator

__all__ = [
    "KNOWN_CAPABILITIES",
    "Answer",
    "CachedInterpreter",
    "CapabilityCatalog",
    "ContextProvider",
    "DependencyResolver",
    "Estimator",
    "ExecutionPlan",
    "FallbackInterpreter",
    "LLMRequestInterpreter",
    "PlanContext",
    "PlanStatus",
    "PlanValidator",
    "Planner",
    "PlanningStrategy",
    "RequestAnalysis",
    "RequestInterpreter",
    "RuleBasedInterpreter",
    "Scheduler",
    "StrategyRegistry",
    "Task",
    "TaskDraft",
    "TaskGraph",
    "TaskKind",
    "WorkKind",
    "default_strategies",
    "explain",
]
