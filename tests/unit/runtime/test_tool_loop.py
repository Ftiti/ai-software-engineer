"""The default task handler: the LLM chooses tools, within limits (FR-008, US3)."""

import asyncio
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

from app.runtime import ContextPiece, ExecutionContext, TaskOutcome, ToolLoopHandler
from app.tools import ToolRequest, ToolResult, ToolSpec
from tests.conftest import FakeProvider
from tests.unit.runtime.conftest import ScriptedToolModel, task, tool_call

CONTEXT = ExecutionContext(
    execution_id="e",
    request="what is on my todo list?",
    memory=(ContextPiece(source="memory", kind="memory", text="The developer prefers French"),),
    knowledge=(ContextPiece(source="knowledge", kind="knowledge", text="[1] notes.md: todo list"),),
    outputs={"T0": "previous findings"},
)


class Tools:
    def __init__(self, *names: str, fail: bool = False) -> None:
        self.names, self.fail = names, fail
        self.calls: list[ToolRequest] = []

    def specs(self) -> list[ToolSpec]:
        return [
            ToolSpec(name=n, description=n, input_schema={"type": "object"}, source="local")
            for n in self.names
        ]

    async def call(self, request: ToolRequest) -> ToolResult:
        self.calls.append(request)
        if self.fail:
            return ToolResult.failure(request, "file not found")
        return ToolResult.success(request, {"content": "buy milk " * 10})


def handler(script: Any, **options: Any) -> tuple[ToolLoopHandler, ScriptedToolModel]:
    model = ScriptedToolModel(script=script)
    return ToolLoopHandler(FakeProvider(model), **options), model


def tools_then_answer(messages: list[BaseMessage]) -> AIMessage:
    results = [m for m in messages if isinstance(m, ToolMessage)]
    if not results:
        return tool_call("read_note", name="todo")
    return AIMessage(content=f"The list says: {results[-1].content[:8]}")


async def test_calls_tools_then_reports() -> None:
    loop, model = handler(tools_then_answer, output_chars=50)
    tools = Tools("read_note")
    outcome = await loop.run(task("T1", "T0"), CONTEXT, tools)
    assert outcome == TaskOutcome(ok=True, output='The list says: {"conten')
    assert [c.tool_name for c in tools.calls] == ["read_note"] and tools.calls[0].arguments == {
        "name": "todo"
    }
    assert model.bound[0]["function"]["name"] == "read_note"
    prompt = str(model.calls[0][1].content)
    for expected in (
        "Task T1",
        "must NOT change",
        "prefers French",
        "notes.md",
        "Result of T0",
        "previous findings",
    ):
        assert expected in prompt
    tool_message = model.calls[1][-1]
    assert isinstance(tool_message, ToolMessage) and "truncated" in str(tool_message.content)


async def test_tool_errors_go_back_to_the_model() -> None:
    def script(messages: list[BaseMessage]) -> AIMessage:
        results = [m for m in messages if isinstance(m, ToolMessage)]
        return tool_call("read_note") if not results else AIMessage(content=f"saw: {results[0].content}")

    loop, _ = handler(script)
    outcome = await loop.run(task("T1"), CONTEXT, Tools("read_note", fail=True))
    assert outcome.ok and outcome.output == "saw: ERROR: file not found"


async def test_tool_call_limit() -> None:
    loop, _ = handler(lambda messages: tool_call("read_note"), max_tool_calls=3)
    tools = Tools("read_note")
    outcome = await loop.run(task("T1"), CONTEXT, tools)
    assert not outcome.ok and "more than 3 tool calls" in (outcome.error or "") and len(tools.calls) == 3


async def test_time_limit() -> None:
    class Slow(Tools):
        async def call(self, request: ToolRequest) -> ToolResult:
            await asyncio.sleep(5)
            return ToolResult.success(request, "late")

    loop, _ = handler(lambda messages: tool_call("read_note"), timeout=0.05)
    outcome = await loop.run(task("T1"), CONTEXT, Slow("read_note"))
    assert not outcome.ok and "within 0.05s" in (outcome.error or "")


async def test_tasks_without_tools_answer_directly() -> None:
    loop, model = handler(lambda messages: AIMessage(content="design: use a queue"))
    outcome = await loop.run(task("T1", capabilities=[], modifies=True, approval=False), CONTEXT, Tools())
    assert outcome.output == "design: use a queue" and model.bound == []
    assert "MAY change" in str(model.calls[0][1].content) and "answer directly" in str(
        model.calls[0][1].content
    )


async def test_models_without_tool_support_are_explained() -> None:
    class NoTools(ScriptedToolModel):
        def bind_tools(self, tools: Any, **kwargs: Any) -> Any:  # type: ignore[override]
            raise NotImplementedError

    outcome = await ToolLoopHandler(FakeProvider(NoTools(script=None))).run(
        task("T1"), CONTEXT, Tools("read_note")
    )
    assert (
        not outcome.ok
        and "cannot call tools" in (outcome.error or "")
        and "RUNTIME_LLM_MODEL" in (outcome.error or "")
    )

    def ollama_refusal(messages: list[BaseMessage]) -> AIMessage:
        raise ValueError("registry.ollama.ai/library/phi3:latest does not support tools (status code: 400)")

    loop, _ = handler(ollama_refusal)
    outcome = await loop.run(task("T1"), CONTEXT, Tools("read_note"))
    assert "cannot call tools" in (outcome.error or "")

    def broken(messages: list[BaseMessage]) -> AIMessage:
        raise ConnectionError("ollama is down")

    loop, _ = handler(broken)
    assert "The LLM failed: ollama is down" in ((await loop.run(task("T1"), CONTEXT, Tools())).error or "")
