"""Structured models of the planner: what a request means, what the project looks like, and the plan.

An :class:`ExecutionPlan` is the planner's only output. It is versioned, contains no timestamp and
no execution result: the same analysis and context always give the same plan (same ``plan_id``).
"""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.planning.task import Dependency, Estimate, Task

SCHEMA_VERSION = "1.0"


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class WorkKind(StrEnum):
    FEATURE = "feature"
    BUG_FIX = "bug_fix"
    REFACTORING = "refactoring"
    MIGRATION = "migration"
    DOCUMENTATION = "documentation"
    TESTING = "testing"
    ANALYSIS = "analysis"
    OTHER = "other"


class Level(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class PlanStatus(StrEnum):
    READY = "ready"
    NEEDS_CLARIFICATION = "needs_clarification"
    INVALID = "invalid"


# -- Understanding --------------------------------------------------------------------------------


class Question(_Model):
    id: str = Field(description="e.g. 'Q1'; answer it by this id")
    text: str
    why: str = ""
    suggestions: list[str] = Field(default_factory=list)
    blocking: bool = Field(default=True, description="The plan cannot be built without the answer")


class VersionChange(_Model):
    current: str | None = None
    target: str | None = None


class RequestAnalysis(_Model):
    """What the developer wants, as understood by the interpreter."""

    request: str
    goal: str = Field(min_length=1)
    kind: WorkKind
    on_topic: bool = Field(default=True, description="False when the request is not software engineering")
    rejection_reason: str | None = None
    targets: list[str] = Field(default_factory=list, description="Areas or components concerned")
    technologies: list[str] = Field(default_factory=list)
    versions: VersionChange | None = None
    constraints: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    questions: list[Question] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    interpreter: Literal["llm", "rules"]
    language: str = "en"
    warnings: list[str] = Field(default_factory=list)

    @property
    def blocking_questions(self) -> list[Question]:
        return [q for q in self.questions if q.blocking]


class FrameworkInfo(_Model):
    name: str
    version: str | None = None
    unit: str = "."


class PlanContext(_Model):
    """A compact, read-only view of the project (built from the Project Model)."""

    available: bool = True
    root: str = "."
    name: str | None = None
    project_type: str = "unknown"
    primary_language: str | None = None
    languages: list[str] = Field(default_factory=list)
    frameworks: list[FrameworkInfo] = Field(default_factory=list)
    units: list[str] = Field(default_factory=list)
    entry_points: list[str] = Field(default_factory=list)
    commands: dict[str, list[str]] = Field(default_factory=dict, description="purpose -> commands")
    test_frameworks: list[str] = Field(default_factory=list)
    conventions: list[str] = Field(default_factory=list)
    files: int = 0
    fingerprint: str = ""

    def command(self, purpose: str) -> str | None:
        commands = self.commands.get(purpose)
        return commands[0] if commands else None


NO_CONTEXT = PlanContext(available=False)


# -- Plan -----------------------------------------------------------------------------------------


class Risk(_Model):
    id: str
    description: str
    likelihood: Level
    impact: Level
    mitigation: str
    tasks: list[str] = Field(default_factory=list)


class Approval(_Model):
    task: str
    action: str = Field(description="What will change if the developer approves")


class Stage(_Model):
    index: int
    tasks: list[str] = Field(description="Tasks that may run in parallel once earlier stages are done")


class ExecutionPlan(_Model):
    schema_version: str = SCHEMA_VERSION
    plan_id: str
    status: PlanStatus
    request: str
    analysis: RequestAnalysis
    strategy: str | None = None
    goal: str
    context: PlanContext
    required_capabilities: list[str] = Field(default_factory=list)
    tasks: list[Task] = Field(default_factory=list, description="In execution order")
    dependencies: list[Dependency] = Field(default_factory=list)
    stages: list[Stage] = Field(default_factory=list)
    critical_path: list[str] = Field(default_factory=list)
    risks: list[Risk] = Field(default_factory=list)
    approvals: list[Approval] = Field(default_factory=list)
    validation_steps: list[str] = Field(default_factory=list)
    expected_result: str = ""
    estimate: Estimate | None = None
    questions: list[Question] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list, description="Why the plan is invalid, if it is")


class ValidationIssue(_Model):
    code: str
    message: str
    task: str | None = None


class ValidationReport(_Model):
    valid: bool
    errors: list[ValidationIssue] = Field(default_factory=list)
    warnings: list[ValidationIssue] = Field(default_factory=list)


class TaskEstimate(_Model):
    id: str
    title: str
    estimate: Estimate


class EstimateReport(_Model):
    plan_id: str
    status: PlanStatus
    estimate: Estimate | None
    tasks: list[TaskEstimate] = Field(default_factory=list)
    questions: list[Question] = Field(default_factory=list)


class PlanExplanation(_Model):
    plan_id: str
    explanation: str
