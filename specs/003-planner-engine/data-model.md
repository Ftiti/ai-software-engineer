# Data Model: Planner Engine

Immutable Pydantic models (`frozen=True, extra="forbid"`) in `app/planning/schemas.py` and
`app/planning/task.py`. Lists are ordered deterministically; no timestamps (NFR-001).

## Enumerations

| Enum | Values |
|---|---|
| `WorkKind` | `feature`, `bug_fix`, `refactoring`, `migration`, `documentation`, `testing`, `analysis`, `other` |
| `TaskKind` | `analyze`, `inspect`, `design`, `implement`, `fix`, `migrate`, `configure`, `test`, `verify`, `review`, `document`, `report` |
| `Complexity` | `low`, `medium`, `high`, `very_high` |
| `Level` | `low`, `medium`, `high` (risk likelihood and impact) |
| `PlanStatus` | `ready`, `needs_clarification`, `invalid` |
| `CapabilityName` | `filesystem`, `code_intelligence`, `terminal`, `git`, `project` (open set: any registered name) |

## Understanding

| Entity | Fields | Rules |
|---|---|---|
| `Question` | `id` (`Q1`…), `text`, `why`, `suggestions: list[str]`, `blocking: bool` | ids unique |
| `RequestAnalysis` | `request` (normalised text), `goal`, `kind: WorkKind`, `targets: list[str]`, `technologies: list[str]`, `versions: {from, to}`, `constraints`, `assumptions`, `questions: list[Question]`, `confidence` 0–1, `interpreter` (`llm` \| `rules`), `language` (of the request) | `goal` non-empty; `confidence < 0.6` ⇒ at least one question or warning |
| `PlanContext` | `available: bool`, `root`, `project_type`, `primary_language`, `languages`, `frameworks: [{name, version, unit}]`, `units`, `entry_points`, `commands: {purpose: [command]}`, `test_frameworks`, `conventions`, `fingerprint` | built only from the Project Model (read-only) |

## Planning

| Entity | Fields | Rules |
|---|---|---|
| `TaskDraft` | `key`, `title`, `description`, `kind`, `depends_on: list[key]`, `targets`, `capabilities`, `modifies`, `validation: list[str]`, `reason` | produced by strategies |
| `Estimate` | `complexity`, `min_minutes`, `max_minutes`, `confidence`, `reasons` | `min ≤ max` |
| `Task` | `id` (`T01`…), `key`, `title`, `description`, `kind`, `targets`, `capabilities`, `depends_on: list[id]`, `modifies`, `requires_approval`, `estimate`, `validation`, `reason` | `modifies ⇒ requires_approval` |
| `Dependency` | `task`, `depends_on`, `reason` (`declared` \| implied rule name) | both ids exist |
| `Stage` | `index`, `tasks: list[id]` | tasks of a stage only depend on earlier stages |
| `Risk` | `id` (`R1`…), `description`, `likelihood: Level`, `impact: Level`, `mitigation`, `tasks: list[id]` | |
| `Approval` | `task`, `action` (what will change) | one per modifying task |
| `ExecutionPlan` | `schema_version` (`"1.0"`), `plan_id`, `status`, `request`, `analysis`, `strategy`, `goal`, `context`, `required_capabilities`, `tasks` (scheduled order), `dependencies`, `stages`, `critical_path: list[id]`, `risks`, `approvals`, `validation_steps`, `expected_result`, `estimate`, `questions`, `assumptions`, `warnings` | ≤ `PLANNING_MAX_TASKS` tasks; `status=ready` ⇒ no blocking question and valid |
| `ValidationIssue` | `code`, `message`, `task: id \| None` | |
| `ValidationReport` | `valid`, `errors: list[ValidationIssue]`, `warnings: list[ValidationIssue]` | `valid ⇔ errors empty` |

## Errors (`exceptions.py`)

| Error | When |
|---|---|
| `PlanningError` | base; expected failure → readable tool error |
| `InvalidRequest` | empty, too short/meaningless, off-topic |
| `InterpretationError` | the interpreter could not produce a valid analysis (after fallback) |
| `DependencyError` | unknown dependency or cycle (names the cycle) |
| `PlanNotFound` | unknown `plan_id` |

## State machine (plan lifecycle)

`received → analyzing → (needs_clarification ⇄ answers) → planning → validating → ready | invalid`.
Later (Supervisor sprint): `ready → approved → executing → done | failed`.
