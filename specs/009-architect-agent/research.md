# Research: Architect Agent

Each decision: **Decision**, **Rationale**, **Alternatives considered**.

## R1. A deterministic pipeline, the LLM only for the proposal (Q1)

- **Decision**: `ArchitectAgent` runs one pipeline per task:

  ```
  analyzer (gather facts with read-only tools)
    ─► dependency_analyzer (graph, components, cycles, fan-in/out, impact)
    ─► smell_detector (smells + patterns)
    ─► estimator (complexity)
    ─► strategist (sequence, migration, rollback, risks, acceptance criteria)
    ─► designer (LLM proposal from the facts, template fallback)
    ─► reporter (Markdown report, save it, remember decisions and risks)
  ```

  Every step except the designer is pure and deterministic.
- **Rationale**:
  - the Sprint 14 run showed an 8B model on CPU taking minutes per tool decision;
  - the facts do not need a model, and must be identical run after run (SC-004);
  - the LLM adds value where judgement is needed: the proposal and the decisions.
- **Alternatives**:
  - an LLM tool loop for everything (Q1 B), rejected because it is slow and not reproducible;
  - rules only (Q1 C), rejected because it gives no design proposal.

## R2. Facts come only through tools (constitution III)

- **Decision**: the analyzer calls, through the task's `ToolInvoker`:

  | Tool | Capability | Gives |
  |---|---|---|
  | `analyze_project` | project | structure, units, languages, frameworks, style, layers, modules, dependencies, entry points, commands, configuration, tests, conventions |
  | `dependency_graph` (**new**, read-only) | code_intelligence | project-wide module graph: nodes (module, path, language, lines, classes, functions, long functions, class names) and internal edges, external imports, truncated flag |
  | `retrieve_context` | knowledge | passages relevant to the task (cited) |
  | `recall` | memory | earlier decisions about the project |

  Each call is optional. An unavailable tool or an error becomes a coverage note, never a failure. At most
  6 calls per task.
- **Why a new tool**: `module_dependencies` works per file, so 300 modules would mean 300 calls, which hit
  the rate limit and are slow. `dependency_graph` reads the existing Code Intelligence index once; no
  parsing is duplicated.
- **Alternatives**:
  - importing the capabilities' services, rejected because it violates constitution III and couples the
    agent to capabilities;
  - one call per file, rejected because it is too slow and hits the rate limits.

## R3. The Supervisor equips tasks with their agent's capabilities

- **Decision**: during plan review, when the agent of a task is decided, the task's capabilities become
  the union of the task's and the agent's (read-only rules unchanged).
  - **Why**: a `design` task has no capability in the Planner, and an `analyze` task has no
    `code_intelligence`. The Architect needs its own tools to work. This is generic and benefits every
    agent.
  - **Safety**: capabilities only select which tools are *offered*. A task that does not modify the
    project still gets only read-only tools (Runtime and `AgentToolbox`).
- **Rationale**: one small change in the Supervisor's `review_plan`; the Runtime and the Planner do not
  change.

## R4. Dependency analysis (`dependency_analyzer.py`)

- **Components**: modules are grouped by package prefix:
  - the first two segments for an application package (`app.runtime`, `app.capabilities`);
  - three under a known container segment (`app.capabilities.git`): configurable depth, adaptive to the
    tree.
- **Edges**: module → module (internal imports), aggregated to component → component, with counts.
- **Cycles**: strongly connected components (Tarjan, iterative) at both module and component level;
  every cycle is listed with its members.
- **Metrics**: per component and per module: fan-in (Ca), fan-out (Ce), instability `Ce / (Ca + Ce)`, lines,
  symbols.
- **Public API**: the modules with the highest fan-in from *other* components, with their class names.
- **Impact**: seed modules are found from three sources, then extended with the modules that import them directly (capped) and
  grouped by component. A real run on this repository showed that going one level further reaches the
  composition root, and through it almost every module.

  | Source | Rule |
  |---|---|
  | task targets and paths in the description | exact path or module match |
  | knowledge citations | the file paths |
  | words of the task | module names containing them |

## R5. Smells and patterns (`smell_detector.py`)

| Smell | Rule | Severity | Suggestion |
|---|---|---|---|
| cyclic dependency | an SCC of ≥ 2 modules or components | high | break the cycle by extracting the shared part, or invert one dependency through an interface |
| god module | lines ≥ `ARCHITECT_GOD_MODULE_LINES` (800) or classes + functions ≥ `ARCHITECT_GOD_MODULE_SYMBOLS` (40) | medium | split by responsibility |
| hub module | fan-in ≥ `ARCHITECT_HUB_FAN` (10) **and** fan-out ≥ the same threshold / 2 | medium | stabilise its interface; depend on abstractions |
| unstable dependency | a stable component (I < 0.3) depending on an unstable one (I > 0.7) | low | invert the dependency |
| long functions | ≥ 3 functions over 60 lines in a module | low | extract functions |
| missing tests | no test framework detected, or no test files for a unit | high (no tests) / medium (unit) | add tests before changing that area |
| configuration sprawl | ≥ 15 configuration files at the root of a unit | low | consolidate |

Every smell carries its evidence (members, numbers, paths). It is never inferred without data (SC-001).

**Patterns**: class-name and module-name evidence for:

- Factory, Registry, Adapter, Strategy, Repository, Service, Facade (Engine, Manager), Observer (Event, Bus,
  Subscriber), Middleware, Command, Builder;
- the architecture styles reported by the Project Model (layered, MVC, hexagonal…).

Each pattern is reported with where it was found.

## R6. Estimate (`estimator.py`)

- **Score** from the impact:
  - impacted modules;
  - lines in them;
  - components crossed;
  - cycles touched;
  - smells in the impacted area;
  - whether tests exist;
  - migration involved.
- **Levels**: low, medium, high, very_high, each with an effort range in hours. Confidence goes down when
  coverage is partial.
- Each contribution becomes a reason ("touches 3 components (+2)").
- The Planner's own estimate (task kinds) stays the Planner's; this one is code-based and complements it.

## R7. Strategy (`strategist.py`)

- **Sequence**: preparation (tests around the impacted area if missing), then impacted components in
  dependency order (dependencies first: a topological order of the component subgraph, cycles grouped), then
  verification and documentation.
- **Migration**: only for migrate tasks, or when public API modules are impacted. Expand → migrate callers
  (listed from the reverse dependencies) → contract, behind a compatibility layer.
- **Rollback**: always present.
  - small, separate commits per step, revertible with git;
  - configuration changes are kept reversible;
  - for migrations, keep the old path until the contract step;
  - when a data or schema change is involved, a backup step.
- **Risks**: from smells in the impacted area, cycles touched, missing tests, high fan-in modules changed
  (blast radius), and partial coverage. Each risk has a likelihood, an impact and a mitigation.
- **Acceptance criteria**:
  - the task's own validation steps;
  - the project's test command passes (from the Project Model);
  - no new dependency cycle;
  - the public API is unchanged or migrated callers are listed;
  - the documentation is updated when the API changes.

## R8. Designer (`designer.py`)

- **Decision**: the LLM receives a compact JSON of the facts and the strategy skeleton. It answers in JSON
  (`proposal`, `decisions[]`, `alternatives[]`) within `ARCHITECT_LLM_TIMEOUT` (default 90 s).
  - Invalid JSON is tolerated: the text is taken as the proposal.
  - A failure or a timeout gives the template proposal, built from the strategy, with a warning.
  - The LLM never changes facts, sequence, risks, estimate or criteria: those stay deterministic.
- **Rationale**: the facts can be audited, and the wording benefits from the model.

## R9. Documents: a new `documents` capability (Q2, amendment 1.5.0)

- **Decision**: `app/capabilities/documents/` exposes two tools, both `read_only = True` because they
  never touch the project:
  - `save_document(kind, title, content)`;
  - `list_documents(kind?)`.

  The writing goes through `app/providers/documents/` (OS isolation), in
  `DOCUMENTS_DIR/<project-id>/<YYYYMMDD-HHMMSS>-<kind>-<slug>.md`. The folder is `0700` and the files `0600`.
  Content is limited to `DOCUMENTS_MAX_BYTES` (1 MB). Secrets are redacted with the Memory Engine's
  `Redactor`, reused.
- **Amendment 1.4.0 → 1.5.0**: principle II adds "`providers/documents/` for documents the platform writes
  outside the project".
- **Rationale**: the agent acts through tools (constitution III), the file write stays in a provider
  (constitution II), and the Coder and later agents can find documents again with `list_documents`.

## R10. Memory

- **Decision**: the Architect remembers through the existing `remember` tool (project memory):
  - up to 5 decisions (kind `decision`, subject = the component);
  - the high risks (kind `fact`, tag `risk`).

  It recalls earlier decisions with `recall` before designing, and lists them in the report as
  "previous decisions". Both depend on `ARCHITECT_REMEMBER`.

## R11. Integration with the Sprint 14 agents

- `AgentProfile` stays the same. A package may now declare `build_agent(ctx: AgentBuildContext) ->
  SpecialistAgent`; without one, the generic `ToolLoopSpecialist` is used. `AgentBuildContext` holds the
  profile, the prompt, the LLM and the settings.
- The Architect's profile:
  - capabilities: `project`, `code_intelligence`, `knowledge`, `memory`, `documents`, `filesystem`;
  - handles: `analyze`, `inspect`, `design`;
  - may not modify.

## R12. Settings

`ARCHITECT_LLM_TIMEOUT` (90), `ARCHITECT_MAX_MODULES` (2000), `ARCHITECT_GOD_MODULE_LINES` (800),
`ARCHITECT_GOD_MODULE_SYMBOLS` (40), `ARCHITECT_HUB_FAN` (10), `ARCHITECT_REMEMBER` (true),
`DOCUMENTS_DIR` (`~/.local/share/ai-software-engineer/reports`), `DOCUMENTS_MAX_BYTES` (1048576).
