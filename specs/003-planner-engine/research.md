# Research: Planner Engine

Phase 0 of the plan. Each decision lists what was chosen, why, and what was rejected.

## R1. Where the Planner lives

- **Decision**: the planning core is a new top-level package `app/planning/` (the sprint's layout). Its
  tools are exposed by a thin capability `app/capabilities/planning/` (`tool.py`, `capability.py`,
  `context.py`, `prompts.py`, `__init__.py`), registered by the composition root. The empty placeholder
  `app/orchestration/planner.py` is removed.
- **Rationale**: the core must be reusable in-process by the future Supervisor (NFR-003) and must not know
  the Tool System (FR-019). Only capabilities register tools (constitution I/III).
- **Alternatives rejected**: the core inside `app/capabilities/planning/` (couples the Supervisor to a tool
  package); inside `app/orchestration/` (the graph would own domain logic).

## R2. Understanding the request: LLM first, rules as fallback (Q1)

- **Decision**: a `RequestInterpreter` port with two implementations, chained:
  - `LLMRequestInterpreter`: sends the request (+ answers to previous questions + a compact project
    summary) with a JSON-Schema prompt to the configured `LLMProvider` at **temperature 0**, parses the JSON
    and validates it with Pydantic (`RequestAnalysis`). One retry with the validation error fed back.
  - `RuleBasedInterpreter`: deterministic keywords (fix/bug/crash → bug fix, migrate/upgrade → migration,
    refactor/clean → refactoring, document/README → documentation, add/create/implement → feature),
    version and target extraction by patterns. Used when the LLM fails twice or is disabled; its analyses
    carry `confidence ≤ 0.5` and a warning.
  - Interpretations are cached per (request, answers, context fingerprint) for the life of the process.
- **Rationale**: the owner wants the LLM to understand the user and ask questions; schema validation plus
  the deterministic planning that follows give stable, testable plans (NFR-001).
- **Alternatives rejected**: rules only (owner's choice); free-text LLM plans (unvalidated, not
  deterministic, not explainable).

## R3. Questions vs assumptions (Q1)

- **Decision**: the interpreter returns `questions` (each with `blocking`, `why`, `suggestions`). Blocking
  questions make the plan status `needs_clarification` (tasks are still drafted but not validated as ready).
  The caller sends `answers: {question_id: answer}` to `create_plan`; answers are added to the interpreter
  input. Non-blocking gaps become `assumptions` listed in the plan. Suggestions are completed from the
  Project Model (e.g. detected frameworks).
- **Rationale**: "ask before guessing" without blocking on trivia.

## R4. Project context: read-only port (Q2)

- **Decision**: `ContextProvider` protocol in `app/planning/context.py` (`async context(path) -> PlanContext
  | None`). `PlanContext` is a planning-owned, compact view: project type, primary language, languages,
  frameworks (name, version, unit), units, entry points, commands by purpose, test frameworks, conventions,
  fingerprint. The adapter `ProjectContextProvider` (in `app/capabilities/planning/context.py`) builds it from
  `ProjectService.model()` (cached, read-only). No Tool Manager call (FR-019).
- **Rationale**: plans name the real framework, units and commands (US4) while the core stays independent
  from the project capability (NFR-003).

## R5. Strategies (`strategy/`)

- **Decision**: `PlanningStrategy` (abstract) declares `name`, `kinds` (kinds of work it handles) and
  builds `TaskDraft`s, risks, validation steps and the expected result from (analysis, context). Built-in:
  - `feature.py` — analyze project → inspect affected areas → design → implement → tests → run tests →
    document → review → report;
  - `bug_fix.py` — analyze → reproduce → locate → root cause → failing test → fix → regression tests →
    verify → report;
  - `refactoring.py` — analyze → baseline tests → map dependencies → refactor in steps → tests → review;
  - `migration.py` — analyze → inventory dependencies → breaking changes → baseline tests → prepare →
    upgrade dependencies → adapt code/config → tests → report;
  - `documentation.py` — analyze → inventory existing docs → outline → write → review;
  - `software_engineering.py` — general default (analyze → design → implement → verify → report) for
    testing, analysis and other kinds.
  `StrategyRegistry` selects the strategy registered for the analysis' kind of work, else the default.
  Inspection targets come from the context ("framework routes and models", unit paths, entry points), never
  from a hard-coded framework (NFR-005).
- **Deviation**: `migration.py` and `documentation.py` are added to the sprint's file list (the sprint lists
  them as required strategies but not as files); see Complexity Tracking.

## R6. Tasks, graph, dependencies, scheduling

- **Decision**:
  - `task.py`: `TaskKind`, `TaskDraft` (strategy output: key, title, kind, depends_on keys, targets,
    capabilities, modifies, validation, reason) and `Task` (final, with id `T01`…, estimate, approval).
  - `dependency_resolver.py`: resolves declared keys to ids, adds **implied** edges from kind rules
    (`implement`/`migrate`/`configure` after the last `design`/`analyze`/`inspect`; `test` after the last
    modifying task before it; `review` after tests; `report` last), removes redundant (transitive) edges,
    rejects unknown references and cycles (`DependencyError` naming the cycle).
  - `task_graph.py`: `TaskGraph` (DAG: nodes, edges, predecessors, successors, cycle detection, transitive
    reduction).
  - `scheduler.py`: Kahn topological order with deterministic tie-break (strategy order), stages (tasks
    whose dependencies are all in earlier stages), critical path by estimated duration.
- **Rationale**: classic, explainable, testable algorithms; edges carry their reason (NFR-004).

## R7. Estimation

- **Decision**: `estimator.py` uses a table of base effort per task kind (minutes range) × scope factor
  (number of targets; project size and number of units from the context) → per-task `Estimate`
  (complexity low/medium/high/very_high, duration range, confidence). Plan estimate: sum along the critical
  path for duration, max/aggregate for complexity, confidence = interpreter confidence × context factor
  (1.0 with project context, 0.7 without). Every estimate lists its reasons.
- **Rationale**: deterministic and explainable; the sprint asks for complexity, duration, confidence and
  capabilities.

## R8. Approvals (Q2)

- **Decision**: a task with `modifies=True` (kinds implement, migrate, configure, document, fix, and test
  when it writes tests) gets `requires_approval=True`; the plan lists `approvals` (task ids + what will
  change). The validator rejects a modifying task without approval. Execution and the approval dialogue are
  the Supervisor's job.

## R9. Validation

- **Decision**: `validator.py` returns a `ValidationReport` (errors, warnings): non-empty tasks, unique ids,
  known dependencies, acyclic graph, modifying ⇒ approval, every modifying task followed by a verification
  task, required capabilities ⊆ available capabilities (injected `CapabilityCatalog`), at most 60 tasks,
  status consistent with questions. It validates any plan, including one edited by hand.

## R10. Plan identity and storage

- **Decision**: `plan_id` = first 12 hex digits of SHA-256 over the canonical JSON of (analysis, context
  fingerprint, strategy, schema version) — same input, same id (NFR-001). The planning capability keeps the
  last `PLANNING_PLAN_STORE_SIZE` plans in memory so `explain_plan` / `validate_plan` accept a `plan_id`
  (or a full plan).

## R11. Capabilities known by name

- **Decision**: `CapabilityName` constants (`filesystem`, `code_intelligence`, `terminal`, `git`, `project`)
  and an injected `CapabilityCatalog` (the names actually registered, built by the composition root from
  `build_capabilities`). The core never imports a capability (FR-010, NFR-003).

## R12. Tools and settings

- **Decision**: tools `create_plan` (request, path, answers), `analyze_request` (request, path),
  `estimate_complexity` (request, path), `validate_plan` (plan_id | plan), `explain_plan` (plan_id | plan).
  Settings: `PLANNING_USE_LLM` (true), `PLANNING_MAX_REQUEST_CHARS` (4000), `PLANNING_LLM_RETRIES` (1),
  `PLANNING_LLM_TIMEOUT` (45 s, must stay below `TOOL_TIMEOUT`; added after the real-LLM check, see
  graphify/validation.md), `PLANNING_PLAN_STORE_SIZE` (32), `PLANNING_MAX_TASKS` (60).
- **Rationale**: same patterns as previous capabilities; `PLANNING_` added to the test isolation prefixes.
