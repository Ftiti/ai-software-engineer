# Tool Contracts: Project Understanding Engine

Every tool is registered by the `project` capability, is read-only, and accepts:

| Field | Type | Default | Description |
|---|---|---|---|
| `path` | string | `"."` | Folder of (or inside) the project, relative to the workspace. The engine climbs to the project root (FR-002). |
| `refresh` | boolean | `false` | Ignore the cached analysis and analyze again. |

Errors are returned as `ToolResult` errors with a readable message (ERR-001), e.g.
`"'missing' is not a project folder: 'missing' does not exist"`.

| Tool | Returns | Content |
|---|---|---|
| `analyze_project` | `ProjectModel` | the complete model (data-model.md) |
| `detect_language` | `LanguageReport` | `root`, `primary_language`, `languages`, `units: [{path, primary_language, languages}]` |
| `detect_framework` | `FrameworkReport` | `root`, `project_type`, `frameworks` (with version, unit, confidence, evidence) |
| `detect_architecture` | `ArchitectureReport` | `root`, `architecture` (type, styles, monorepo, services, layers), `units` (path, name, frameworks), `modules` |
| `detect_dependencies` | `DependencyReport` | `root`, `package_managers`, `dependencies` (external), `internal`, `total`; `include_dev` (bool, default `true`) and `unit` (optional unit path) filter the list |
| `detect_entrypoints` | `EntryPointReport` | `root`, `entry_points`, `commands` (install/build/test/run/dev/lint...) |
| `summarize_project` | `SummaryReport` | `root`, `summary` (≤ 400 words), `type`, `primary_language`, `frameworks`, `package_managers`, `test_frameworks`, `commands` |

The renamed Code Intelligence tool:

| Old name | New name | Change |
|---|---|---|
| `analyze_project` (code intelligence) | `analyze_code` | name and description only; same input/output |

## In-process contract (future agents)

```python
service: ProjectService  # built by the composition root
model: ProjectModel = await service.model(".")  # cached, fingerprint-checked
model.schema_version == "1.0"
```

Planner, Supervisor, Architect, Coder, Tester and Reviewer agents (or their nodes) receive the
`ProjectModel` through the service or through `analyze_project`; no new architecture is needed.
