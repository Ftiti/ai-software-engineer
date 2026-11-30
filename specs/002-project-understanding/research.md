# Research: Project Understanding Engine

Phase 0 of the plan. Each decision lists what was chosen, why, and what was rejected.

## R1. Where the engine lives

- **Decision**: a new capability package `app/capabilities/project/`. It follows the layout the sprint asked
  for: `tool.py`, `service.py`, `analyzer.py`, `detector.py`, `scanner.py`, `indexer.py`, `resolver.py`,
  `cache.py`, `schemas.py`, `prompts.py`, `exceptions.py` and `frameworks/`. On top of that it adds
  `capability.py` (assembly, like every capability), `integrations.py` (R4), `rules.py` (R6) and
  `ecosystems/` (R5).
- **Rationale**: the capability pattern gives tools, prompt and assembly for free. The composition root
  only gets one line (constitution I).
- **Alternative rejected**: extending `app/services/project/` (an empty placeholder package from Sprint 1).
  Services are not exposed as tools, and the placeholder is removed to avoid two homes for the same
  concept.

## R2. Reading files: the Filesystem capability only

- **Decision**: the scanner walks the tree with non-recursive `FilesystemService.list_directory` calls. It
  descends only into real directories that are neither ignored by the workspace (`validator.is_ignored`)
  nor matched by `PROJECT_IGNORED_PATTERNS`, which cover vendored and generated folders such as `vendor`,
  `dist`, `build`, `.next`, `target` and `coverage`. Files are read with `FilesystemService.read_file`.
- **Rationale**:
  - the walk inherits workspace confinement, hidden secrets and symlink refusal (SEC-002/003);
  - its own file budget (`PROJECT_MAX_FILES`, default 20,000) replaces the 1,000-entry limit that
    recursive listings use to keep LLM output small;
  - skipped folders are recorded, so `vendor/` or `node_modules/` still prove that dependencies were
    installed.
- **Project ignore list** (added after the first run on this repository): the root `.gitignore` is read
  with simplified Git semantics (negation, folder-only, anchored patterns, last rule wins). Generated folders
  such as `graphify-out/` were otherwise counted as project code (15 MB of JSON).
- **Alternatives rejected**:
  - `list_directory(recursive=True)`: the 1,000-entry LLM limit is too small, and it would descend into
    `vendor/`;
  - adding a skip callback to `FilesystemService`: it widens a security-reviewed API for a single caller;
  - reading the disk through `pathlib`: forbidden by the architecture test and constitution II.

## R3. Reusing Code Intelligence

- **Decision**: one call per analysis to a new public method, `CodeIntelligenceService.index(path)`, which
  returns the `SymbolIndex` the service already builds. An adapter turns that index into a
  language-neutral `CodeFacts` value: per source file, its language, module, imported targets and symbol
  names by kind. `CodeFacts` feeds four things:
  - **entry points**: a file that imports `fastapi.FastAPI` or `flask.Flask` and binds a module variable is
    an application entry point;
  - **framework evidence**: an import confirms a dependency declared in a manifest;
  - **modules**: the top-level packages of Python units;
  - **naming conventions**: the style of class and function names.
- **Rationale**:
  - parsing stays in Code Intelligence, cached by content hash (constitution VI);
  - when Code Intelligence gains a language, the engine's naming and entry-point coverage grows with no
    change to the engine.
- **Alternatives rejected**:
  - regular expressions over source text (duplicates parsing, wrong on comments and strings);
  - calling the private `_indexer` (couples to internals).

## R4. Integration ports (dependency inversion)

- **Decision**: `integrations.py` declares two protocols the engine depends on, plus the adapters that
  `capability.py` plugs in:
  - `CodeInsight` (`facts(path) -> CodeFacts`), adapter `CodeIntelligenceInsight`;
  - `VersionControl` (`async probe(path) -> VersionControlInfo | None`), adapter `GitVersionControl`.

  Both are optional. Without them the model simply has no code facts or no VCS information (edge case
  "Git not available").
- **Rationale**:
  - analyzer, resolver and service know only the ports, so tests pass fakes;
  - Git or Code Intelligence can be disabled without breaking the engine;
  - one module, `integrations.py`, is the only place that imports another capability's service, and
    Graphify checks it (FORBIDDEN_DIRECT rules).
- **Alternative rejected**: importing `GitService` and `CodeIntelligenceService` throughout the pipeline.
  That couples four capabilities and makes every test build them.

## R5. Package ecosystems as plug-ins (`ecosystems/`)

- **Decision**: an `Ecosystem` plug-in knows its manifest files and lock files. It parses a manifest into a
  neutral `Manifest`:
  - package name;
  - dependencies with scope;
  - scripts;
  - workspace globs;
  - declared entry points (`main`, `bin`, console scripts);
  - module roots (PSR-4, `packages`);
  - the package manager, deduced from lock files and manifest fields;
  - install/script commands.

  Built-in ecosystems:
  - `node` (package.json; npm, Yarn, pnpm, Bun);
  - `php` (composer.json);
  - `python` (pyproject.toml PEP 621 / Poetry / PDM / uv, requirements*.txt, Pipfile, setup.py, setup.cfg);
  - `other.py`: Go modules, Cargo, Bundler (Gemfile), Maven and Gradle (detected only, no dependency
    parsing).
- **Rationale**:
  - it mirrors `code_intelligence/parsers/`: the pipeline is language-independent (NFR-003), and a new
    ecosystem is one module plus one registration (NFR-002);
  - framework detectors consume `Manifest.dependency(name)`, so they never parse files themselves.
- **Deviation**: `ecosystems/` is not in the sprint's file list, see Complexity Tracking.

## R6. Declarative rules for tools, CI, containers, languages, architecture (`rules.py`)

- **Decision**: language extensions, build tools, test frameworks, linters, formatters, type checkers, CI
  systems, container files, monorepo tools, configuration categories, line-length sources and architecture
  directory patterns are **data** (`ToolRule`, `ArchitectureRule`...) in `rules.py`. `detector.py`
  evaluates them generically. A tool rule matches on file globs, on dependency names, or on a configuration
  key (`pyproject.toml` → `tool.pytest`).
- **Rationale**: adding a tool is one table line. The evaluator is tested once and the knowledge is
  reviewable in one place.
- **Alternative rejected**: one class per tool. That is about 60 classes for what are mostly file-name
  checks.

## R7. Framework detectors (`frameworks/`)

- **Decision**: `FrameworkDetector` (in `frameworks/base.py`) is a small declarative base class. A detector
  declares:
  - name, category and language;
  - `dependencies` per ecosystem;
  - `markers` (characteristic files);
  - `application_imports`, the import targets that create an application (Code Intelligence);
  - `entry_points`, conventional files with their kind;
  - `commands` (run/test templates).

  The default `detect(unit)` scores the signals:
  - dependency 0.6;
  - each marker 0.2, at most 0.4;
  - application import 0.3;
  - confidence is the sum, capped at 1.0;
  - a framework is reported at ≥ 0.5.

  A detector overrides hooks only for special cases, for example Django apps as modules or Next.js routing
  folders. Files follow the sprint: `laravel.py`, `symfony.py`, `fastapi.py`, `django.py`, `flask.py`,
  `react.py` (React + Next.js), `vue.py`, `angular.py`, `node.py` (Express + NestJS). `FrameworkRegistry`
  plus `default_frameworks()` work like `ParserRegistry`.
- **Rationale**:
  - the threshold requires a declared dependency, or a dependency-free combination of several strong
    signals. A stray `artisan` file alone (0.2) is never "Laravel";
  - evidence is recorded for every signal (US1-4).
- **Disambiguation**: detectors only look at *direct* dependencies of the unit's manifest. That keeps the
  edge cases right:
  - Laravel's transitive Symfony components do not count;
  - NestJS's `@nestjs/platform-express` is not `express`;
  - Next.js and React are both reported, because both are direct dependencies.

## R8. Units, root and monorepos

- **Decision**:
  - **Root** (FR-002): from the requested folder, walk up to the workspace root. The first folder whose
    listing contains a root marker is the root. Markers are `.git`, any manifest file of a registered
    ecosystem, and the monorepo configuration files. If none is found, the requested folder is the root.
  - **Units** (FR-003): the root, plus every scanned folder containing a manifest file. Each file belongs
    to its deepest enclosing unit.
  - **Monorepo** (FR-009): either a workspace declaration (rule table plus the `Manifest.workspaces` of the
    root), or at least 2 non-root units with their own frameworks or package names.
  - **Microservices** (FR-010): at least 2 compose services with a `build` context in distinct folders, or
    at least 2 units each holding a Dockerfile, or at least 2 Kubernetes `Deployment` manifests.
- **Rationale**: these are simple, observable signals. Each decision records its evidence.

## R9. Cache and fingerprint

- **Decision**: `ProjectCache` is an interface with `get(root, fingerprint)` and `put(root, fingerprint,
  model)`. `InMemoryProjectCache` implements it as a thread-safe LRU of `PROJECT_CACHE_SIZE` entries
  (default 8).
  - The **fingerprint** is a SHA-256 over the sorted `(path, size)` list of the scan, plus the content
    digests of the *key files* (manifests, lock files' presence, configuration files). Key files are read
    anyway.
  - A repeated request costs one scan and the key-file reads, never re-detection, re-resolution or Code
    Intelligence.
  - `refresh=true` bypasses the cache.
  - VCS information is fetched fresh on every request and is not part of the cached model, so a branch
    switch shows up immediately.
- **Rationale**: correct invalidation without timestamps (the filesystem service exposes sizes, not
  mtimes). Bounded memory (NFR-004/005). Clarification Q2.
- **Known limit (documented)**: an edit to a *non-key* source file that keeps its size identical is not
  seen by the fingerprint until another change happens. It only affects naming statistics and code-derived
  entry points; `refresh=true` forces it.
- **Alternatives rejected**:
  - a disk cache in the workspace (Q2);
  - time-to-live expiry: a TTL is either stale or useless.

## R10. Asynchrony

- **Decision**: `ProjectService` is async and its tools extend `AsyncCapabilityTool`:
  - it awaits `VersionControl.probe` (Git is async);
  - it runs the synchronous pipeline in a worker thread (`asyncio.to_thread`), so the event loop never
    blocks.
- **Rationale**: Git's service is async while the filesystem and Code Intelligence are synchronous. This
  keeps each on its natural side.

## R11. Tool naming (Clarification Q1)

- **Decision**: Code Intelligence's `analyze_project` tool is renamed `analyze_code`. Its class, prompt,
  README and tests are updated. The engine registers:
  - `analyze_project` (full model);
  - `detect_language`, `detect_framework`, `detect_architecture`, `detect_dependencies` and
    `detect_entrypoints` (model slices);
  - `summarize_project` (text plus key facts).
- **Rationale**: `ToolRegistry` refuses duplicate names. The higher-level concept gets the generic name.

## R12. Summary without an LLM

- **Decision**: `summarize_project` builds a deterministic paragraph from the model:
  - type, languages, frameworks, architecture, units, how to install, build, test and run;
  - capped at 400 words.

  It also returns the key facts as fields.
- **Rationale**: capabilities have no LLM (constitution III). The calling agent can rephrase if needed.
  Being deterministic makes it testable (SC-007).

## R13. Settings

- **Decision**:
  - `PROJECT_MAX_FILES` (20,000);
  - `PROJECT_IGNORED_PATTERNS` (vendored and generated folders);
  - `PROJECT_MAX_KEY_FILE_BYTES` (262,144; larger key files are skipped with a warning);
  - `PROJECT_CACHE_SIZE` (8);
  - `PROJECT_CODE_INSIGHT` (true).

  `PROJECT_` is added to the test isolation prefixes.
- **Rationale**: same pattern as the `FS_`, `TERMINAL_` and `GIT_` settings.

## R14. YAML

- **Decision**: parse compose files, CI workflows and `pnpm-workspace.yaml` with PyYAML (`yaml.safe_load`
  only). It is already installed through LangChain and becomes a declared direct dependency. A mypy
  override ignores its missing stubs when `types-PyYAML` is unavailable.
- **Rationale**: a hand-written YAML subset parser would be fragile. `safe_load` never builds arbitrary
  objects.
