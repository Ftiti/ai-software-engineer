"""Agent runtime: the execution engine of the platform. It runs every request through its lifecycle
(context, memory, knowledge, plan, approvals, tasks with tools, response) and only orchestrates.

runtime.py ─► lifecycle.py (state.py) · scheduler.py · dispatcher.py (middleware.py) · hooks.py · events.py
           ─► execution.py (record, history) · session.py (one execution per session, cancellation)
ports.py: what the runtime needs (plan source, context sources, task handlers, response writer, project
identifier), implemented by adapters in the capabilities and by handlers/ (tool loop, response writers).
"""

from app.runtime.context import ContextPiece, ExecutionContext
from app.runtime.dispatcher import Dispatcher, TaskToolbox
from app.runtime.events import (
    ApprovalRequested,
    EventBus,
    ExecutionCancelled,
    ExecutionFailed,
    ExecutionFinished,
    ExecutionWaiting,
    KnowledgeRetrieved,
    MemoryLoaded,
    PlanCreated,
    RequestStarted,
    RuntimeEvent,
    StateChanged,
    TaskCompleted,
    TaskFailed,
    TaskSkipped,
    TaskStarted,
    ToolExecuted,
)
from app.runtime.exceptions import (
    ExecutionNotFound,
    HistoryUnavailable,
    InvalidRequest,
    InvalidTransition,
    NoHandler,
    NotWaiting,
    RateLimited,
    RuntimeEngineError,
    SessionBusy,
    SourceUnavailable,
    Unauthorized,
    Vetoed,
)
from app.runtime.execution import Execution, ExecutionHistory, ExecutionRecord
from app.runtime.handlers import (
    FallbackResponseWriter,
    LLMResponseWriter,
    TemplateResponseWriter,
    ToolLoopHandler,
)
from app.runtime.hooks import Hook, HookPoint, Hooks
from app.runtime.lifecycle import Lifecycle
from app.runtime.middleware import (
    AuthorizationMiddleware,
    AuthorizationPolicy,
    LoggingMiddleware,
    MetricsMiddleware,
    Middleware,
    MiddlewareChain,
    Operation,
    RateLimitMiddleware,
    TracingMiddleware,
)
from app.runtime.ports import (
    ContextSource,
    PlanSource,
    ProjectIdentifier,
    ResponseWriter,
    TaskHandler,
    ToolInvoker,
)
from app.runtime.runtime import AgentRuntime
from app.runtime.scheduler import Scheduler
from app.runtime.schemas import (
    ApprovalRequest,
    ExecutionResult,
    ExecutionSummary,
    PlanQuestion,
    PlanStatus,
    TaskOutcome,
    TaskRun,
    ToolCallRecord,
    WorkPlan,
    WorkTask,
    WrittenResponse,
)
from app.runtime.session import CancellationToken, SessionManager
from app.runtime.state import OperationKind, RuntimeState, TaskState

__all__ = [
    "AgentRuntime",
    "ApprovalRequest",
    "ApprovalRequested",
    "AuthorizationMiddleware",
    "AuthorizationPolicy",
    "CancellationToken",
    "ContextPiece",
    "ContextSource",
    "Dispatcher",
    "EventBus",
    "Execution",
    "ExecutionCancelled",
    "ExecutionContext",
    "ExecutionFailed",
    "ExecutionFinished",
    "ExecutionHistory",
    "ExecutionNotFound",
    "ExecutionRecord",
    "ExecutionResult",
    "ExecutionSummary",
    "ExecutionWaiting",
    "FallbackResponseWriter",
    "HistoryUnavailable",
    "Hook",
    "HookPoint",
    "Hooks",
    "InvalidRequest",
    "InvalidTransition",
    "KnowledgeRetrieved",
    "LLMResponseWriter",
    "Lifecycle",
    "LoggingMiddleware",
    "MemoryLoaded",
    "MetricsMiddleware",
    "Middleware",
    "MiddlewareChain",
    "NoHandler",
    "NotWaiting",
    "Operation",
    "OperationKind",
    "PlanCreated",
    "PlanQuestion",
    "PlanSource",
    "PlanStatus",
    "ProjectIdentifier",
    "RateLimitMiddleware",
    "RateLimited",
    "RequestStarted",
    "ResponseWriter",
    "RuntimeEngineError",
    "RuntimeEvent",
    "RuntimeState",
    "Scheduler",
    "SessionBusy",
    "SessionManager",
    "SourceUnavailable",
    "StateChanged",
    "TaskCompleted",
    "TaskFailed",
    "TaskHandler",
    "TaskOutcome",
    "TaskRun",
    "TaskSkipped",
    "TaskStarted",
    "TaskState",
    "TaskToolbox",
    "TemplateResponseWriter",
    "ToolCallRecord",
    "ToolExecuted",
    "ToolInvoker",
    "ToolLoopHandler",
    "TracingMiddleware",
    "Unauthorized",
    "Vetoed",
    "WorkPlan",
    "WorkTask",
    "WrittenResponse",
]
