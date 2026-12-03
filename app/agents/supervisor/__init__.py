"""The Supervisor Agent: orchestrates specialized agents inside the Agent Runtime; never writes.

agent.py ─► coordinator.py (select ─► dispatch ─► validate ─► retry) ─► selector.py · dispatcher.py
         ─► registry.py (agents by their contract) · scheduler.py (deadline, slots, plan pass)
         ─► monitor.py (snapshot + events on the Runtime's bus) · reporter.py (the final report)
"""

from app.agents.supervisor.agent import SupervisorAgent
from app.agents.supervisor.coordinator import Coordinator, RetryPolicy
from app.agents.supervisor.dispatcher import Dispatcher
from app.agents.supervisor.exceptions import (
    AgentAlreadyRegistered,
    AgentNotFound,
    NoAgentAvailable,
    SupervisorError,
)
from app.agents.supervisor.monitor import ExecutionMonitor
from app.agents.supervisor.registry import AgentRegistry
from app.agents.supervisor.reporter import SupervisorReporter, render_table, template
from app.agents.supervisor.scheduler import AgentSlots, Deadline, preassign
from app.agents.supervisor.schemas import (
    AgentAssigned,
    AgentCompleted,
    AgentFailed,
    AgentRegistered,
    AgentStarted,
    AgentUnregistered,
    AttemptRecord,
    AttemptState,
    Candidate,
    CompletionValidated,
    ExecutionReport,
    MonitorSnapshot,
    PlanReviewed,
    ReportProduced,
    Selection,
    Skip,
    TaskRecord,
    TaskRetried,
)
from app.agents.supervisor.selector import (
    CompositeSelector,
    FallbackSelection,
    LLMSelector,
    RuleSelector,
    SelectionStrategy,
)

__all__ = [
    "AgentAlreadyRegistered",
    "AgentAssigned",
    "AgentCompleted",
    "AgentFailed",
    "AgentNotFound",
    "AgentRegistered",
    "AgentRegistry",
    "AgentSlots",
    "AgentStarted",
    "AgentUnregistered",
    "AttemptRecord",
    "AttemptState",
    "Candidate",
    "CompletionValidated",
    "CompositeSelector",
    "Coordinator",
    "Deadline",
    "Dispatcher",
    "ExecutionMonitor",
    "ExecutionReport",
    "FallbackSelection",
    "LLMSelector",
    "MonitorSnapshot",
    "NoAgentAvailable",
    "PlanReviewed",
    "ReportProduced",
    "RetryPolicy",
    "RuleSelector",
    "Selection",
    "SelectionStrategy",
    "Skip",
    "SupervisorAgent",
    "SupervisorError",
    "SupervisorReporter",
    "TaskRecord",
    "TaskRetried",
    "preassign",
    "render_table",
    "template",
]
