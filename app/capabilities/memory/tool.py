"""Memory tools: thin wrappers around the :class:`MemoryEngine` (scopes resolved from the project path).

Error translation and serialisation come from :class:`app.capabilities.base.AsyncCapabilityTool`.
"""

from typing import Any, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from app.capabilities.base import AsyncCapabilityTool
from app.capabilities.memory.scope import ProjectScopes
from app.memory import MemoryEngine, MemoryKind, MemoryQuery, MemoryType, NewMemory
from app.memory.exceptions import MemoryEngineError
from app.memory.manager import DEFAULT_SESSION, GLOBAL_SCOPE
from app.tools import BaseTool

InputT = TypeVar("InputT", bound=BaseModel)
PathField = Field(default=".", description="Project folder, relative to the workspace.")
SessionField = Field(default=DEFAULT_SESSION, description="Conversation session id.")


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RememberRequest(_Request):
    content: str = Field(min_length=1, description="What to remember, in one or two sentences.")
    type: MemoryType = Field(
        default=MemoryType.PROJECT,
        description="project (decisions, facts), long_term (preferences), session, working.",
    )
    kind: MemoryKind = Field(
        default=MemoryKind.DECISION, description="decision, fact, preference, note or task."
    )
    tags: list[str] = Field(default_factory=list)
    importance: float | None = Field(default=None, ge=0.0, le=1.0)
    subject: str | None = Field(
        default=None, description="e.g. 'database': replaces the previous decision on it."
    )
    path: str = PathField
    session: str = SessionField


class RecallRequest(_Request):
    query: str = Field(
        default="", description="What you want to remember; empty = most recent and important."
    )
    types: list[MemoryType] = Field(
        default_factory=list, description="Memory types to search (default: all)."
    )
    kinds: list[MemoryKind] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    k: int | None = Field(default=None, ge=1)
    path: str = PathField
    session: str = SessionField


class ForgetRequest(_Request):
    id: str = Field(min_length=1, description="Id of the memory to delete.")


class SummarizeRequest(_Request):
    type: MemoryType = MemoryType.CONVERSATION
    path: str = PathField
    session: str = SessionField


class ForgetResult(BaseModel):
    id: str
    deleted: bool


class MemoryTool(AsyncCapabilityTool[InputT]):
    errors = (MemoryEngineError,)

    def __init__(self, engine: MemoryEngine, scopes: ProjectScopes) -> None:
        self._engine = engine
        self._scopes = scopes


class RememberTool(MemoryTool[RememberRequest]):
    name = "remember"
    read_only = True
    description = (
        "Store a memory: a project decision or fact, a developer preference, a session note. Secrets are "
        "redacted. Give a 'subject' to a decision so a later one on the same subject replaces it."
    )
    input_model = RememberRequest

    async def _arun(self, params: RememberRequest) -> BaseModel:
        project = await self._scopes.project_id(params.path) if params.type is MemoryType.PROJECT else None
        new = NewMemory(
            content=params.content,
            type=params.type,
            kind=params.kind,
            tags=params.tags,
            importance=params.importance,
            subject=params.subject,
        )
        return await self._engine.remember(new, session=params.session, project=project)


class RecallTool(MemoryTool[RecallRequest]):
    name = "recall"
    read_only = True
    description = (
        "Recall memories relevant to a question (past decisions, preferences, conversation), ranked by "
        "meaning, matching words, recency and importance, with the reasons."
    )
    input_model = RecallRequest

    async def _arun(self, params: RecallRequest) -> BaseModel:
        project = await self._scopes.project_id(params.path)
        query = MemoryQuery(
            text=params.query,
            types=params.types,
            kinds=params.kinds,
            tags=params.tags,
            k=params.k,
            scopes=[project, params.session, GLOBAL_SCOPE],
        )
        return await self._engine.recall(query)


class ForgetTool(MemoryTool[ForgetRequest]):
    name = "forget"
    description = "Delete a memory by id (when the developer asks to forget it, or it is wrong)."
    input_model = ForgetRequest

    async def _arun(self, params: ForgetRequest) -> BaseModel:
        await self._engine.forget(params.id)
        return ForgetResult(id=params.id, deleted=True)


class SummarizeMemoryTool(MemoryTool[SummarizeRequest]):
    name = "summarize_memory"
    read_only = True
    description = "Summarize a memory scope: the conversation of a session (default), the project, long-term."
    input_model = SummarizeRequest

    async def _arun(self, params: SummarizeRequest) -> BaseModel:
        if params.type is MemoryType.PROJECT:
            scope = await self._scopes.project_id(params.path)
        elif params.type is MemoryType.LONG_TERM:
            scope = GLOBAL_SCOPE
        else:
            scope = params.session
        return await self._engine.summarize(params.type, scope)


TOOL_CLASSES: tuple[type[MemoryTool[Any]], ...] = (RememberTool, RecallTool, ForgetTool, SummarizeMemoryTool)


def memory_tools(engine: MemoryEngine, scopes: ProjectScopes) -> list[BaseTool[Any]]:
    return [tool_class(engine, scopes) for tool_class in TOOL_CLASSES]
