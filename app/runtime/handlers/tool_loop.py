"""The default task handler: the LLM chooses and calls tools until the task is done.

::

    messages = [system prompt, task + context]
    loop: model(messages, tools of the task) ─► tool calls? ─► ToolInvoker.call ─► ToolMessage ─► model …
          no tool call ─► the answer is the task's output

Bounded by a number of tool calls and a time limit. Only the tools the task may use are offered (read-only
ones unless the task modifies the project and was approved); tool errors go back to the model.
"""

import asyncio
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from app.providers.llm import LLMProvider
from app.runtime.context import ContextPiece, ExecutionContext
from app.runtime.dispatcher import render
from app.runtime.ports import ToolInvoker
from app.runtime.prompts import TASK_PROMPT, TASK_SYSTEM_PROMPT
from app.runtime.schemas import TaskOutcome, WorkTask
from app.tools import ToolRequest, ToolSpec

NO_TOOL_SUPPORT = (
    "The model {model!r} cannot call tools. Set RUNTIME_LLM_MODEL to a model that can "
    "(with Ollama: llama3.1:8b, mistral, qwen2.5)."
)


class ToolLoopHandler:
    name = "tool_loop"

    def __init__(
        self,
        llm: LLMProvider,
        *,
        model: str | None = None,
        max_tool_calls: int = 8,
        timeout: float = 300.0,
        output_chars: int = 4000,
        context_chars: int = 3000,
        system_prompt: str = TASK_SYSTEM_PROMPT,
    ) -> None:
        self._llm = llm
        self._system_prompt = system_prompt
        self._model = model
        self._max_tool_calls = max_tool_calls
        self._timeout = timeout
        self._output_chars = output_chars
        self._context_chars = context_chars

    async def run(self, task: WorkTask, context: ExecutionContext, tools: ToolInvoker) -> TaskOutcome:
        specs = tools.specs()
        model_name = self._model or self._llm.model_info.model
        try:
            model: Any = self._llm.chat_model(model=self._model, temperature=0.0)
            if specs:
                model = model.bind_tools([to_function(spec) for spec in specs])
        except NotImplementedError:
            return TaskOutcome(ok=False, error=NO_TOOL_SUPPORT.format(model=model_name))
        except Exception as exc:  # provider configuration (missing key, unknown model)
            return TaskOutcome(ok=False, error=f"The LLM is unavailable: {exc}")
        messages: list[BaseMessage] = [
            SystemMessage(content=self._system_prompt),
            HumanMessage(content=self.prompt(task, context, specs)),
        ]
        try:
            async with asyncio.timeout(self._timeout):
                return await self._loop(model, messages, tools)
        except TimeoutError:
            return TaskOutcome(ok=False, error=f"The task did not finish within {self._timeout:g}s")
        except Exception as exc:  # model or network failure: readable, never a crash
            if "does not support tools" in str(exc):
                return TaskOutcome(ok=False, error=NO_TOOL_SUPPORT.format(model=model_name))
            return TaskOutcome(ok=False, error=f"The LLM failed: {exc}")

    async def _loop(self, model: Any, messages: list[BaseMessage], tools: ToolInvoker) -> TaskOutcome:
        calls = 0
        while True:
            reply: AIMessage = await model.ainvoke(messages)
            messages.append(reply)
            if not reply.tool_calls:
                text = reply.content if isinstance(reply.content, str) else str(reply.content)
                return TaskOutcome(ok=True, output=text.strip() or "(the model gave no report)")
            for call in reply.tool_calls:
                if calls >= self._max_tool_calls:
                    return TaskOutcome(
                        ok=False,
                        output=_last_text(messages),
                        error=f"The task needed more than {self._max_tool_calls} tool calls "
                        "(RUNTIME_MAX_TOOL_CALLS)",
                    )
                calls += 1
                result = await tools.call(
                    ToolRequest(
                        tool_name=call["name"], arguments=call.get("args") or {}, call_id=call.get("id")
                    )
                )
                content = render(result.output, self._output_chars) if result.ok else f"ERROR: {result.error}"
                messages.append(ToolMessage(content=content, tool_call_id=call.get("id") or call["name"]))

    def prompt(self, task: WorkTask, context: ExecutionContext, specs: list[ToolSpec]) -> str:
        previous = "".join(
            f"\n# Result of {dep}\n{context.outputs[dep][: self._context_chars // 2]}\n"
            for dep in task.depends_on
            if dep in context.outputs
        )
        permission = (
            "\nYou MAY change the project: the developer approved this task.\n"
            if task.modifies
            else "\nYou must NOT change the project: only read and analyse.\n"
        )
        if not specs:
            permission += "No tool is needed for this task: answer directly.\n"
        return TASK_PROMPT.format(
            id=task.id,
            title=task.title,
            kind=task.kind,
            description=task.description,
            targets=f"Targets: {', '.join(task.targets)}\n" if task.targets else "",
            validation=f"Done when: {'; '.join(task.validation)}\n" if task.validation else "",
            permission=permission,
            request=context.request,
            previous=previous,
            memory=_pieces("What the platform remembers", context.memory, self._context_chars),
            knowledge=_pieces("Project knowledge", context.knowledge, self._context_chars),
        )


def to_function(spec: ToolSpec) -> dict[str, Any]:
    """A tool spec in the function-calling format every chat model accepts."""
    return {
        "type": "function",
        "function": {"name": spec.name, "description": spec.description, "parameters": spec.input_schema},
    }


def _pieces(title: str, pieces: tuple[ContextPiece, ...], limit: int) -> str:
    text = "\n".join(p.text for p in pieces if p.text.strip())
    return f"\n# {title}\n{text[:limit]}\n" if text else ""


def _last_text(messages: list[BaseMessage]) -> str:
    for message in reversed(messages):
        if isinstance(message, AIMessage) and isinstance(message.content, str) and message.content.strip():
            return message.content.strip()
    return ""
