"""The Project Model: a structured, versioned description of a software project.

It is produced by :class:`~app.capabilities.project.analyzer.ProjectAnalyzer` and consumed by tools
and, in-process, by future agents (planner, architect, coder, tester, reviewer). Every detected fact
carries a ``confidence`` and the ``evidence`` it is based on, so a consumer can judge and cite it.

Paths are relative to the workspace root and use ``/``. Lists are sorted deterministically, and
the model holds no timestamp: the same project always gives the same model.
"""

from enum import StrEnum
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.0"


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# -- Enumerations -------------------------------------------------------------------------------


class LanguageKind(StrEnum):
    PROGRAMMING = "programming"
    MARKUP = "markup"
    STYLESHEET = "stylesheet"
    DATA = "data"
    DOCUMENTATION = "documentation"


class FrameworkCategory(StrEnum):
    BACKEND = "backend"
    FRONTEND = "frontend"
    FULLSTACK = "fullstack"


class ProjectType(StrEnum):
    BACKEND = "backend"
    FRONTEND = "frontend"
    FULLSTACK = "fullstack"
    LIBRARY = "library"
    CLI = "cli"
    MONOREPO = "monorepo"
    MICROSERVICES = "microservices"
    UNKNOWN = "unknown"


class ArchitectureStyle(StrEnum):
    MVC = "mvc"
    LAYERED = "layered"
    CLEAN = "clean"
    HEXAGONAL = "hexagonal"
    MODULAR = "modular"
    COMPONENT_BASED = "component_based"
    MONOLITH = "monolith"
    MONOREPO = "monorepo"
    MICROSERVICES = "microservices"
    LIBRARY = "library"
    CLI = "cli"


class ToolCategory(StrEnum):
    PACKAGE_MANAGER = "package_manager"
    BUILD_TOOL = "build_tool"
    TEST_FRAMEWORK = "test_framework"
    LINTER = "linter"
    FORMATTER = "formatter"
    TYPE_CHECKER = "type_checker"
    CI = "ci"
    CONTAINER = "container"
    ORCHESTRATION = "orchestration"
    MONOREPO_TOOL = "monorepo_tool"


class ConfigCategory(StrEnum):
    PACKAGE = "package"
    FRAMEWORK = "framework"
    BUILD = "build"
    TEST = "test"
    LINT = "lint"
    FORMAT = "format"
    TYPE_CHECK = "type_check"
    CONTAINER = "container"
    CI = "ci"
    EDITOR = "editor"
    ENVIRONMENT = "environment"


class DependencyScope(StrEnum):
    RUNTIME = "runtime"
    DEVELOPMENT = "development"
    PEER = "peer"
    OPTIONAL = "optional"


class ModuleKind(StrEnum):
    PACKAGE = "package"
    NAMESPACE = "namespace"
    APP = "app"
    WORKSPACE_PACKAGE = "workspace_package"
    SOURCE_ROOT = "source_root"


class EntryPointKind(StrEnum):
    WEB = "web"
    CLI = "cli"
    FRONTEND = "frontend"
    SCRIPT = "script"
    CONTAINER = "container"


class CommandPurpose(StrEnum):
    INSTALL = "install"
    BUILD = "build"
    TEST = "test"
    RUN = "run"
    DEV = "dev"
    LINT = "lint"
    FORMAT = "format"
    TYPECHECK = "typecheck"


# -- Detected facts -----------------------------------------------------------------------------

Confidence = Field(ge=0.0, le=1.0, description="0 = guess, 1 = certain")


class Detection(_Model):
    name: str
    confidence: float = Confidence
    evidence: list[str] = Field(default_factory=list, description="What the detection is based on")


class ToolDetection(Detection):
    category: ToolCategory
    units: list[str] = Field(default_factory=list, description="Project units using the tool")


class LanguageUsage(_Model):
    name: str
    kind: LanguageKind
    files: int
    bytes: int
    share: float = Field(description="Share of the programming-language bytes; 0 for other kinds")


class Framework(Detection):
    category: FrameworkCategory
    language: str
    version: str | None = Field(default=None, description="Version constraint declared by the project")
    unit: str = Field(description="Project unit where the framework is used")


class ArchitectureMatch(Detection):
    style: ArchitectureStyle


class Service(_Model):
    name: str
    path: str | None = Field(default=None, description="Folder the service is built from")
    image: str | None = None
    source: str = Field(description="File declaring the service")


class Monorepo(_Model):
    tools: list[str] = Field(default_factory=list, description="Workspace tools, e.g. npm workspaces, Nx")
    packages: list[str] = Field(default_factory=list, description="Unit paths belonging to the monorepo")
    evidence: list[str] = Field(default_factory=list)


class Architecture(_Model):
    type: ProjectType
    styles: list[ArchitectureMatch] = Field(default_factory=list)
    monorepo: Monorepo | None = None
    services: list[Service] = Field(default_factory=list, description="Separately deployable services")
    layers: list[str] = Field(default_factory=list, description="Layer folders found, e.g. 'src/Domain'")


class ProjectUnit(_Model):
    """A sub-project: a folder with its own manifest (or the repository root)."""

    path: str
    name: str
    ecosystems: list[str] = Field(default_factory=list)
    manifests: list[str] = Field(default_factory=list)
    package_managers: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    frameworks: list[str] = Field(default_factory=list)
    primary_language: str | None = None


class Dependency(_Model):
    name: str
    constraint: str | None = None
    scope: DependencyScope
    ecosystem: str
    unit: str
    manifest: str


class InternalDependency(_Model):
    """A unit of the repository depending on another unit (monorepo packages)."""

    source: str
    target: str
    name: str


class Dependencies(_Model):
    external: list[Dependency] = Field(default_factory=list)
    internal: list[InternalDependency] = Field(default_factory=list)


class Module(_Model):
    name: str
    path: str
    kind: ModuleKind
    unit: str


class EntryPoint(_Model):
    path: str
    kind: EntryPointKind
    unit: str
    source: str = Field(description="Framework or ecosystem that defines this entry point")
    command: str | None = None
    evidence: list[str] = Field(default_factory=list)


class Command(_Model):
    purpose: CommandPurpose
    command: str
    unit: str
    source: str = Field(description="Where the command comes from, e.g. 'package.json scripts'")


class ConfigFile(_Model):
    path: str
    category: ConfigCategory
    tool: str | None = None


class EnvironmentFile(_Model):
    path: str
    template: bool = Field(description="A template (.env.example...): only these are read")
    variables: list[str] = Field(default_factory=list, description="Variable names, never values")


class CiPipeline(_Model):
    system: str
    path: str
    name: str | None = None


class DockerSetup(_Model):
    dockerfiles: list[str] = Field(default_factory=list)
    compose_files: list[str] = Field(default_factory=list)
    services: list[Service] = Field(default_factory=list)


class Configuration(_Model):
    files: list[ConfigFile] = Field(default_factory=list)
    environment: list[EnvironmentFile] = Field(default_factory=list)
    ci: list[CiPipeline] = Field(default_factory=list)
    docker: DockerSetup = Field(default_factory=DockerSetup)


class TestSetup(_Model):
    __test__: ClassVar[bool] = False  # not a pytest test class

    frameworks: list[ToolDetection] = Field(default_factory=list)
    directories: list[str] = Field(default_factory=list)
    file_patterns: list[str] = Field(default_factory=list, description="e.g. 'test_*.py', '*.spec.ts'")
    files: int = 0
    commands: list[Command] = Field(default_factory=list)


class BuildSystem(_Model):
    package_managers: list[ToolDetection] = Field(default_factory=list)
    build_tools: list[ToolDetection] = Field(default_factory=list)
    commands: list[Command] = Field(default_factory=list)


class Conventions(_Model):
    indent_style: str | None = None
    indent_size: int | None = None
    line_length: int | None = None
    naming: dict[str, str] = Field(
        default_factory=dict, description="Symbol kind -> observed style, e.g. {'function': 'snake_case'}"
    )
    linters: list[str] = Field(default_factory=list)
    formatters: list[str] = Field(default_factory=list)
    type_checkers: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)


class VersionControlInfo(_Model):
    system: str = "git"
    root: str
    branch: str | None = None
    head: str | None = None
    detached: bool = False


class ProjectFile(_Model):
    path: str
    size: int


class ProjectFiles(_Model):
    """Every scanned file of a project, for capabilities that read the whole project."""

    root: str
    files: list[ProjectFile]
    units: list[str]
    truncated: bool


class ScanStats(_Model):
    files: int
    directories: int
    bytes: int
    truncated: bool = Field(
        description="The file budget was reached: the model describes part of the project"
    )
    skipped_directories: list[str] = Field(
        default_factory=list, description="Vendored/generated folders not scanned (first 50)"
    )


class ProjectInfo(_Model):
    name: str
    root: str
    type: ProjectType
    primary_language: str | None = None
    description: str


class ProjectModel(_Model):
    """Everything the engine understood about one project."""

    schema_version: str = SCHEMA_VERSION
    project: ProjectInfo
    languages: list[LanguageUsage] = Field(default_factory=list)
    frameworks: list[Framework] = Field(default_factory=list)
    architecture: Architecture
    units: list[ProjectUnit] = Field(default_factory=list)
    modules: list[Module] = Field(default_factory=list)
    dependencies: Dependencies = Field(default_factory=Dependencies)
    entry_points: list[EntryPoint] = Field(default_factory=list)
    configuration: Configuration = Field(default_factory=Configuration)
    tests: TestSetup = Field(default_factory=TestSetup)
    build: BuildSystem = Field(default_factory=BuildSystem)
    conventions: Conventions = Field(default_factory=Conventions)
    vcs: VersionControlInfo | None = None
    scan: ScanStats
    warnings: list[str] = Field(default_factory=list)
    fingerprint: str


# -- Tool requests ------------------------------------------------------------------------------


class ProjectRequest(_Model):
    path: str = Field(
        default=".",
        description="Folder of (or inside) the project, relative to the workspace ('.' = workspace root).",
    )
    refresh: bool = Field(default=False, description="Ignore the cached analysis and analyze again.")


class DependencyRequest(ProjectRequest):
    include_dev: bool = Field(default=True, description="Include development dependencies.")
    unit: str | None = Field(default=None, description="Only this project unit (path), e.g. 'frontend'.")


# -- Tool reports (slices of the model) ---------------------------------------------------------


class UnitLanguages(_Model):
    path: str
    primary_language: str | None
    languages: list[str]


class LanguageReport(_Model):
    root: str
    primary_language: str | None
    languages: list[LanguageUsage]
    units: list[UnitLanguages]


class FrameworkReport(_Model):
    root: str
    project_type: ProjectType
    frameworks: list[Framework]


class ArchitectureReport(_Model):
    root: str
    architecture: Architecture
    units: list[ProjectUnit]
    modules: list[Module]


class DependencyReport(_Model):
    root: str
    package_managers: list[ToolDetection]
    dependencies: list[Dependency]
    internal: list[InternalDependency]
    total: int = Field(description="Dependencies matching the filters")


class EntryPointReport(_Model):
    root: str
    entry_points: list[EntryPoint]
    commands: list[Command]


class SummaryReport(_Model):
    root: str
    summary: str
    type: ProjectType
    primary_language: str | None
    frameworks: list[str]
    package_managers: list[str]
    test_frameworks: list[str]
    commands: list[Command]
