# Feature Specification: Project Understanding Engine

**Feature Branch**: `002-project-understanding` (work happens on `main`; the spec directory name is independent)

**Created**: 2026-11-30

**Status**: Approved (2026-11-30)

**Input**: User description: "Sprint 8 — Project Understanding Engine. Implement an engine able to understand
an entire software project — not only inspect files — and produce a structured Project Model that every
future agent (Planner, Supervisor, Architect, Coder, Tester, Reviewer) can reuse. It must detect programming
languages, frameworks, architecture style, package managers, build tools, test frameworks, project root,
monorepos, microservices, Docker usage, CI/CD, environment files, coding conventions, entry points,
configuration and dependencies. It must correctly identify Laravel, Symfony, FastAPI, Django, Flask, React,
Next.js, Vue, Angular, Express and NestJS, and allow adding frameworks later. Tools: analyze_project,
detect_framework, detect_language, detect_architecture, detect_dependencies, detect_entrypoints,
summarize_project. Reuse the existing Filesystem, Code Intelligence and Git capabilities; no duplicated
logic. Non-functional: scalable, extensible, cacheable, reusable, language-independent."

## User Scenarios & Testing *(mandatory)*

The "user" is an agent (today the single agent, later the Planner, Supervisor, Architect, Coder, Tester and
Reviewer agents) working for the developer who runs it. It calls the engine through tools; in-process
components may also read the Project Model directly.

### User Story 1 - Understand an unfamiliar project in one call (Priority: P1)

An agent opens a repository it has never seen. With a single request it learns what the project is: its
type (backend, frontend, full-stack, library, monorepo...), languages, frameworks, package managers, build
tools, test frameworks, entry points, configuration, Docker and CI usage, and the commands to install,
build, test and run it.

**Why this priority**: every later agent decision (plan, code, test, review) depends on this picture; it is
read-only, so it delivers value with no risk.

**Independent Test**: run the analysis on sample projects of each supported framework and check every part
of the resulting model against what the sample contains.

**Acceptance Scenarios**:

1. **Given** a Laravel project, **When** the agent analyzes the project, **Then** the model reports PHP as
   the primary language, Laravel (with its version constraint) as framework, Composer as package manager,
   PHPUnit as test framework, `artisan` and `public/index.php` as entry points, and an MVC architecture.
2. **Given** a FastAPI project, **When** analyzed, **Then** the model reports Python, FastAPI, the package
   manager declared by the project (pip, Poetry, uv, Pipenv or PDM), pytest, and the source file that creates
   the application as entry point.
3. **Given** a React project built with Vite, **When** analyzed, **Then** the model reports
   JavaScript/TypeScript, React, the Node package manager in use (npm, Yarn, pnpm or Bun, from its lock
   file), Vite as build tool, the configured test runner, and `src/main.*` as entry point.
4. **Given** any analyzed project, **Then** every detection carries a confidence and the evidence (files,
   dependencies, settings) it is based on, so an agent can judge and cite it.
5. **Given** a project with scripts (npm scripts, Composer scripts, Makefile targets...), **Then** the model
   lists the commands to install, build, test, run and lint it when they can be deduced.

---

### User Story 2 - Ask one precise question (Priority: P1)

An agent that only needs one fact asks for it directly: the frameworks, the languages, the architecture, the
dependencies or the entry points, or a short summary that fits in its context.

**Why this priority**: focused answers keep the agent's context small; together with Story 1 it is the
minimum useful engine.

**Independent Test**: call each focused tool on a sample project and check it returns only its part of the
model, consistent with the full analysis.

**Acceptance Scenarios**:

1. **Given** a Django project, **When** the agent asks which framework it uses, **Then** it receives Django
   with its evidence (dependency, `manage.py`, settings module), and nothing unrelated.
2. **Given** a project, **When** the agent asks for its languages, **Then** it receives each language with
   its number of files and share of the code, the primary language first.
3. **Given** a project, **When** the agent asks for its dependencies, **Then** it receives the declared
   dependencies of each package manifest (name, version constraint, runtime or development, ecosystem) and,
   in a monorepo, which internal packages depend on which.
4. **Given** a project, **When** the agent asks for a summary, **Then** it receives a short, human-readable
   description (a few hundred words at most) plus the key facts.
5. **Given** a focused question asked after a full analysis of an unchanged project, **Then** the answer
   comes from the stored analysis instead of re-analyzing.

---

### User Story 3 - Understand multi-project repositories (Priority: P2)

An agent works in a repository that holds several projects: a monorepo (workspaces), a backend plus a
frontend, or several services deployed separately.

**Why this priority**: modern repositories are often mixed; without this the model would blend unrelated
parts. It builds on Story 1.

**Independent Test**: analyze a repository with a Laravel backend and a React frontend in sub-folders, and a
Node workspace monorepo with three packages, and check each part is reported separately.

**Acceptance Scenarios**:

1. **Given** a repository with `backend/` (Symfony) and `frontend/` (Vue), **When** analyzed, **Then** the
   model lists two project units, each with its own path, languages, frameworks, package manager,
   dependencies and entry points, and the project type is full-stack.
2. **Given** a Node repository declaring workspaces (or pnpm, Lerna, Nx, Turborepo...), **When** analyzed,
   **Then** the model reports a monorepo, the workspace tool, every workspace package as a unit, and the
   dependencies between those packages.
3. **Given** a repository whose compose file builds three services from three folders, each with its own
   Dockerfile, **When** analyzed, **Then** the model reports a microservices architecture and lists the
   services with their folders.
4. **Given** a path inside a sub-folder of a project, **When** the agent analyzes it, **Then** the engine
   reports the project root it belongs to (the nearest enclosing folder with a project marker, within the
   workspace) and analyzes from there.

---

### User Story 4 - Respect the project's conventions (Priority: P2)

Before writing code, an agent learns the project's conventions: indentation, line length, naming style,
linters and formatters, type checking, and where tests live, so that its changes fit in.

**Why this priority**: improves the quality of generated code, but the engine is useful without it.

**Independent Test**: analyze a project with an editor configuration, linter/formatter configuration and
Python code, and check the reported conventions.

**Acceptance Scenarios**:

1. **Given** an editor configuration with 4-space indentation and a maximum line length, **Then** the model
   reports them.
2. **Given** linter, formatter or type checker configuration files (or dependencies), **Then** the model
   lists the tools (e.g. Ruff, ESLint, Prettier, PHP-CS-Fixer, PHPStan, mypy).
3. **Given** a project whose source code can be analyzed by the Code Intelligence capability, **Then** the
   model reports the naming style observed for functions and classes (e.g. snake_case / PascalCase).
4. **Given** test folders and files, **Then** the model reports the test folders, the test file naming
   pattern and the number of test files.

---

### User Story 5 - Extend the engine (Priority: P3)

A developer of the agent adds support for a new framework (or ecosystem) without changing the engine.

**Why this priority**: required by the sprint ("architecture must allow adding more frameworks later") but
delivers no direct value to the agent.

**Independent Test**: register an extra framework detector in a test and check it is detected, with no
change to the engine.

**Acceptance Scenarios**:

1. **Given** a new framework detector registered with the engine, **When** a project using that framework
   is analyzed, **Then** the framework appears in the model with no other change.
2. **Given** a detector that fails on a malformed project, **Then** the analysis still completes and the
   failure is reported as a warning.

---

### Edge Cases

- Path does not exist, is a file, is outside the workspace or is a secret → clear error, no analysis.
- Empty folder, or a folder with no recognizable project → a valid model with type "unknown", no
  frameworks, and a warning saying nothing recognizable was found (not an error).
- Malformed manifest (invalid JSON/TOML/YAML) → the rest of the analysis continues; the file is reported as
  a warning; detections relying on it are skipped.
- Huge repositories → scanning stops at a configurable file budget; the model says it is partial.
- Vendored or generated folders (`node_modules`, `vendor`, `.venv`, `dist`, `build`, caches) → not scanned,
  so third-party code never counts as the project's code.
- Secret files (`.env`, keys) → invisible, as everywhere in the agent; environment *templates*
  (`.env.example`...) are reported with variable names only, never values.
- Next.js depends on React; NestJS sits on Express; Laravel depends on Symfony components → each is reported
  as what it is (Next.js and React both; NestJS without Express unless Express is used directly; Laravel
  without Symfony).
- Two frameworks of the same unit (e.g. Laravel + Vue in `resources/js`) → both reported, the project is
  full-stack.
- Project analyzed, then files changed → the next request sees the change (no stale answer).
- Git not available, disabled, or folder not a repository → analysis works; the version-control part is
  empty.
- Code Intelligence cannot parse some files (syntax errors) → conventions and entry points use what could be
  parsed; nothing fails.

## Requirements *(mandatory)*

### Functional Requirements

**Scanning and root detection**

- **FR-001**: The engine MUST scan the project tree through the workspace's file rules (confinement, secrets
  hidden, ignored folders skipped), skipping vendored and generated folders and what the project's root
  `.gitignore` excludes, up to a configurable file budget, and MUST report when the scan is partial.
- **FR-002**: The engine MUST detect the project root: the nearest folder, from the requested path upwards
  and inside the workspace, that contains a project marker (version-control root, package manifest,
  workspace configuration); otherwise the requested folder itself.
- **FR-003**: The engine MUST identify project units: every folder holding a package manifest (or
  framework marker), with its path, name and manifest files.

**Detection**

- **FR-004**: The engine MUST detect programming languages from file names and extensions, with file count,
  size share and a primary language; documentation and data formats are reported separately from
  programming languages.
- **FR-005**: The engine MUST detect frameworks through pluggable detectors; at least Laravel, Symfony,
  FastAPI, Django, Flask, React, Next.js, Vue, Angular, Express and NestJS MUST be supported, each with
  version constraint when declared, category (backend, frontend, full-stack), confidence and evidence.
- **FR-006**: The engine MUST detect package managers (npm, Yarn, pnpm, Bun, Composer, pip, Poetry, Pipenv,
  uv, PDM, Cargo, Go modules, Bundler, Maven, Gradle) from manifests and lock files.
- **FR-007**: The engine MUST detect build tools (e.g. Vite, Webpack, Angular CLI, Next.js build, esbuild,
  Rollup, TypeScript compiler, Make, setuptools/Hatch/Poetry build back-ends, Maven, Gradle, Docker).
- **FR-008**: The engine MUST detect test frameworks (e.g. pytest, unittest, PHPUnit, Pest, Jest, Vitest,
  Mocha, Jasmine/Karma, Cypress, Playwright, Go test, Cargo test) and test locations.
- **FR-009**: The engine MUST detect monorepos (workspace declarations of npm/Yarn/pnpm, Lerna, Nx,
  Turborepo, Rush, Go workspaces, Cargo workspaces, uv workspaces, or several independent units) and name
  the workspace tool.
- **FR-010**: The engine MUST detect microservices (several separately deployable units: compose services
  built from distinct folders, several Dockerfiles in distinct units, orchestration manifests).
- **FR-011**: The engine MUST detect Docker usage (Dockerfiles, compose files with their services, ignore
  files).
- **FR-012**: The engine MUST detect CI/CD (GitHub Actions, GitLab CI, Jenkins, CircleCI, Azure Pipelines,
  Bitbucket Pipelines, Travis CI) with the configuration files and, when readable, the workflow names.
- **FR-013**: The engine MUST detect environment files: templates (`.env.example`, `.env.dist`...) with
  their variable names (never values); other visible environment files by name only.
- **FR-014**: The engine MUST detect the architecture style(s) with confidence and evidence: at least MVC,
  layered, clean/hexagonal, modular (feature/module folders), component-based front-end, monorepo,
  microservices, monolith, library, CLI.
- **FR-015**: The engine MUST classify the project type (backend, frontend, full-stack, library, CLI,
  monorepo, microservices, unknown).

**Resolution**

- **FR-016**: The engine MUST resolve declared dependencies per unit and ecosystem: name, version
  constraint, runtime/development scope, and the manifest they come from; and dependencies between units of
  the same repository.
- **FR-017**: The engine MUST resolve modules: the source roots and top-level modules/packages of each unit
  (e.g. PSR-4 namespaces, Python packages, workspace packages, Django apps).
- **FR-018**: The engine MUST resolve entry points with their kind (web application, CLI, front-end
  bootstrap, script, container) and evidence: framework conventions, manifest declarations (`main`, `bin`, scripts, console
  scripts), container commands, and source code that creates an application.
- **FR-019**: The engine MUST list configuration files by category (framework, build, test, lint/format,
  type checking, container, CI, editor, environment).
- **FR-020**: The engine MUST deduce commands to install, build, test, run and lint each unit when the
  project declares them (scripts, Makefile targets) or the toolchain implies them.
- **FR-021**: The engine MUST report coding conventions: indentation and line length (editor/formatter
  configuration), linters, formatters, type checkers, naming styles observed in analyzable source code, and
  test file naming.

**Model, caching and tools**

- **FR-022**: The result MUST be a single structured, versioned Project Model (Project → languages →
  frameworks → architecture → modules → dependencies → entry points → configuration → tests → build system,
  plus units, conventions, version control and warnings) usable both by tools and in-process by other
  components.
- **FR-023**: The analysis MUST be cached and reused while the project is unchanged, and refreshed
  automatically when a scanned file is added, removed, resized or (for key files such as manifests and
  configuration) edited; a caller MUST be able to force a refresh.
- **FR-024**: The engine MUST be exposed through the Tool System as `analyze_project`, `detect_framework`,
  `detect_language`, `detect_architecture`, `detect_dependencies`, `detect_entrypoints` and
  `summarize_project`, each accepting an optional project path (default: the workspace root).
- **FR-025**: The Code Intelligence tool currently named `analyze_project` MUST be renamed `analyze_code`
  (Clarification Q1), so both capabilities can be registered together.

### Non-Functional Requirements

- **NFR-001 (Reuse)**: file access MUST go through the Filesystem capability (same workspace and secret
  rules); source-code facts (modules, imports, symbol names) MUST come from the Code Intelligence capability;
  version-control facts from the Git capability. No logic of these capabilities is duplicated.
- **NFR-002 (Extensibility)**: adding a framework, a package-manifest format or a detection rule MUST be
  done by adding one detector/parser/rule and registering it, without changing the pipeline.
- **NFR-003 (Language independence)**: the pipeline (scan, index, detect, resolve, analyze, cache) MUST NOT
  contain language- or framework-specific code; that knowledge lives in detectors, manifest parsers and rule
  tables.
- **NFR-004 (Scalability)**: a 10,000-file project MUST be analyzed in under 10 seconds; a repeated request
  on an unchanged project MUST answer in under 2 seconds; memory and output stay bounded (file budget,
  bounded cache, capped lists).
- **NFR-005 (Cacheability)**: the cache MUST be bounded, safe for concurrent tool calls, and replaceable by
  another implementation (e.g. persistent) without changing the engine.
- **NFR-006 (Reusability / stability)**: the Project Model carries a schema version; future agents consume
  it without architectural change.
- **NFR-007 (Determinism)**: the same project produces the same model (stable ordering, no timestamps).
- **NFR-008 (Quality)**: type-checked, linted, unit-tested on sample projects built in temporary folders;
  no network, no LLM.

### Security Requirements

- **SEC-001**: The engine MUST be read-only: it never writes, executes project code, runs package managers
  or starts processes (version-control facts come from the Git capability's read-only inspection).
- **SEC-002**: Secret files (`FS_DENIED_PATTERNS`) MUST stay invisible; environment templates expose
  variable names only, never values; other environment files are never read.
- **SEC-003**: Every path given by an agent MUST be validated by the workspace rules before any read.
- **SEC-004**: Reads are bounded: file budget, the filesystem's size limit per file, and only small "key"
  files (manifests, configuration) plus source files analyzed by Code Intelligence are read.

### Error Handling

- **ERR-001**: Invalid input (missing path, not a folder, outside the workspace, secret) MUST be a readable
  tool error naming the cause.
- **ERR-002**: Problems inside the project (malformed manifest, unreadable file, failing detector, Code
  Intelligence or Git unavailable) MUST NOT fail the analysis; they become warnings in the model.
- **ERR-003**: A project with nothing recognizable is not an error: the model says "unknown" and why.

### Key Entities

- **Project Model**: schema version, project (name, root, type, description), languages, frameworks,
  architecture, units, modules, dependencies, entry points, configuration, tests, build system,
  conventions, version control, scan statistics, warnings, fingerprint.
- **Detection**: name, confidence (0–1), evidence list; the shape shared by every detected fact.
- **Project unit**: a sub-project (path, name, manifests, languages, frameworks, package managers).
- **Language usage**: language, files, bytes, share, kind (programming / markup / data).
- **Framework**: name, category, language, version constraint, unit, confidence, evidence.
- **Architecture**: styles (detection), project type, monorepo (tool, packages), microservices (services),
  layers found.
- **Dependency**: name, constraint, scope (runtime/dev), ecosystem, unit, manifest; internal dependency
  between units.
- **Module**: name, path, kind (package, namespace, app, workspace package), unit.
- **Entry point**: path, kind, framework/source, command, evidence.
- **Configuration file**: path, category, tool.
- **Test setup**: frameworks, test folders, test file pattern and count, test commands.
- **Build system**: package managers, build tools, commands (install, build, test, run, lint).
- **Conventions**: indentation, line length, naming styles, linters, formatters, type checkers.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The 11 required frameworks are identified correctly on their sample projects (11/11), with no
  false framework reported on the other samples.
- **SC-002**: An agent learns a project's type, languages, frameworks, package manager, test framework and
  test command with one tool call.
- **SC-003**: A 10,000-file project is analyzed in under 10 seconds; a repeated question on an unchanged
  project is answered in under 2 seconds.
- **SC-004**: Adding a framework requires one new detector and one registration line, proven by a test.
- **SC-005**: 0 secret values in any model produced by the test suite (environment templates included).
- **SC-006**: Every error in the test suite is a readable message or a warning, never a crash.
- **SC-007**: The summary of any sample project fits in 400 words.

## Constraints

- Must plug into the existing Tool System, capability pattern and composition root (constitution I, III).
- Must not touch the operating system itself; files are read through the Filesystem capability
  (constitution II).
- Must not duplicate Filesystem, Code Intelligence or Git logic (constitution VI).
- No LLM call inside the engine: the model and summary are computed deterministically.

## Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Heuristics give a wrong framework/architecture | Medium | confidence + evidence on every detection; thresholds; samples for each framework in tests |
| Large repositories make analysis slow | Medium | file budget, vendored folders skipped, key files only, cache with fingerprint |
| Stale model after edits | Medium | fingerprint of the scan + key-file contents; explicit refresh |
| Secret values leak through env templates | High | names only; non-template env files never read; secret files invisible |
| Detector plug-ins drift from the pipeline | Low | one detector contract, registry, tests per detector |
| Tool name collision with Code Intelligence | Low | Q1: rename to `analyze_code` |

## Acceptance Criteria

- AC-1: The 7 tools are registered automatically and listed by the tool manager next to every existing tool.
- AC-2: Sample projects for Laravel, Symfony, FastAPI, Django, Flask, React, Next.js, Vue, Angular, Express
  and NestJS are each identified correctly (tests).
- AC-3: Tests cover a mixed repository (backend + frontend), a monorepo, microservices, and invalid
  projects (missing path, file, outside workspace, empty folder, malformed manifest).
- AC-4: Architecture tests prove the engine reads files only through the Filesystem capability and contains
  no framework knowledge outside its detector/manifest/rule modules; Graphify validation passes.
- AC-5: The Project Model is consumable in-process through one typed service call, with a schema version.
- AC-6: README documents the engine, the detection pipeline, the Project Model, framework detection and the
  integration with existing capabilities.
- AC-7: Existing tests keep passing (except the renamed Code Intelligence tool); ruff, format and mypy strict
  pass.

## Assumptions

- Detection is static: the engine reads files, it never installs dependencies or runs the project.
- Versions are the constraints declared in manifests (e.g. `^11.0`); lock files identify the package manager
  but are not parsed for resolved versions.
- "Project root" never goes above the workspace root.
- Naming conventions are observed only for languages the Code Intelligence capability can parse (Python
  today); for other languages conventions come from configuration files.
- The cache lives in memory for the life of the process (Clarification Q2); a persistent cache can be added
  later through the cache interface.

## Clarifications

### Session 2026-11-30

- Q1: Code Intelligence already registers `analyze_project`; how to resolve the name collision? → A: rename
  the Code Intelligence tool to `analyze_code`; the new engine takes `analyze_project`.
- Q2: Where does the cache live? → A: in memory only (bounded, fingerprint-invalidated), behind an interface
  so a persistent cache can be added later.
- Q3: Review gate before implementation? → A: continue through; the spec is self-reviewed with
  `/speckit-analyze` and marked approved.
