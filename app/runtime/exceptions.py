"""Errors of the agent runtime. Messages are written for the developer (and the LLM when relevant)."""


class RuntimeEngineError(Exception):
    """Base class: an expected, readable failure (not ``RuntimeError``, a Python built-in)."""


class InvalidRequest(RuntimeEngineError):
    """The request cannot be run: empty, or its project path is invalid."""


class InvalidTransition(RuntimeEngineError):
    """A state change that the state machine does not allow."""


class ExecutionNotFound(RuntimeEngineError):
    """No execution has this id."""


class NotWaiting(RuntimeEngineError):
    """The execution is not waiting for approvals or answers."""


class SessionBusy(RuntimeEngineError):
    """The session already has a running execution."""


class RateLimited(RuntimeEngineError):
    """Too many requests or tool calls; ``retry_after`` says how long to wait (seconds)."""

    def __init__(self, message: str, retry_after: float) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class Unauthorized(RuntimeEngineError):
    """An operation refused by the authorization policy."""


class Vetoed(RuntimeEngineError):
    """A hook refused a step."""


class NoHandler(RuntimeEngineError):
    """No task handler is registered under the task's handler name."""


class SourceUnavailable(RuntimeEngineError):
    """A context source (memory, knowledge) cannot answer now; the execution continues with a warning."""


class HistoryUnavailable(RuntimeEngineError):
    """The execution history cannot be read or written."""
