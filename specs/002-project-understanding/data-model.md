# Data Model: Project Understanding Engine

All public models are immutable Pydantic models (`frozen=True, extra="forbid"`) in
`capabilities/project/schemas.py`. Paths are relative to the **workspace root**, use `/`, and `.` is the
workspace root. Lists are sorted deterministically (NFR-007). Confidence is a float in `[0, 1]`, rounded
to 2 decimals.

## Enumerations

| Enum | Values |
|---|---|
| `LanguageKind` | `programming`, `markup`, `stylesheet`, `data`, `documentation` |
| `FrameworkCategory` | `backend`, `frontend`, `fullstack` |
| `ProjectType` | `backend`, `frontend`, `fullstack`, `library`, `cli`, `monorepo`, `microservices`, `unknown` |
| `ArchitectureStyle` | `mvc`, `layered`, `clean`, `hexagonal`, `modular`, `component_based`, `monolith`, `monorepo`, `microservices`, `library`, `cli` |
| `ToolCategory` | `package_manager`, `build_tool`, `test_framework`, `linter`, `formatter`, `type_checker`, `ci`, `container`, `orchestration`, `monorepo_tool` |
| `ConfigCategory` | `package`, `framework`, `build`, `test`, `lint`, `format`, `type_check`, `container`, `ci`, `editor`, `environment` |
| `DependencyScope` | `runtime`, `development`, `peer`, `optional` |
| `ModuleKind` | `package`, `namespace`, `app`, `workspace_package`, `source_root` |
| `EntryPointKind` | `web`, `cli`, `frontend`, `script`, `container` |
| `CommandPurpose` | `install`, `build`, `test`, `run`, `dev`, `lint`, `format`, `typecheck` |

## Project Model (`ProjectModel`)

| Field | Type | Notes |
|---|---|---|
| `schema_version` | `str` = `"1.0"` | bumped on breaking change (NFR-006) |
| `project` | `ProjectInfo` | |
| `languages` | `list[LanguageUsage]` | primary first, then by bytes |
| `frameworks` | `list[Framework]` | confidence ≥ 0.5 only |
| `architecture` | `Architecture` | |
| `units` | `list[ProjectUnit]` | root unit first |
| `modules` | `list[Module]` | |
| `dependencies` | `Dependencies` | |
| `entry_points` | `list[EntryPoint]` | |
| `configuration` | `Configuration` | |
| `tests` | `TestSetup` | |
| `build` | `BuildSystem` | |
| `conventions` | `Conventions` | |
| `vcs` | `VersionControlInfo \| None` | fresh on every request, not cached (R9) |
| `scan` | `ScanStats` | |
| `warnings` | `list[str]` | ERR-002: malformed files, failing detectors, partial scan |
| `fingerprint` | `str` | SHA-256 of the scan and key files (R9) |

| Entity | Fields |
|---|---|
| `ProjectInfo` | `name` (root manifest name, else folder name), `root`, `type: ProjectType`, `primary_language: str \| None`, `description` (one sentence) |
| `Detection` | `name`, `confidence`, `evidence: list[str]` (shared shape) |
| `ToolDetection(Detection)` | `category: ToolCategory`, `units: list[str]` |
| `LanguageUsage` | `name`, `kind: LanguageKind`, `files`, `bytes`, `share` (bytes / programming bytes; 0 for non-programming kinds) |
| `Framework(Detection)` | `category`, `language`, `version: str \| None` (declared constraint), `unit` |
| `ArchitectureMatch(Detection)` | `style: ArchitectureStyle` (`name` = style value) |
| `Architecture` | `type: ProjectType`, `styles: list[ArchitectureMatch]`, `monorepo: Monorepo \| None`, `services: list[Service]`, `layers: list[str]` (layer folders found) |
| `Monorepo` | `tools: list[str]`, `packages: list[str]` (unit paths), `evidence: list[str]` |
| `Service` | `name`, `path \| None` (build context), `image \| None`, `source` (compose file / Dockerfile) |
| `ProjectUnit` | `path`, `name`, `ecosystems`, `manifests`, `package_managers`, `languages`, `frameworks`, `primary_language` |
| `Dependency` | `name`, `constraint \| None`, `scope`, `ecosystem`, `unit`, `manifest` |
| `InternalDependency` | `source` (unit path), `target` (unit path), `name` (package name) |
| `Dependencies` | `external: list[Dependency]`, `internal: list[InternalDependency]` |
| `Module` | `name`, `path`, `kind: ModuleKind`, `unit` |
| `EntryPoint` | `path`, `kind`, `unit`, `source` (framework or ecosystem name), `command \| None`, `evidence` |
| `Command` | `purpose`, `command`, `unit`, `source` |
| `ConfigFile` | `path`, `category`, `tool \| None` |
| `EnvironmentFile` | `path`, `template: bool`, `variables: list[str]` (names only; empty unless template) |
| `CiPipeline` | `system`, `path`, `name \| None` |
| `DockerSetup` | `dockerfiles`, `compose_files`, `services: list[Service]` |
| `Configuration` | `files: list[ConfigFile]`, `environment: list[EnvironmentFile]`, `ci: list[CiPipeline]`, `docker: DockerSetup` |
| `TestSetup` | `frameworks: list[ToolDetection]`, `directories`, `file_patterns`, `files: int`, `commands: list[Command]` |
| `BuildSystem` | `package_managers`, `build_tools: list[ToolDetection]`, `commands: list[Command]` |
| `Conventions` | `indent_style \| None`, `indent_size \| None`, `line_length \| None`, `naming: dict[str, str]` (symbol kind → style), `linters`, `formatters`, `type_checkers`, `evidence` |
| `VersionControlInfo` | `system` = `"git"`, `root`, `branch \| None`, `head \| None`, `detached` |
| `ScanStats` | `files`, `directories`, `bytes`, `truncated`, `skipped_directories` (first 50) |

## Internal pipeline values (not exposed to the LLM)

| Entity | Module | Fields |
|---|---|---|
| `ScanPolicy` | scanner | `max_files`, `ignored_patterns`, `max_key_file_bytes` |
| `ScannedFile` | scanner | `path`, `size` |
| `ProjectScan` | scanner | `root`, `files`, `directories`, `skipped`, `truncated` |
| `FileReader` | scanner | reads key files once (`text/json/toml/yaml`), records digests + warnings |
| `ProjectIndex` | indexer | lookups: `exists`, `named(basename)`, `glob(pattern)`, `under(dir)`, `unit_of(path)`, `files_of(unit)`, `directories` |
| `Manifest` | ecosystems/base | `path`, `unit`, `ecosystem`, `name`, `dependencies`, `scripts`, `workspaces`, `declared_entry_points`, `modules`, `package_manager`, `extras` (ecosystem-specific facts, e.g. `requires_python`) |
| `UnitContext` | indexer | one unit: `path`, `manifests`, `index`, `reader`, `code: CodeFacts`; helpers `has_dependency(ecosystem, name)`, `dependency(...)`, `exists(relative)` |
| `ProjectContext` | indexer | `scan`, `index`, `reader`, `units: list[UnitContext]`, `code: CodeFacts`, `warnings` |
| `CodeFacts` / `SourceFile` | integrations | `files: list[SourceFile(path, language, module, imports: list[str], symbols: list[(kind, name)])]`, `truncated` |

## Validation rules

- `path` arguments: validated by `PathValidator` (inside the workspace, not secret, existing directory)
  → `ProjectNotFound`/`InvalidProject` (wrapping the filesystem error message).
- Key files larger than `PROJECT_MAX_KEY_FILE_BYTES`, binary, or not UTF-8 → skipped with a warning.
- Environment file is a *template* when its name matches `.env.example`, `.env.dist`, `.env.sample`,
  `.env.template`, `*.env.example`; only templates are read, only `NAME=` keys are kept (SEC-002).
- A framework is kept when its confidence ≥ 0.5; an architecture style when ≥ 0.5.
- `share` sums to 1.0 (± rounding) over programming languages.

## Errors (`exceptions.py`)

| Error | When |
|---|---|
| `ProjectError` | base, always an expected failure → `ToolResult` error |
| `InvalidProject` | path is not an existing directory of the workspace (missing, file, outside, secret) |

Everything else that goes wrong *inside* a project becomes a `warnings` entry (ERR-002).

## State

The only state is the cache: `(root) → (fingerprint, ProjectModel)`, LRU-bounded. An entry is valid while
the fingerprint of a fresh scan matches. No other transitions.
