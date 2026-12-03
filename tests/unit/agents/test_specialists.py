"""Specialized agents: their instructions, the Runtime's tool loop, read-only enforcement (FR-010, SC-001)."""

from langchain_core.messages import AIMessage, BaseMessage, SystemMessage, ToolMessage

from app.agents.base.discovery import discover_profiles
from app.agents.base.specialist import AgentToolbox, Assignment, ToolLoopSpecialist, is_transient
from app.tools import ToolRequest, ToolResult, ToolSpec
from tests.conftest import FakeProvider
from tests.unit.agents.conftest import CONTEXT, REAL, task
from tests.unit.runtime.conftest import ScriptedToolModel, tool_call

PROMPTS = {p.name: prompt for p, prompt in discover_profiles()}


class Tools:
    def __init__(self) -> None:
        self.calls: list[ToolRequest] = []

    def specs(self) -> list[ToolSpec]:
        return [
            ToolSpec(
                name="read_file",
                description="r",
                input_schema={"type": "object"},
                source="local",
                read_only=True,
            ),
            ToolSpec(name="write_file", description="w", input_schema={"type": "object"}, source="local"),
        ]

    async def call(self, request: ToolRequest) -> ToolResult:
        self.calls.append(request)
        return ToolResult.success(request, "ok")


def agent(name: str, script) -> tuple[ToolLoopSpecialist, ScriptedToolModel]:  # type: ignore[no-untyped-def]
    model = ScriptedToolModel(script=script)
    return ToolLoopSpecialist(REAL[name], PROMPTS[name], FakeProvider(model)), model


def write_then_report(messages: list[BaseMessage]) -> AIMessage:
    if not any(isinstance(m, ToolMessage) for m in messages):
        return tool_call("write_file", path="app/login.py", content="fixed")
    return AIMessage(content=f"done: {messages[-1].content}")


async def test_the_coder_writes_with_its_own_instructions_and_reports_changes() -> None:
    coder, model = agent("coder", write_then_report)
    tools = Tools()
    result = await coder.run(
        Assignment(
            task=task("T2", "fix", modifies=True), agent="coder", deadline=30, previous_errors=["x: boom"]
        ),
        CONTEXT,
        tools,
    )
    assert result.ok and result.changes == ["app/login.py"] and result.tool_calls == 1
    system = model.calls[0][0]
    assert isinstance(system, SystemMessage) and "You are the CODER" in str(system.content)
    assert "Earlier attempts failed" in str(model.calls[0][1].content)
    assert {t["function"]["name"] for t in model.bound} == {"read_file", "write_file"}


async def test_read_only_agents_never_get_or_use_writing_tools() -> None:
    reviewer, model = agent("reviewer", write_then_report)
    tools = Tools()
    result = await reviewer.run(
        Assignment(task=task("T4", "review", modifies=True), agent="reviewer", deadline=30), CONTEXT, tools
    )
    assert [t["function"]["name"] for t in model.bound] == ["read_file"]  # SC-001: never offered
    assert tools.calls == [] and result.changes == []  # and refused if the model asks anyway
    assert "not available to this agent" in str(model.calls[1][-1].content)


async def test_toolbox_and_transient_classification() -> None:
    box = AgentToolbox(Tools(), may_modify=False)
    assert [s.name for s in box.specs()] == ["read_file"]
    refused = await box.call(ToolRequest(tool_name="write_file", arguments={"path": "x"}))
    assert not refused.ok and box.changes == []
    for error, temporary in [
        ("The task did not finish within 300s", True),
        ("The LLM failed: connection refused", True),
        ("MCP server 'docs' is unavailable", True),
        ("Invalid arguments for 'read_file'", False),
        (None, False),
    ]:
        assert is_transient(error) is temporary
