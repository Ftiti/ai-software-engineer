"""The runtime's state machine: execution states, task states and the transitions allowed between them.

::

    CREATED ─► PLANNING ─► EXECUTING ─► COMPLETED
                  ▲  │        ▲  │
                  │  ▼        │  ▼
                  WAITING ◄───┘  (questions ⇄ planning, approvals ⇄ executing)

    any non-terminal state ─► FAILED | CANCELLED
"""

from enum import StrEnum


class RuntimeState(StrEnum):
    CREATED = "created"
    PLANNING = "planning"
    EXECUTING = "executing"
    WAITING = "waiting"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_STATES = frozenset({RuntimeState.COMPLETED, RuntimeState.FAILED, RuntimeState.CANCELLED})
_ALWAYS = frozenset({RuntimeState.FAILED, RuntimeState.CANCELLED})
TRANSITIONS: dict[RuntimeState, frozenset[RuntimeState]] = {
    RuntimeState.CREATED: frozenset({RuntimeState.PLANNING}) | _ALWAYS,
    RuntimeState.PLANNING: frozenset({RuntimeState.EXECUTING, RuntimeState.WAITING}) | _ALWAYS,
    RuntimeState.EXECUTING: frozenset({RuntimeState.WAITING, RuntimeState.COMPLETED}) | _ALWAYS,
    RuntimeState.WAITING: frozenset({RuntimeState.PLANNING, RuntimeState.EXECUTING}) | _ALWAYS,
    RuntimeState.COMPLETED: frozenset(),
    RuntimeState.FAILED: frozenset(),
    RuntimeState.CANCELLED: frozenset(),
}


def can_transition(current: RuntimeState, target: RuntimeState) -> bool:
    return target in TRANSITIONS[current]


class TaskState(StrEnum):
    PENDING = "pending"
    WAITING_APPROVAL = "waiting_approval"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"  # a dependency failed, was refused or skipped
    REJECTED = "rejected"  # the developer refused it


DONE_TASK_STATES = frozenset({TaskState.COMPLETED, TaskState.FAILED, TaskState.SKIPPED, TaskState.REJECTED})
# A task depending on a task in one of these states can never run.
BLOCKING_TASK_STATES = frozenset({TaskState.FAILED, TaskState.SKIPPED, TaskState.REJECTED})


class OperationKind(StrEnum):
    """What the dispatcher runs through the middleware chain."""

    REQUEST = "request"
    PLAN = "plan"
    TASK = "task"
    TOOL = "tool"
