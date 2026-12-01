"""The execution context: immutable, versioned (FR-002)."""

import pytest
from pydantic import ValidationError

from app.runtime import ContextPiece, ExecutionContext, RuntimeState


def make() -> ExecutionContext:
    return ExecutionContext(
        execution_id="e1", session_id="s1", project_id="p1", request="add login", metadata={"trace_id": "t"}
    )


def test_holds_what_a_step_needs() -> None:
    context = make()
    assert (context.execution_id, context.session_id, context.project_id, context.request) == (
        "e1",
        "s1",
        "p1",
        "add login",
    )
    assert context.state is RuntimeState.CREATED and context.plan is None and context.version == 1
    assert context.memory == context.knowledge == context.tool_results == ()
    assert context.trace_id == "t"


def test_immutable_and_evolved_into_new_versions() -> None:
    context = make()
    with pytest.raises(ValidationError):
        context.request = "other"  # type: ignore[misc]
    piece = ContextPiece(source="memory", kind="memory", text="We use JWT")
    evolved = context.evolve(memory=(piece,), state=RuntimeState.PLANNING)
    assert evolved.version == 2 and evolved.memory == (piece,) and evolved.state is RuntimeState.PLANNING
    assert context.version == 1 and context.memory == ()  # the old version is unchanged
    assert evolved.warn("careful").warnings == ("careful",) and evolved.warn("x").version == 3


@pytest.mark.parametrize("field", ["version", "execution_id", "nonsense"])
def test_evolve_refuses_identity_version_and_unknown_fields(field: str) -> None:
    with pytest.raises(ValueError, match="Cannot change"):
        make().evolve(**{field: "x"})


def test_evolve_validates() -> None:
    with pytest.raises(ValidationError):
        make().evolve(request="")
