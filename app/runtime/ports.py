"""What the runtime needs from the rest of the platform, as contracts (ports).

The runtime core imports no capability, engine or agent: adapters implement these ports next to what they
adapt (``app/capabilities/<name>/runtime.py``) and the composition root injects them. A future source,
planner, Supervisor or specialist agent is one more implementation, registered, with no change here.
"""

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from app.runtime.context import ContextPiece, ExecutionContext
from app.runtime.schemas import TaskOutcome, TaskRun, WorkPlan, WorkTask, WrittenResponse
from app.tools import ToolRequest, ToolResult, ToolSpec


@runtime_checkable
class ContextSource(Protocol):
    """Contributes context before planning (memory, knowledge, …). Raises ``SourceUnavailable`` when it
    cannot answer now: the execution continues with a warning."""

    name: str
    kind: str

    async def load(self, context: ExecutionContext) -> ContextPiece: ...


@runtime_checkable
class PlanSource(Protocol):
    """Turns the request (and the answers to earlier questions) into a :class:`WorkPlan`."""

    name: str

    async def plan(self, context: ExecutionContext) -> WorkPlan: ...


class ToolInvoker(Protocol):
    """The tools one task may use, called through the runtime (middleware, events, records)."""

    def specs(self) -> list[ToolSpec]: ...

    async def call(self, request: ToolRequest) -> ToolResult: ...


@runtime_checkable
class TaskHandler(Protocol):
    """Runs one task: the tool loop today; the Supervisor and specialist agents later."""

    name: str

    async def run(self, task: WorkTask, context: ExecutionContext, tools: ToolInvoker) -> TaskOutcome: ...


class ResponseWriter(Protocol):
    async def write(self, context: ExecutionContext, runs: Sequence[TaskRun]) -> WrittenResponse: ...


class ProjectIdentifier(Protocol):
    """The project id of a path (shared with memory and knowledge, so they find the same project)."""

    async def identify(self, path: str) -> str: ...
