"""Data of the Architect: the facts it gathers, its analyses and its design."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Level = Literal["low", "medium", "high"]


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# -- facts ----------------------------------------------------------------------------------------


class CoverageNote(_Model):
    area: str
    available: bool
    reason: str = ""


class ProjectFacts(_Model):
    name: str = ""
    type: str = "unknown"
    description: str = ""
    styles: list[str] = Field(default_factory=list)
    layers: list[str] = Field(default_factory=list)
    units: list[str] = Field(default_factory=list)
    languages: dict[str, float] = Field(default_factory=dict, description="language -> share of code")
    frameworks: list[str] = Field(default_factory=list)
    modules: list[str] = Field(default_factory=list, description="Module boundaries (folders)")
    entry_points: list[str] = Field(default_factory=list)
    config_files: list[str] = Field(default_factory=list)
    ci: list[str] = Field(default_factory=list)
    docker: bool = False
    test_frameworks: list[str] = Field(default_factory=list)
    test_directories: list[str] = Field(default_factory=list)
    test_files: int = 0
    test_commands: list[str] = Field(default_factory=list)
    build_tools: list[str] = Field(default_factory=list)
    build_commands: list[str] = Field(default_factory=list)
    conventions: list[str] = Field(default_factory=list)
    external_dependencies: int = 0
    services: list[str] = Field(default_factory=list)


class GraphNode(_Model):
    module: str
    path: str
    language: str = ""
    lines: int = 0
    classes: int = 0
    functions: int = 0
    long_functions: int = 0
    class_names: list[str] = Field(default_factory=list)


class GraphEdge(_Model):
    source: str
    target: str
    imports: int = 1


class GraphFacts(_Model):
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)
    external: dict[str, int] = Field(default_factory=dict)
    truncated: bool = False


class Passage(_Model):
    citation: str
    text: str


class ArchitectureFacts(_Model):
    project: ProjectFacts | None = None
    graph: GraphFacts | None = None
    knowledge: list[Passage] = Field(default_factory=list)
    previous_decisions: list[str] = Field(default_factory=list)
    coverage: list[CoverageNote] = Field(default_factory=list)
    tool_calls: int = 0


# -- analysis -------------------------------------------------------------------------------------


class ComponentMetrics(_Model):
    name: str
    modules: int
    lines: int
    fan_in: int
    fan_out: int
    instability: float


class ModuleMetrics(_Model):
    module: str
    path: str
    component: str
    lines: int
    symbols: int
    fan_in: int
    fan_out: int


class ComponentEdge(_Model):
    source: str
    target: str
    imports: int


class Cycle(_Model):
    level: Literal["module", "component"]
    members: list[str]


class ApiModule(_Model):
    module: str
    component: str
    used_by_components: int
    classes: list[str] = Field(default_factory=list)


class DependencyAnalysis(_Model):
    components: list[ComponentMetrics] = Field(default_factory=list)
    component_edges: list[ComponentEdge] = Field(default_factory=list)
    modules: list[ModuleMetrics] = Field(default_factory=list)
    cycles: list[Cycle] = Field(default_factory=list)
    hubs: list[str] = Field(default_factory=list)
    public_api: list[ApiModule] = Field(default_factory=list)
    external: dict[str, int] = Field(default_factory=dict, description="Third-party packages (no stdlib)")
    module_edges: list[tuple[str, str]] = Field(default_factory=list)


class Impact(_Model):
    seeds: list[str]
    modules: list[str]
    components: list[str]
    dependents: dict[str, list[str]] = Field(default_factory=dict)
    lines: int = 0
    sources: list[str] = Field(default_factory=list, description="Why each seed was chosen")


class Smell(_Model):
    kind: Literal[
        "cyclic_dependency",
        "god_module",
        "hub_module",
        "unstable_dependency",
        "long_functions",
        "missing_tests",
        "configuration_sprawl",
    ]
    severity: Level
    location: str
    evidence: list[str]
    suggestion: str


class Pattern(_Model):
    name: str
    where: list[str]
    evidence: str


# -- design ---------------------------------------------------------------------------------------


class ComplexityEstimate(_Model):
    level: Literal["low", "medium", "high", "very_high"]
    min_hours: float
    max_hours: float
    confidence: float = Field(ge=0, le=1)
    reasons: list[str] = Field(default_factory=list)


class Step(_Model):
    order: int
    title: str
    components: list[str] = Field(default_factory=list)
    details: str = ""


class Risk(_Model):
    description: str
    likelihood: Level
    impact: Level
    mitigation: str


class Strategy(_Model):
    sequence: list[Step] = Field(default_factory=list)
    migration_needed: bool = False
    migration: list[Step] = Field(default_factory=list)
    rollback: list[str] = Field(default_factory=list)
    risks: list[Risk] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)


class TechnicalDesign(_Model):
    proposal: str
    decisions: list[str] = Field(default_factory=list)
    alternatives: list[str] = Field(default_factory=list)
    method: Literal["llm", "template"]
    warnings: list[str] = Field(default_factory=list)


class ArchitectureReport(_Model):
    title: str
    objective: str
    task_id: str
    facts: ArchitectureFacts
    analysis: DependencyAnalysis
    smells: list[Smell] = Field(default_factory=list)
    patterns: list[Pattern] = Field(default_factory=list)
    impact: Impact | None = None
    estimate: ComplexityEstimate | None = None
    strategy: Strategy | None = None
    design: TechnicalDesign | None = None
    document: str | None = None
    remembered: int = 0
    markdown: str = ""
