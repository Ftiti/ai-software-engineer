# Data Model: Architect Agent

Pydantic models (`frozen=True, extra="forbid"`) in `app/agents/architect/schemas.py`; the new tool's models
in `app/capabilities/code_intelligence/schemas.py`; documents in `app/capabilities/documents/schemas.py`.

## New tool: `dependency_graph` (Code Intelligence)

| Entity | Fields |
|---|---|
| `DependencyGraphRequest` | `path` (default `.`), `max_modules` (default 2000) |
| `GraphNode` | `module`, `path`, `language`, `lines`, `classes`, `functions`, `long_functions` (> 60 lines), `class_names: list[str]` (≤ 30) |
| `GraphEdge` | `source`, `target` (internal modules), `imports: int` |
| `DependencyGraph` | `path`, `nodes`, `edges`, `external: dict[str, int]` (top-level package → importing modules), `languages: dict[str, int]`, `truncated: bool` |

## Facts (`schemas.py`)

| Entity | Fields |
|---|---|
| `ArchitectureFacts` | `project` (`ProjectFacts`), `graph` (`GraphFacts` or None), `knowledge: list[Passage]`, `previous_decisions: list[str]`, `coverage: list[CoverageNote]`, `tool_calls: int` |
| `ProjectFacts` | `name`, `type`, `styles`, `layers`, `units`, `languages: dict[str, float]` (share), `frameworks`, `modules` (boundaries), `entry_points`, `config_files`, `test_frameworks`, `test_paths`, `build_commands`, `test_commands`, `conventions`, `external_dependencies: int`, `services` |
| `GraphFacts` | `nodes`, `edges`, `external`, `truncated` (as received) |
| `Passage` | `citation`, `text` (≤ 600 chars) |
| `CoverageNote` | `area` (e.g. `dependencies`), `available: bool`, `reason` |

## Analysis

| Entity | Fields |
|---|---|
| `ComponentMetrics` | `name`, `modules`, `lines`, `fan_in`, `fan_out`, `instability` |
| `ModuleMetrics` | `module`, `path`, `component`, `lines`, `symbols`, `fan_in`, `fan_out` |
| `Cycle` | `level` (`module` \| `component`), `members: list[str]` |
| `DependencyAnalysis` | `components: list[ComponentMetrics]`, `component_edges: list[(source, target, count)]`, `cycles`, `hubs: list[str]`, `public_api: list[ApiModule]`, `external: dict[str, int]`, `modules: list[ModuleMetrics]` |
| `ApiModule` | `module`, `component`, `used_by_components: int`, `classes: list[str]` |
| `Impact` | `seeds: list[str]`, `modules: list[str]` (seeds + dependents), `components: list[str]`, `dependents: dict[str, list[str]]`, `lines: int`, `sources: list[str]` (why each seed) |
| `Smell` | `kind` (`cyclic_dependency` \| `god_module` \| `hub_module` \| `unstable_dependency` \| `long_functions` \| `missing_tests` \| `configuration_sprawl`), `severity` (`low` \| `medium` \| `high`), `location`, `evidence: list[str]`, `suggestion` |
| `Pattern` | `name`, `where: list[str]`, `evidence` |

## Design

| Entity | Fields |
|---|---|
| `ComplexityEstimate` | `level` (`low` \| `medium` \| `high` \| `very_high`), `min_hours`, `max_hours`, `confidence` (0–1), `reasons: list[str]` |
| `Step` | `order`, `title`, `components: list[str]`, `details` |
| `Risk` | `description`, `likelihood`, `impact` (`low` \| `medium` \| `high`), `mitigation` |
| `Strategy` | `sequence: list[Step]`, `migration: list[Step]` (may be empty, with `migration_needed: bool`), `rollback: list[str]`, `risks: list[Risk]`, `acceptance_criteria: list[str]` |
| `TechnicalDesign` | `proposal` (Markdown), `decisions: list[str]`, `alternatives: list[str]`, `method` (`llm` \| `template`), `warnings` |
| `ArchitectureReport` | `title`, `objective`, `task_id`, `facts` (summary), `analysis`, `smells`, `patterns`, `impact` (None for a bare analysis), `estimate`, `strategy`, `design`, `coverage`, `document: str \| None` (saved path), `remembered: int`, `markdown` |

## Documents capability

| Entity | Fields |
|---|---|
| `SaveDocumentRequest` | `kind` (`architecture` \| `design` \| `report` \| `note`), `title` (1..120), `content` (≤ `DOCUMENTS_MAX_BYTES`), `path` (project, default `.`) |
| `SavedDocument` | `location` (absolute path), `kind`, `title`, `bytes`, `redacted: int` |
| `ListDocumentsRequest` | `kind`, `path`, `limit` |
| `DocumentInfo` | `location`, `kind`, `title`, `created_at`, `bytes` |

## Errors (`architect/exceptions.py`)

`ArchitectError` (base) · `AnalysisUnavailable` (no fact at all could be gathered).
