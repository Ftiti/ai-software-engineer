"""Models of the memory engine."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

Metadata = dict[str, str | int | float | bool]


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class MemoryType(StrEnum):
    WORKING = "working"  # the current task; in-process, short-lived
    CONVERSATION = "conversation"  # messages of a session; compressed when long
    SESSION = "session"  # notes and state of a session
    PROJECT = "project"  # decisions, conventions and facts of a project
    LONG_TERM = "long_term"  # the developer's preferences and lessons, across projects


class MemoryKind(StrEnum):
    MESSAGE = "message"
    DECISION = "decision"
    FACT = "fact"
    PREFERENCE = "preference"
    NOTE = "note"
    SUMMARY = "summary"
    TASK = "task"


class SummaryMethod(StrEnum):
    LLM = "llm"
    EXTRACTIVE = "extractive"


class MemoryItem(_Model):
    id: str
    type: MemoryType
    scope: str = Field(description="Session id, project id, 'global' or task id")
    kind: MemoryKind
    content: str
    role: str | None = None
    tags: list[str] = Field(default_factory=list)
    metadata: Metadata = Field(default_factory=dict)
    importance: float = Field(ge=0.0, le=1.0)
    created_at: datetime
    updated_at: datetime
    expires_at: datetime | None = None
    superseded_by: str | None = None
    embedded: bool = False


class NewMemory(_Model):
    content: str = Field(min_length=1)
    type: MemoryType = MemoryType.PROJECT
    kind: MemoryKind = MemoryKind.NOTE
    scope: str | None = None
    role: str | None = None
    tags: list[str] = Field(default_factory=list)
    metadata: Metadata = Field(default_factory=dict)
    importance: float | None = Field(default=None, ge=0.0, le=1.0)
    ttl_seconds: int | None = Field(
        default=None, ge=0, description="Overrides the type's lifetime; 0 = never"
    )
    subject: str | None = Field(
        default=None, description="A decision with the same subject supersedes older ones"
    )


class MemoryPatch(_Model):
    content: str | None = Field(default=None, min_length=1)
    tags: list[str] | None = None
    metadata: Metadata | None = None
    importance: float | None = Field(default=None, ge=0.0, le=1.0)
    expires_at: datetime | None = None
    superseded_by: str | None = None


class MemoryQuery(_Model):
    text: str = ""
    types: list[MemoryType] = Field(default_factory=list)
    scopes: list[str] = Field(default_factory=list)
    kinds: list[MemoryKind] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    since: datetime | None = None
    until: datetime | None = None
    k: int | None = Field(default=None, ge=1)
    include_superseded: bool = False


class MemoryHit(_Model):
    item: MemoryItem
    score: float
    semantic: float | None = None
    keyword: float | None = None
    recency: float
    importance: float
    reasons: list[str] = Field(default_factory=list)


class RecallResult(_Model):
    query: str
    hits: list[MemoryHit]
    total_candidates: int
    warnings: list[str] = Field(default_factory=list)


class Summary(_Model):
    type: MemoryType
    scope: str
    text: str
    method: SummaryMethod
    covered: int
    warnings: list[str] = Field(default_factory=list)


class CompressionReport(_Model):
    scope: str
    summarized: int
    kept: int
    decisions_saved: int
    method: SummaryMethod
    warnings: list[str] = Field(default_factory=list)


class RecordedMessage(_Model):
    item: MemoryItem
    compression: CompressionReport | None = None


class MemoryContext(_Model):
    context: str
    sections: dict[str, int] = Field(description="Characters used per section")
    citations: list[str]
    characters: int
    truncated: bool
