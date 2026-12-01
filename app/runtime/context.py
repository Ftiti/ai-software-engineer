"""The execution context: everything a step of one request may read, as an immutable, versioned snapshot.

Steps never modify a context: :meth:`ExecutionContext.evolve` returns a new version. Hooks and handlers
therefore cannot corrupt shared state, and each step's input can be stored and replayed.
"""

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.runtime.schemas import ToolCallRecord, WorkPlan
from app.runtime.state import RuntimeState

Metadata = dict[str, str | int | float | bool]


class ContextPiece(BaseModel):
    """What a context source (memory, knowledge, …) contributes."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source: str
    kind: str = Field(description="'memory', 'knowledge' or another source kind")
    text: str
    citations: list[str] = Field(default_factory=list)

    @property
    def characters(self) -> int:
        return len(self.text)


class ExecutionContext(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    execution_id: str
    session_id: str = "default"
    project_path: str = "."
    project_id: str | None = None
    request: str = Field(min_length=1)
    state: RuntimeState = RuntimeState.CREATED
    plan: WorkPlan | None = None
    memory: tuple[ContextPiece, ...] = ()
    knowledge: tuple[ContextPiece, ...] = ()
    tool_results: tuple[ToolCallRecord, ...] = ()
    outputs: dict[str, str] = Field(default_factory=dict, description="task id -> output")
    answers: dict[str, str] = Field(default_factory=dict, description="question id -> answer")
    approvals: dict[str, bool] = Field(default_factory=dict, description="task id -> approved")
    metadata: Metadata = Field(default_factory=dict)
    warnings: tuple[str, ...] = ()
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    version: int = Field(default=1, ge=1)

    @property
    def trace_id(self) -> str:
        return str(self.metadata.get("trace_id", ""))

    def evolve(self, **changes: Any) -> "ExecutionContext":
        """A new version with ``changes`` applied (validated)."""
        refused = (set(changes) - set(type(self).model_fields)) | ({"version", "execution_id"} & set(changes))
        if refused:
            raise ValueError(f"Cannot change {sorted(refused)}")
        values = {name: getattr(self, name) for name in type(self).model_fields}
        return type(self).model_validate({**values, **changes, "version": self.version + 1})

    def warn(self, *warnings: str) -> "ExecutionContext":
        return self.evolve(warnings=(*self.warnings, *warnings))
