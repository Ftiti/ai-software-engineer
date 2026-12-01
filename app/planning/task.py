"""Tasks: the unit of work of a plan.

Strategies produce :class:`TaskDraft` objects (identified by a readable ``key``); the planner turns
them into :class:`Task` objects with a stable id (``T01``...), resolved dependencies, an estimate and
the approval flag. A task that **modifies** the project always **requires approval**: the planner
only plans, and the developer decides what may change.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class TaskKind(StrEnum):
    ANALYZE = "analyze"
    INSPECT = "inspect"
    DESIGN = "design"
    IMPLEMENT = "implement"
    FIX = "fix"
    MIGRATE = "migrate"
    CONFIGURE = "configure"
    TEST = "test"  # writes tests
    VERIFY = "verify"  # runs checks (tests, reproduction): reads, does not change the project
    REVIEW = "review"
    DOCUMENT = "document"
    REPORT = "report"


# Kinds that change the project (files, configuration, dependencies) unless a draft says otherwise.
MODIFYING_KINDS = frozenset(
    {TaskKind.IMPLEMENT, TaskKind.FIX, TaskKind.MIGRATE, TaskKind.CONFIGURE, TaskKind.TEST, TaskKind.DOCUMENT}
)
# Kinds whose result must be verified afterwards.
CODE_CHANGE_KINDS = frozenset({TaskKind.IMPLEMENT, TaskKind.FIX, TaskKind.MIGRATE, TaskKind.CONFIGURE})
VERIFICATION_KINDS = frozenset({TaskKind.TEST, TaskKind.VERIFY, TaskKind.REVIEW})

# Capabilities a kind of task needs by default, by name (the planner never imports a capability).
DEFAULT_CAPABILITIES: dict[TaskKind, tuple[str, ...]] = {
    TaskKind.ANALYZE: ("project", "knowledge", "filesystem"),
    TaskKind.INSPECT: ("code_intelligence", "knowledge", "filesystem"),
    TaskKind.DESIGN: (),
    TaskKind.IMPLEMENT: ("filesystem", "code_intelligence"),
    TaskKind.FIX: ("filesystem", "code_intelligence"),
    TaskKind.MIGRATE: ("filesystem", "terminal"),
    TaskKind.CONFIGURE: ("filesystem",),
    TaskKind.TEST: ("filesystem",),
    TaskKind.VERIFY: ("terminal",),
    TaskKind.REVIEW: ("git", "code_intelligence"),
    TaskKind.DOCUMENT: ("filesystem",),
    TaskKind.REPORT: (),
}


class TaskDraft(_Model):
    """A task as a strategy describes it, before ids, dependencies and estimates are resolved."""

    key: str = Field(min_length=1, description="Readable identifier, unique in the plan")
    title: str
    kind: TaskKind
    description: str = ""
    depends_on: list[str] = Field(default_factory=list, description="Keys of tasks that must come first")
    targets: list[str] = Field(default_factory=list, description="Areas, files or components concerned")
    capabilities: list[str] | None = None  # None = defaults of the kind
    modifies: bool | None = None  # None = defaults of the kind
    validation: list[str] = Field(default_factory=list, description="How to check the task is done")
    reason: str = ""

    @property
    def changes_project(self) -> bool:
        return self.kind in MODIFYING_KINDS if self.modifies is None else self.modifies

    @property
    def needed_capabilities(self) -> list[str]:
        return list(DEFAULT_CAPABILITIES[self.kind] if self.capabilities is None else self.capabilities)


class Complexity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    VERY_HIGH = "very_high"


class Estimate(_Model):
    complexity: Complexity
    min_minutes: int = Field(ge=0)
    max_minutes: int = Field(ge=0)
    confidence: float = Field(ge=0.0, le=1.0)
    reasons: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _ordered(self) -> "Estimate":
        if self.min_minutes > self.max_minutes:
            raise ValueError("min_minutes must not exceed max_minutes")
        return self


class Task(_Model):
    id: str = Field(description="Stable id in the plan, e.g. 'T01'")
    key: str
    title: str
    kind: TaskKind
    description: str = ""
    targets: list[str] = Field(default_factory=list)
    capabilities: list[str] = Field(default_factory=list)
    depends_on: list[str] = Field(default_factory=list, description="Ids of the tasks that must come first")
    modifies: bool
    requires_approval: bool = Field(description="The developer must approve before the task is executed")
    estimate: Estimate | None = None
    validation: list[str] = Field(default_factory=list)
    reason: str = ""


class Dependency(_Model):
    task: str
    depends_on: str
    reason: str = Field(description="'declared' by the strategy, or the implied rule that added it")
