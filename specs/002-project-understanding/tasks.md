---
description: "Task list for the Project Understanding Engine"
---

# Tasks: Project Understanding Engine

**Input**: Design documents from `specs/002-project-understanding/`: plan.md, spec.md, research.md,
data-model.md, contracts/project-tools.md, quickstart.md

**Tests**: requested by the sprint ("Write tests for Laravel, Symfony, FastAPI, React, mixed, monorepo,
invalid"), so they are included. Sample projects are real files in `tmp_path` (constitution V).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: user story from spec.md (US1–US5)

## Phase 1: Setup (shared infrastructure)

- [x] T001 Add `PROJECT_*` settings (R13) in `app/config/settings.py`; add `PROJECT_` to `tests/conftest.py` prefixes; document them in `.env.example`
- [x] T002 Declare `pyyaml` as a dependency and a mypy override for `yaml` in `pyproject.toml` (R14)
- [x] T003 [P] Rename Code Intelligence `analyze_project` tool to `analyze_code` and add public `CodeIntelligenceService.index(path)` in `app/capabilities/code_intelligence/tool.py`, `service.py`, `prompts.py`; update `tests/unit/code_intelligence/*` (R3, R11)
- [x] T004 [P] Add lightweight public `GitService.repository(path) -> Repository` in `app/capabilities/git/service.py` with a test in `tests/unit/git/test_service.py` (R4)
- [x] T005 [P] Remove the empty `app/services/project/` placeholder (R1)

## Phase 2: Foundational (blocking prerequisites)

- [x] T006 [P] Create `ProjectError`, `InvalidProject` in `app/capabilities/project/exceptions.py` (data-model.md Errors)
- [x] T007 [P] Create the Project Model, enumerations, requests and reports in `app/capabilities/project/schemas.py` (data-model.md `ProjectModel.*`, `ProjectInfo.*`, `Detection.confidence`, `LanguageUsage.share`, `EnvironmentFile.variables`, `ScanStats.skipped_directories`, enums)
- [x] T008 [P] Write the declarative knowledge tables (languages, tool rules, CI, config categories, env templates, line-length sources, architecture rules, monorepo files) in `app/capabilities/project/rules.py` (R6)
- [x] T009 Implement `ScanPolicy`, `ProjectScanner` (root climbing, walk with budget/ignored folders) and `FileReader` (text/json/toml/yaml, size cap, digests, warnings) in `app/capabilities/project/scanner.py` (R2, R8; data-model.md `ScanPolicy`, `ProjectScan`, `FileReader`)
- [x] T010 Implement `Ecosystem`, `Manifest`, `EcosystemRegistry` in `app/capabilities/project/ecosystems/base.py` and `node.py`, `php.py`, `python.py`, `other.py`, `__init__.py` (`default_ecosystems`) (R5; data-model.md `Manifest`)
- [x] T011 Implement `ProjectIndex`, `UnitContext`, `ProjectContext`, `ProjectIndexer` (units, deepest-unit ownership, manifests) in `app/capabilities/project/indexer.py` (R8; data-model.md `ProjectIndex`, `UnitContext`, `ProjectContext`)
- [x] T012 [P] Implement `CodeFacts`/`SourceFile`, `CodeInsight`/`VersionControl` ports and the `CodeIntelligenceInsight`/`GitVersionControl` adapters in `app/capabilities/project/integrations.py` (R3, R4; data-model.md `CodeFacts`)
- [x] T013 [P] Implement `ProjectCache` and thread-safe LRU `InMemoryProjectCache` in `app/capabilities/project/cache.py` (R9)
- [x] T014 Implement `FrameworkDetector` (signal scoring, entry points, modules, commands hooks), `FrameworkMatch`, `FrameworkRegistry` in `app/capabilities/project/frameworks/base.py` (R7)
- [x] T015 Create sample project trees and fixtures (real `FilesystemService`, fake VCS, project factory) in `tests/unit/project/samples.py` and `tests/unit/project/conftest.py`
- [x] T016 [P] Tests for scanner and reader in `tests/unit/project/test_scanner.py`
- [x] T017 [P] Tests for ecosystems in `tests/unit/project/test_ecosystems.py`

**Checkpoint**: the foundation is ready.

## Phase 3: User Story 1 - Understand an unfamiliar project in one call (P1) 🎯 MVP

**Goal**: `analyze_project` returns a complete, evidence-backed Project Model.

**Independent Test**: analyze the Laravel, FastAPI and React/Vite samples; every model part matches.

- [x] T018 [P] [US1] Implement Laravel and Symfony detectors in `app/capabilities/project/frameworks/laravel.py`, `symfony.py`
- [x] T019 [P] [US1] Implement FastAPI, Django, Flask detectors in `app/capabilities/project/frameworks/fastapi.py`, `django.py`, `flask.py`
- [x] T020 [P] [US1] Implement React + Next.js, Vue, Angular, Express + NestJS detectors in `app/capabilities/project/frameworks/react.py`, `vue.py`, `angular.py`, `node.py`; register all 11 in `frameworks/__init__.py`
- [x] T021 [US1] Implement `ProjectDetector` (languages, frameworks with warning on detector failure, tool rules, CI, docker, env files, architecture) in `app/capabilities/project/detector.py` (data-model.md `LanguageUsage.share`, `Framework.version`, `Framework.confidence` and `ArchitectureMatch.confidence` threshold ≥ 0.5, `EnvironmentFile.template`, `EnvironmentFile.variables`, `Architecture.*`)
- [x] T022 [US1] Implement `ProjectResolver` (external dependencies, modules, entry points, commands) in `app/capabilities/project/resolver.py` (data-model.md `Dependency.*`, `EntryPoint.*`, `Command.*`)
- [x] T023 [US1] Implement `ProjectAnalyzer` (snapshot + fingerprint, pipeline, project type, description, configuration, tests, build, summary) in `app/capabilities/project/analyzer.py` (data-model.md `ProjectModel.fingerprint`)
- [x] T024 [US1] Implement async `ProjectService` (cache, VCS, model slices) in `app/capabilities/project/service.py` (R9, R10)
- [x] T025 [US1] Implement the 7 tools in `app/capabilities/project/tool.py`, `PROJECT_PROMPT` in `prompts.py`, assembly in `capability.py`, exports in `__init__.py`; register in `app/container.py`
- [x] T026 [P] [US1] Tests: 11 frameworks + no false positives in `tests/unit/project/test_frameworks.py`
- [x] T027 [P] [US1] Tests: languages, tools, CI, docker, env templates in `tests/unit/project/test_detector.py`
- [x] T028 [P] [US1] Tests: dependencies, modules, entry points, commands in `tests/unit/project/test_resolver.py`
- [x] T029 [US1] Tests: full models (Laravel, Symfony, FastAPI, React), invalid projects, malformed manifest in `tests/unit/project/test_analyzer.py`

**Checkpoint**: MVP — one call explains a project.

## Phase 4: User Story 2 - Ask one precise question (P1)

**Goal**: focused tools return consistent slices; repeated questions hit the cache.

**Independent Test**: each focused tool via `ToolManager` on a sample; second call served from cache.

The slices are implemented by `ProjectService` in US1 (T024); this story adds the tests that prove them.

- [x] T030 [US2] Tests: every tool through `ToolManager`, slices consistent with the model, error messages, `analyze_code` rename, registration in container, summary ≤ 400 words (SC-007) in `tests/unit/project/test_tools.py`
- [x] T031 [P] [US2] Tests: cache hit, invalidation (add/resize/key-file edit), refresh, LRU eviction, fresh VCS, timed 10,000-file scale test cold < 10 s / cached < 2 s (NFR-004, SC-003) in `tests/unit/project/test_cache.py`

## Phase 5: User Story 3 - Multi-project repositories (P2)

**Goal**: units, monorepos, microservices, internal dependencies, root climbing.

**Independent Test**: mixed (Symfony + Vue), npm-workspace monorepo, compose microservices samples.

- [x] T032 [US3] Implement monorepo and microservices detection and internal dependencies in `app/capabilities/project/detector.py` and `resolver.py` (data-model.md `Monorepo.*`, `Service.*`, `InternalDependency.*`)
- [x] T033 [US3] Tests: mixed repository, monorepo, microservices, sub-folder path climbs to root in `tests/unit/project/test_analyzer.py`

## Phase 6: User Story 4 - Respect the project's conventions (P2)

**Goal**: indentation, line length, naming, tooling, test patterns.

**Independent Test**: a sample with `.editorconfig`, ruff config and Python code.

- [x] T034 [US4] Implement conventions (editorconfig, line-length sources, naming styles from code facts, tool lists) and test patterns in `app/capabilities/project/analyzer.py` (data-model.md `Conventions.*`, `TestSetup.*`)
- [x] T035 [US4] Tests for conventions in `tests/unit/project/test_analyzer.py`

## Phase 7: User Story 5 - Extend the engine (P3)

- [x] T036 [US5] Tests: a custom `FrameworkDetector` registered without engine change; a raising detector becomes a warning, in `tests/unit/project/test_frameworks.py`

## Phase 8: Polish & cross-cutting concerns

- [x] T037 Architecture tests (no OS/pathlib, files via FilesystemService, framework knowledge only in plug-ins/rules, ports only in integrations) in `tests/unit/test_architecture.py`
- [x] T038 [P] Add a `project` demo to `scripts/test_tools.py`
- [x] T039 [P] Update `README.md`: engine, detection pipeline, Project Model, framework detection, integration, tool rename, settings, roadmap
- [x] T040 Run quality gates (ruff, format, mypy strict, pytest); `graphify update .` + `validate_design.py --phase implemented`; record results in `specs/002-project-understanding/graphify/validation.md`

## Dependencies & Execution Order

- Phase 1 → Phase 2 → US1 → (US2, US3, US4, US5 in any order) → Polish.
- Inside Phase 2: T006–T008 first; T009 → T010 → T011; T014 needs T011; T012/T013 independent.
- Inside US1: detectors (T018–T020) in parallel; then T021 → T022 → T023 → T024 → T025.

## Parallel Examples

- Phase 2: T006, T007, T008, T012, T013 together.
- US1: T018, T019, T020 together; then T026, T027, T028 together once T025 is done.

## Implementation Strategy

MVP = Phase 1 + 2 + US1 (a full model from one call). US2–US5 are increments over the same pipeline;
each adds tests proving its scenarios. Polish closes with the architecture checks and Graphify validation.
