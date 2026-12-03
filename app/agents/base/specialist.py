"""The contract every specialized agent implements, and its generic implementation.

The Supervisor knows agents only through this contract; agents never know the Supervisor. A specialized
agent is a :class:`AgentProfile` (what it handles, whether it may change the project, its model) and a
prompt; :class:`ToolLoopSpecialist` runs it with the Runtime's tool loop, so no agent re-implements tool
calling. :class:`AgentToolbox` gives an agent only the tools it may use and records what it did.
"""

import re
from collections.abc import Sequence
from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from app.providers.llm import LLMProvider
from app.runtime import ExecutionContext, ToolInvoker, WorkTask
from app.runtime.handlers.tool_loop import ToolLoopHandler
from app.tools import ToolRequest, ToolResult, ToolSpec

PATH_KEYS = ("path", "file", "file_path", "target")
TRANSIENT = re.compile(
    r"(?i)(timed? ?out|did not finish within|unavailable|not connected|connection|"
    r"temporar|rate limit|too many|llm failed|try again)"
)


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class AgentProfile(_Model):
    name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    role: str
    description: str
    handles: list[str] = Field(default_factory=list, description="Task kinds the agent is made for")
    capabilities: list[str] = Field(default_factory=list, description="Platform capabilities it uses")
    may_modify: bool = False
    model: str | None = None
    max_concurrency: int = Field(default=1, ge=1)
    version: str = "1.0"


class Assignment(_Model):
    task: WorkTask
    agent: str
    attempt: int = Field(default=1, ge=1)
    reason: str = ""
    selector: Literal["rules", "llm", "fallback"] = "rules"
    deadline: float = Field(gt=0, description="Seconds left for this attempt")
    previous_errors: list[str] = Field(default_factory=list)


class AgentResult(_Model):
    ok: bool
    summary: str = ""
    error: str | None = None
    transient: bool = False
    timed_out: bool = False
    tool_calls: int = 0
    changes: list[str] = Field(default_factory=list, description="Paths changed by successful writing tools")
    notes: list[str] = Field(default_factory=list)


@runtime_checkable
class SpecialistAgent(Protocol):
    profile: AgentProfile

    async def run(
        self, assignment: Assignment, context: ExecutionContext, tools: ToolInvoker
    ) -> AgentResult: ...


def is_transient(error: str | None) -> bool:
    """A failure that may pass if tried again (time, availability), as opposed to a wrong request."""
    return bool(error and TRANSIENT.search(error))


class AgentToolbox:
    """The Runtime's toolbox of a task, narrowed to what the agent may use, and recording its calls."""

    def __init__(self, tools: ToolInvoker, *, may_modify: bool) -> None:
        self._tools = tools
        self._may_modify = may_modify
        self.calls = 0
        self.changes: list[str] = []

    def specs(self) -> list[ToolSpec]:
        return [spec for spec in self._tools.specs() if self._may_modify or spec.read_only]

    async def call(self, request: ToolRequest) -> ToolResult:
        offered = {spec.name: spec for spec in self.specs()}
        self.calls += 1
        if request.tool_name not in offered:
            return ToolResult.failure(
                request,
                f"Tool {request.tool_name!r} is not available to this agent (read-only agents read only)",
            )
        result = await self._tools.call(request)
        if result.ok and not offered[request.tool_name].read_only:
            path = next((str(request.arguments[k]) for k in PATH_KEYS if request.arguments.get(k)), None)
            self.changes.append(path or request.tool_name)
        return result


class ToolLoopSpecialist:
    """A specialized agent run by the Runtime's tool loop, with its own instructions and model."""

    def __init__(
        self,
        profile: AgentProfile,
        prompt: str,
        llm: LLMProvider,
        *,
        max_tool_calls: int = 8,
        output_chars: int = 4000,
        context_chars: int = 3000,
    ) -> None:
        self.profile = profile
        self.prompt = prompt
        self._llm = llm
        self._max_tool_calls = max_tool_calls
        self._output_chars = output_chars
        self._context_chars = context_chars

    async def run(self, assignment: Assignment, context: ExecutionContext, tools: ToolInvoker) -> AgentResult:
        task = _with_history(assignment.task, assignment.previous_errors)
        toolbox = AgentToolbox(tools, may_modify=self.profile.may_modify and task.modifies)
        loop = ToolLoopHandler(
            self._llm,
            model=self.profile.model,
            max_tool_calls=self._max_tool_calls,
            timeout=assignment.deadline,
            output_chars=self._output_chars,
            context_chars=self._context_chars,
            system_prompt=self.prompt,
        )
        outcome = await loop.run(task, context, toolbox)
        return AgentResult(
            ok=outcome.ok,
            summary=outcome.output,
            error=outcome.error,
            transient=not outcome.ok and is_transient(outcome.error),
            timed_out="did not finish within" in (outcome.error or ""),
            tool_calls=toolbox.calls,
            changes=list(dict.fromkeys(toolbox.changes)),
        )


def _with_history(task: WorkTask, errors: Sequence[str]) -> WorkTask:
    if not errors:
        return task
    history = "\n".join(f"- {error}" for error in errors)
    return task.model_copy(update={"description": f"{task.description}\nEarlier attempts failed:\n{history}"})


__all__ = [
    "AgentProfile",
    "AgentResult",
    "AgentToolbox",
    "Assignment",
    "SpecialistAgent",
    "ToolLoopSpecialist",
    "is_transient",
]
