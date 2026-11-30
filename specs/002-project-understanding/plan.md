# Implementation Plan: Project Understanding Engine

**Branch**: `002-project-understanding` (work on `main`) | **Date**: 2026-11-30 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/002-project-understanding/spec.md`

## Summary

A fifth capability, `app/capabilities/project/`, turns a repository into a versioned **Project Model**.

- **Pipeline**: `scanner` (walks the tree through the Filesystem capability) → `indexer` (file index,
  units, manifests parsed by `ecosystems/`) → `detector` (languages, frameworks via `frameworks/`, tools,
  monorepo, microservices, architecture, from the declarative `rules.py`) → `resolver` (dependencies,
  modules, entry points, commands) → `analyzer` (conventions, project type, model assembly, summary).
- **Caching**: `cache` keeps the model per root, keyed by a fingerprint of the scan.
- **Service and tools**: `service` adds Git facts and exposes 7 tools.
- **Reuse**: files come only from `FilesystemService`. Code facts come from Code Intelligence and VCS
  facts from Git, both through ports in `integrations.py` that the composition root plugs in (R3, R4).
- **Rename**: Code Intelligence's `analyze_project` becomes `analyze_code` (Q1).

Decisions: [research.md](research.md). Diagrams: [diagrams.md](diagrams.md), validated in
[graphify/validation.md](graphify/validation.md).

## Technical Context

**Language/Version**: Python 3.12 (uv), `mypy --strict`

**Primary Dependencies**: pydantic, pydantic-settings, `tomllib` (stdlib), `json` (stdlib), PyYAML
(`safe_load`; already installed, declared as a direct dependency, R14). No new package is downloaded.

**Storage**: in-memory LRU cache (Q2)

**Testing**: pytest + pytest-asyncio. Sample projects are written to `tmp_path`, and the real
`FilesystemService` and Code Intelligence are used. Git is a fake port in unit tests plus one real
repository test. No network, no LLM.

**Target Platform**: POSIX (Linux, macOS)

**Project Type**: single Python project (library + agent)

**Performance Goals**:

- 10,000 files analyzed in < 10 s (cold), < 2 s from the cache;
- one directory listing per scanned folder;
- key files read once per request.

**Constraints**:

- tool calls stay below `TOOL_TIMEOUT` (60 s);
- the file budget is `PROJECT_MAX_FILES`;
- key files are at most `PROJECT_MAX_KEY_FILE_BYTES`;
- the cache holds `PROJECT_CACHE_SIZE` entries.

**Scale/Scope**: 7 tools, 11 framework detectors, 4 ecosystem modules, about 22 source files and 8 test
files.

## Constitution Check

*Gate before Phase 0 and re-checked after Phase 1 design: **PASS** (two justified additions to the sprint's
file list, no deviation from the constitution).*

| Principle | How the design complies | Status |
|---|---|---|
| I. Layered architecture & composition root | capability package + one block in `container.py`; constructor injection everywhere; other capabilities reached through ports (R4); Graphify FORBIDDEN rules | PASS |
| II. OS isolation | no `os`/`pathlib`/`subprocess`: files via `FilesystemService`, Git via `GitService`; architecture test for the package | PASS |
| III. Tool system as the only gateway | tools extend `AsyncCapabilityTool`; expected failures → `ToolResult` errors; agents → capabilities path absent (Graphify) | PASS |
| IV. Secure by default | read-only; workspace/secret rules inherited; env templates expose names only; bounded reads (SEC-001–004) | PASS |
| V. Test-backed quality gates | real files in `tmp_path` for 11 framework samples, mixed, monorepo, microservices, invalid; ruff/format/mypy/pytest | PASS |
| VI. Simplicity & reuse | reuses `FilesystemService`, `PathValidator`, `SymbolIndex`, `GitService`, `AsyncCapabilityTool`, `file_extension`; knowledge as data tables; `app/services/project` placeholder removed | PASS |

## Project Structure

### Documentation (this feature)

```text
specs/002-project-understanding/
├── spec.md                     # what and why (/speckit-specify)
├── checklists/requirements.md
├── plan.md                     # this file
├── research.md                 # decisions R1–R14
├── data-model.md               # Project Model, internal values, errors
├── contracts/project-tools.md  # tool inputs/outputs + in-process contract
├── quickstart.md               # end-to-end validation
├── diagrams.md                 # 7 design diagrams + Graphify as-is diagram
├── graphify/
│   ├── validate_design.py      # checks the design against graphify-out/graph.json
│   └── validation.md           # design-phase and implementation-phase reports
└── tasks.md                    # /speckit-tasks
```

### Source Code (repository root)

```text
app/capabilities/project/                 # NEW
├── __init__.py
├── exceptions.py        # ProjectError, InvalidProject
├── schemas.py           # Project Model + tool requests/reports
├── rules.py             # declarative knowledge: languages, tools, CI, config, architecture (R6)
├── paths.py             # pure workspace-path helpers (join, parent, matches...) shared by every module
├── scanner.py           # ScanPolicy, ProjectScanner (root + walk), FileReader (key files)
├── indexer.py           # ProjectIndex, UnitContext, ProjectContext, ProjectIndexer
├── detector.py          # ProjectDetector: languages, frameworks, tools, monorepo, services, architecture
├── resolver.py          # ProjectResolver: dependencies, modules, entry points, commands
├── analyzer.py          # ProjectAnalyzer: pipeline, conventions, type, fingerprint, summary
├── cache.py             # ProjectCache, InMemoryProjectCache
├── integrations.py      # CodeInsight / VersionControl ports + adapters (R4)
├── service.py           # ProjectService (async): cache, VCS, model slices
├── tool.py              # 7 tools
├── prompts.py           # PROJECT_PROMPT
├── capability.py        # build_project_service / build_project_capability
├── ecosystems/          # NEW plug-ins (R5)
│   ├── __init__.py      # default_ecosystems()
│   ├── base.py          # Ecosystem, EcosystemRegistry, Manifest, DeclaredEntryPoint
│   ├── node.py  php.py  python.py  other.py
└── frameworks/          # plug-ins (R7)
    ├── __init__.py      # default_frameworks()
    ├── base.py          # FrameworkDetector, FrameworkRegistry, FrameworkMatch
    ├── laravel.py symfony.py fastapi.py django.py flask.py
    └── react.py (React, Next.js)  vue.py  angular.py  node.py (Express, NestJS)

app/capabilities/code_intelligence/service.py  # CHANGED: public index(path)
app/capabilities/code_intelligence/tool.py     # CHANGED: analyze_project → analyze_code (Q1)
app/capabilities/code_intelligence/prompts.py  # CHANGED: tool name
app/capabilities/git/service.py                # CHANGED: public repository(path) (lightweight probe)
app/config/settings.py                         # CHANGED: PROJECT_* settings
app/container.py                               # CHANGED: + project capability (shares fs, code, git services)
app/services/project/                          # REMOVED (empty placeholder, R1)
pyproject.toml                                 # CHANGED: pyyaml dependency, mypy override
.env.example                                   # CHANGED: PROJECT_* documented

tests/unit/project/                            # NEW
├── conftest.py          # sample-project factory, real FilesystemService, fake VCS
├── samples.py           # file trees: laravel, symfony, fastapi, django, flask, react(vite), next, vue,
│                        #   angular, express, nest, mixed, monorepo, microservices
├── test_scanner.py      # root detection, budget, ignored folders, secrets invisible, reader warnings
├── test_ecosystems.py   # manifests → dependencies, package managers, scripts, workspaces
├── test_frameworks.py   # the 11 frameworks + no false positive + custom detector (US5)
├── test_detector.py     # languages, tools, CI, docker, env, monorepo, microservices, architecture
├── test_resolver.py     # dependencies (internal), modules, entry points, commands
├── test_analyzer.py     # full model per sample, conventions, invalid project, malformed manifest
├── test_cache.py        # LRU, fingerprint invalidation, refresh
└── test_tools.py        # registration, ToolManager round-trip, errors, renamed analyze_code
tests/unit/test_architecture.py                # CHANGED: project rules
tests/unit/code_intelligence/*, tests/unit/git/* # CHANGED: rename + new public methods tested
```

**Structure Decision**: the single-project layout used by every capability. The file list matches the
sprint prompt, plus `capability.py`, `integrations.py`, `rules.py` and `ecosystems/`; see Complexity
Tracking.

## Implementation Phases (input for /speckit-tasks)

1. **Setup**:
   - settings;
   - pyproject (PyYAML, mypy override);
   - Code Intelligence rename and `index()`;
   - `GitService.repository()`;
   - remove the `services/project` placeholder.
2. **Foundation**: `exceptions`, `schemas`, `rules`, `scanner`, `indexer`, `ecosystems/`,
   `frameworks/base`, `integrations`, `cache`.
3. **US1/US2 (P1)**:
   - framework detectors;
   - `detector` (languages, frameworks, tools);
   - `resolver`;
   - `analyzer` (model, conventions basics);
   - `service`, `tool`, `prompts`, `capability`, `container`.
4. **US3 (P2)**: units, monorepo, microservices, internal dependencies, root climbing.
5. **US4 (P2)**: conventions (editorconfig, line length, naming from code facts, tools, test patterns).
6. **US5 (P3)**: custom detector registration test, failing detector → warning.
7. **Polish**:
   - architecture tests;
   - `scripts/test_tools.py project`;
   - README;
   - Graphify `--phase implemented`;
   - quality gates.

## Test Plan (maps to the spec)

| Spec item | Test |
|---|---|
| US1, FR-004–008, 018–020 | `test_analyzer.py` per sample: Laravel, FastAPI, React/Vite full model checks |
| AC-2 / SC-001 | `test_frameworks.py` parametrized over the 11 samples + "no false positive" matrix |
| US2 / FR-024 | `test_tools.py`: each tool via `ToolManager`, slices consistent with the model, cache hit |
| US3 / FR-002, 003, 009, 010, 016 | mixed (Symfony + Vue), npm-workspaces monorepo with internal deps, compose microservices, sub-folder path climbs to root |
| US4 / FR-021 | `.editorconfig`, ruff config, naming from Python code, test file patterns |
| US5 / NFR-002 | custom `FrameworkDetector` registered in a test; raising detector → warning |
| FR-011–013 / SEC-002 | Docker + compose, GitHub Actions + GitLab CI, `.env.example` names only, `.env` invisible |
| FR-023 / R9 | `test_cache.py`: hit, invalidation on add/resize/key-file edit, `refresh`, LRU eviction |
| ERR-001–003 | missing, file, outside workspace, empty folder, malformed `package.json` |
| AC-4 | architecture tests + Graphify `--phase implemented` |

## Complexity Tracking

| Addition | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| `ecosystems/` package (R5) | manifest parsing per package ecosystem must be pluggable and outside the pipeline (NFR-002/003) | parsing inside `scanner`/`resolver` would put npm/Composer/PyPI knowledge into the language-independent pipeline |
| `rules.py` (R6) | ~60 tools/CI/config/language facts are data, reviewable in one place | one class per tool, or literals scattered through `detector.py` |
| `integrations.py` (R4) | dependency inversion towards Git and Code Intelligence; optional collaborators | importing other capabilities' services across the pipeline couples 4 capabilities and every test |
| `capability.py` | every capability has its assembly module | building in `container.py` would put capability internals in the composition root |
