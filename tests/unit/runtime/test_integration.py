"""The runtime wired by the composition root: real planner (rules), real tools in a temporary workspace,
memory and knowledge adapters, SQLite history; only the LLM is fake (FR-001, FR-006, FR-014, SC-002)."""

from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from app.config import Settings
from app.container import build_runtime
from app.runtime import RuntimeState
from app.runtime.prompts import TASK_SYSTEM_PROMPT
from tests.conftest import FakeProvider, make_settings
from tests.unit.runtime.conftest import ScriptedToolModel, tool_call


def script(messages: list[BaseMessage]) -> AIMessage:
    first = messages[0]
    if isinstance(first, SystemMessage) and first.content == TASK_SYSTEM_PROMPT:
        results = [m for m in messages if isinstance(m, ToolMessage)]
        prompt = str(messages[1].content)
        if "No tool is needed" in prompt:
            return AIMessage(content="Task report: nothing to read")
        if not results and "must NOT change" in prompt:  # a read-only task: the model tries to write
            return tool_call("write_file", path="hacked.txt", content="x")
        if not results or str(results[-1].content).startswith("ERROR"):
            return tool_call("read_file", call_id=f"c{len(results)}", path="app.py")
        return AIMessage(content="Task report: read app.py")
    assert isinstance(first, HumanMessage) and "Write the final answer" in str(first.content)
    return AIMessage(content="Final answer for the developer")


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "app.py").write_text('def health():\n    return "ok"\n')
    (workspace / "pyproject.toml").write_text('[project]\nname = "shop"\ndependencies = ["fastapi"]\n')
    return make_settings(
        fs_workspace_root=workspace,
        planning_use_llm=False,
        memory_dir=tmp_path / "memory",
        memory_semantic=False,
        knowledge_vector_store="memory",
        knowledge_index_dir=tmp_path / "index",
        runtime_dir=tmp_path / "runtime",
        mcp_config_path=tmp_path / "no-mcp.json",
        supervisor_enabled=False,  # the runtime alone (the supervisor has its own end-to-end test)
    )


async def test_end_to_end_with_approval_and_memory(settings: Settings, tmp_path: Path) -> None:
    model = ScriptedToolModel(script=script)
    runtime = await build_runtime(settings, llm=FakeProvider(model))
    assert not (tmp_path / "runtime").exists()  # the history is opened on first use

    first = await runtime.submit("explain how the health endpoint works", session="s1")
    assert first.state is RuntimeState.COMPLETED, first
    assert first.response == "Final answer for the developer"
    assert "knowledge" in " ".join(first.warnings)  # not indexed yet: a warning, not a failure
    record = await runtime.get(first.execution_id)
    calls = record.context.tool_results
    refused = [c for c in calls if c.tool == "write_file"]
    assert refused and all(not c.ok and "not available for this task" in (c.error or "") for c in refused)
    assert not (Path(settings.fs_workspace_root) / "hacked.txt").exists()  # SC-002
    assert any(c.tool == "read_file" and c.ok and "health" in c.output for c in calls)

    change = await runtime.submit("add a docstring to the health function in app.py", session="s1")
    assert change.state is RuntimeState.WAITING and change.pending_approvals
    approvals = {a.task_id: True for a in change.pending_approvals}
    done = await runtime.resume(change.execution_id, approvals=approvals)
    while done.state is RuntimeState.WAITING:  # approvals are asked task by task, as they become ready
        done = await runtime.resume(
            done.execution_id, approvals={a.task_id: True for a in done.pending_approvals}
        )
    assert done.state in (RuntimeState.COMPLETED, RuntimeState.FAILED)
    assert {t.state for t in done.tasks} <= {"completed", "failed"}

    history = await runtime.history("s1")
    assert [h.execution_id for h in history][-1] == first.execution_id and (tmp_path / "runtime").is_dir()
    await runtime.close()  # flushes the conversation recording, closes the history
    remembered = [
        str(m.content)
        for call in model.calls
        for m in call
        if "What the platform remembers" in str(m.content)
    ]
    assert any("explain how the health endpoint works" in text for text in remembered)  # FR-014
