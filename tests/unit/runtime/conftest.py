"""Fakes for the runtime: plan source, context sources, task handlers, tools and a tool-calling model."""

from collections.abc import Callable, Sequence
from typing import Any

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import BaseModel, Field

from app.providers.runtimestore import ExecutionStore, InProcessExecutionStore
from app.runtime import (
    AgentRuntime,
    AuthorizationMiddleware,
    AuthorizationPolicy,
    ContextPiece,
    Dispatcher,
    ExecutionContext,
    ExecutionHistory,
    Middleware,
    MiddlewareChain,
    PlanQuestion,
    PlanStatus,
    Scheduler,
    SourceUnavailable,
    TaskOutcome,
    ToolInvoker,
    WorkPlan,
    WorkTask,
)
from app.tools import BaseTool, ToolManager, ToolRegistry, ToolRequest
from app.tools.adapters import LocalToolAdapter

# -- tools ----------------------------------------------------------------------------------------


class NoteInput(BaseModel):
    name: str = "todo"
    text: str = ""


class ReadNote(BaseTool[NoteInput]):
    name = "read_note"
    description = "Read a note."
    input_model = NoteInput
    read_only = True

    def __init__(self, notes: dict[str, str]) -> None:
        self.notes = notes

    async def execute(self, params: NoteInput) -> str:
        return self.notes.get(params.name, "(empty)")


class WriteNote(BaseTool[NoteInput]):
    name = "write_note"
    description = "Write a note."
    input_model = NoteInput

    def __init__(self, notes: dict[str, str]) -> None:
        self.notes = notes

    async def execute(self, params: NoteInput) -> str:
        self.notes[params.name] = params.text
        return "written"


class BrokenTool(BaseTool[NoteInput]):
    name = "broken"
    description = "Always fails."
    input_model = NoteInput
    read_only = True

    async def execute(self, params: NoteInput) -> str:
        raise RuntimeError("disk on fire")


CATALOG = {"notes": ["read_note", "write_note", "broken"]}


def tool_manager(notes: dict[str, str]) -> ToolManager:
    tools = [ReadNote(notes), WriteNote(notes), BrokenTool()]
    return ToolManager(ToolRegistry(LocalToolAdapter(t) for t in tools))


# -- plans ----------------------------------------------------------------------------------------


def task(
    task_id: str,
    *depends_on: str,
    modifies: bool = False,
    approval: bool | None = None,
    capabilities: Sequence[str] = ("notes",),
    handler: str = "fake",
) -> WorkTask:
    return WorkTask(
        id=task_id,
        title=f"Task {task_id}",
        description=f"do {task_id}",
        capabilities=list(capabilities),
        depends_on=list(depends_on),
        modifies=modifies,
        requires_approval=modifies if approval is None else approval,
        handler=handler,
    )


def plan_of(*tasks: WorkTask, status: PlanStatus = PlanStatus.READY, **extra: Any) -> WorkPlan:
    return WorkPlan(plan_id="p1", status=status, goal="the goal", tasks=list(tasks), **extra)


QUESTION = PlanQuestion(id="Q1", text="Which database?")


class FakePlanSource:
    name = "fake_planner"

    def __init__(self, *plans: WorkPlan | Callable[[ExecutionContext], WorkPlan]) -> None:
        self.plans = list(plans)
        self.contexts: list[ExecutionContext] = []

    async def plan(self, context: ExecutionContext) -> WorkPlan:
        self.contexts.append(context)
        plan = self.plans.pop(0) if len(self.plans) > 1 else self.plans[0]
        return plan(context) if callable(plan) else plan


class FakeSource:
    def __init__(self, name: str, kind: str, text: str = "", *, fail: bool = False) -> None:
        self.name, self.kind, self.text, self.fail = name, kind, text, fail

    async def load(self, context: ExecutionContext) -> ContextPiece:
        if self.fail:
            raise SourceUnavailable("not indexed")
        return ContextPiece(source=self.name, kind=self.kind, text=self.text, citations=["c1"])


Behaviour = Callable[[WorkTask, ExecutionContext, ToolInvoker], Any]


class FakeHandler:
    """Runs tasks with a scripted behaviour (default: read a note, succeed)."""

    def __init__(self, name: str = "fake", behaviour: Behaviour | None = None) -> None:
        self.name = name
        self.behaviour = behaviour
        self.ran: list[str] = []
        self.contexts: list[ExecutionContext] = []

    async def run(self, task: WorkTask, context: ExecutionContext, tools: ToolInvoker) -> TaskOutcome:
        self.ran.append(task.id)
        self.contexts.append(context)
        if self.behaviour is not None:
            result = self.behaviour(task, context, tools)
            if hasattr(result, "__await__"):
                result = await result
            return result  # type: ignore[no-any-return]
        await tools.call(ToolRequest(tool_name="read_note", arguments={"name": "todo"}))
        return TaskOutcome(ok=True, output=f"{task.id} done")


def make_runtime(
    *plans: WorkPlan,
    handlers: Sequence[Any] | None = None,
    sources: Sequence[Any] = (),
    store: ExecutionStore | None = None,
    middleware: Sequence[Middleware] = (),
    notes: dict[str, str] | None = None,
    max_parallel: int = 1,
    policy: AuthorizationPolicy | None = None,
    plan_source: Any = None,
) -> AgentRuntime:
    tools = tool_manager({} if notes is None else notes)
    policy = policy or AuthorizationPolicy()
    specs = {spec.name: spec for spec in tools.list_tools()}
    chain = MiddlewareChain([*middleware, AuthorizationMiddleware(lambda: specs, policy)])
    dispatcher = Dispatcher(
        plan_source or FakePlanSource(*plans),
        tools,
        handlers=handlers if handlers is not None else [FakeHandler()],
        middleware=chain,
        catalog=CATALOG,
        policy=policy,
    )
    return AgentRuntime(
        dispatcher,
        sources=sources,
        history=ExecutionHistory(store) if store is not None else None,
        scheduler=Scheduler(max_parallel),
    )


@pytest.fixture
def store() -> InProcessExecutionStore:
    return InProcessExecutionStore()


# -- a chat model that calls tools ----------------------------------------------------------------

Script = Callable[[list[BaseMessage]], AIMessage]


class ScriptedToolModel(BaseChatModel):
    """Replies by a function of the conversation; records the tools it was given."""

    script: Any
    bound: list[dict[str, Any]] = Field(default_factory=list)
    calls: list[list[BaseMessage]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "ScriptedToolModel":  # type: ignore[override]
        self.bound = list(tools)
        return self

    def _generate(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> ChatResult:
        self.calls.append(list(messages))
        return ChatResult(generations=[ChatGeneration(message=self.script(messages))])


def tool_call(tool: str, call_id: str = "c1", **args: Any) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": tool, "args": args, "id": call_id}])
