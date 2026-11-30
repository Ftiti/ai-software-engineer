# Feature Specification: Planner Engine

**Feature Branch**: `003-planner-engine` (work happens on `main`; the spec directory name is independent)

**Created**: 2026-11-30

**Status**: Approved (2026-11-30)

**Input**: User description: "Sprint 9 — Planner Engine. Transform a user request into an executable plan. The
Planner is the brain of the AI Software Engineer: it understands the request, decomposes it, orders the work,
estimates dependencies and produces an execution plan. It does NOT execute tasks: execution is done later by
the Supervisor Agent and specialised agents. It must orchestrate the existing capabilities without directly
depending on them. Functional requirements: analyze the request, identify the goal and constraints,
determine required capabilities, decompose the work, estimate execution order, detect dependencies, identify
missing information, estimate risks, produce a structured execution plan. Non-functional: deterministic,
extensible, reusable, explainable, language-independent. Strategies: feature, bug fix, refactoring,
migration, documentation. Tools: create_plan, analyze_request, estimate_complexity, validate_plan,
explain_plan. No execution, no tool calls, no code modifications: only planning."

## User Scenarios & Testing *(mandatory)*

The "user" is the developer talking to the agent; the Planner's direct consumers are the agent (through
tools) and, later, the Supervisor Agent (in-process). The Planner works for **every kind of project**
(any language, any framework, any architecture); framework names below are examples only.

### User Story 1 - Turn a request into a plan (Priority: P1)

The developer asks for a change in plain language ("add authentication", "fix the crash when the cart is
empty", "migrate Laravel 10 to 12", "document the API"). The Planner understands what is wanted and returns
a structured plan: goal, context, required capabilities, ordered steps with their dependencies, risks,
validation steps and expected result. Nothing in the project is touched.

**Why this priority**: it is the Planner's reason to exist; every later agent works from this plan.

**Independent Test**: submit one request per kind of work on sample projects and check each plan's
structure, order, dependencies and that no file, command or repository changed.

**Acceptance Scenarios**:

1. **Given** a web project, **When** the developer asks "create authentication", **Then** the plan starts by
   analyzing the project (framework, structure), inspects the relevant areas (routes/endpoints, models,
   existing security), designs the change, implements it, adds tests, runs the project's test command,
   reviews and reports; implementation steps depend on the analysis and design steps.
2. **Given** a project with a framework at version N, **When** the developer asks to migrate it to version
   M, **Then** the plan analyzes the project, detects the dependencies affected, estimates breaking changes,
   secures a baseline (tests pass before), prepares and applies the migration, runs the tests and produces a
   migration report; risks include breaking changes and incompatible dependencies.
3. **Given** a bug description, **When** the developer asks to fix it, **Then** the plan reproduces the bug,
   locates the cause, writes a failing test, fixes, runs the regression tests and verifies.
4. **Given** any plan, **Then** every step that would change something (write files, run commands that
   change state, commit) is marked as **requiring the developer's approval**, and the plan contains no
   result of execution.
5. **Given** the same request, the same project state and the same interpretation, **When** planned twice,
   **Then** the two plans are identical.

---

### User Story 2 - Ask before guessing (Priority: P1)

When the request lacks information the plan depends on ("add authentication" — with what: sessions,
tokens, social login? "migrate to the latest version" — of what?), the Planner asks precise questions
instead of inventing answers. When the developer answers, the Planner completes the plan.

**Why this priority**: a plan built on a wrong guess wastes all the work after it; asking is the developer's
explicit requirement (Clarification Q1).

**Independent Test**: submit an ambiguous request, check the answer contains questions and no final plan;
answer them and check the completed plan uses the answers.

**Acceptance Scenarios**:

1. **Given** "migrate to the latest version" in a project with several frameworks, **When** planned,
   **Then** the result has status "needs clarification" and a question asking which framework (with the
   detected frameworks as suggested answers).
2. **Given** the same request plus the answer "Django", **When** planned again, **Then** the result is a
   complete migration plan for Django.
3. **Given** a request where missing details are not blocking (e.g. naming preferences), **Then** the plan
   is produced and the open points are listed as assumptions, not questions.
4. **Given** a request that is empty, meaningless, or not about software engineering, **Then** it is refused
   with a readable explanation.

---

### User Story 3 - Understand and check a plan (Priority: P2)

The developer (or the Supervisor) asks the Planner to explain a plan in plain words, to estimate its
complexity, or to validate a plan (possibly edited by hand).

**Why this priority**: explainability and validation make plans trustworthy, but a plan is useful without
them.

**Independent Test**: create a plan, explain it, estimate it; break a plan (cycle, unknown dependency,
unapproved modifying step) and validate it.

**Acceptance Scenarios**:

1. **Given** a plan, **When** the developer asks for an explanation, **Then** it receives a short text: what
   will be done, in which order, why, what may go wrong and what needs approval.
2. **Given** a request, **When** the developer asks for its complexity, **Then** it receives a level (low,
   medium, high, very high), an estimated duration range, a confidence and the reasons.
3. **Given** a plan with a dependency cycle, an unknown dependency, a duplicated step, a modifying step not
   marked for approval, or a capability that does not exist, **When** validated, **Then** each problem is
   reported precisely and the plan is declared invalid.

---

### User Story 4 - Plans adapted to the real project (Priority: P2)

The Planner reads (only reads) what the Project Understanding Engine knows about the project, so plans name
the real framework, unit, entry points and test command instead of generic placeholders.

**Why this priority**: precise plans are far more useful to the executing agents; the Planner works without
it (generic plans).

**Independent Test**: plan the same request on a Django sample and a NestJS sample; compare the inspected
areas and the test commands.

**Acceptance Scenarios**:

1. **Given** a Django project, **When** planning "create authentication", **Then** the inspection steps name
   `urls.py`/the apps and the test step uses the project's test command.
2. **Given** a monorepo, **When** the request names one unit, **Then** the plan is scoped to that unit.
3. **Given** project analysis is unavailable, **Then** a generic plan is produced, with a warning and a lower
   confidence.

---

### User Story 5 - Extend planning (Priority: P3)

A developer of the agent adds a planning strategy (e.g. "security audit") without changing the Planner.

**Why this priority**: required by the sprint (extensible), no direct value to the end user.

**Independent Test**: register a custom strategy in a test and check it is selected for its kind of work.

**Acceptance Scenarios**:

1. **Given** a new strategy registered for a kind of work, **When** a matching request is planned,
   **Then** the new strategy builds the plan.
2. **Given** a request whose kind of work has no dedicated strategy, **Then** the general software
   engineering strategy is used.

---

### Edge Cases

- Request in another language than English (e.g. French, Arabic) → understood; the plan is written in the
  language of the request when the interpreter supports it, else in English (documented).
- Very long request (pasted logs) → truncated to a configured maximum, with a warning.
- Several goals in one request ("fix X and add Y") → one plan with one group of steps per goal, ordered.
- Request mentions a technology absent from the project → a question or a risk ("project does not use X").
- The LLM answer is malformed, unavailable or too slow → retried once (within a time limit below the tool
  timeout), then a rule-based fallback interpretation is used with low confidence and a warning; never a
  crash.
- Answers to questions that do not match any question → ignored with a warning.
- A strategy produces a cycle (bug) → the plan is invalid and the error names the cycle.
- Path outside the workspace or invalid → readable error.

## Requirements *(mandatory)*

### Functional Requirements

**Understanding**

- **FR-001**: The Planner MUST analyze a request into a structured analysis: goal, kind of work (feature,
  bug fix, refactoring, migration, documentation, testing, analysis, other), targets (components, files,
  technologies, versions), constraints, assumptions, missing information and confidence.
- **FR-002**: The analysis MUST be produced by the LLM (Clarification Q1), validated against a schema; an
  invalid answer is retried once, then replaced by a rule-based interpretation marked low-confidence.
- **FR-003**: The Planner MUST identify missing information. Blocking gaps become **questions** (with
  suggested answers when the project context allows) and the result has status "needs clarification";
  non-blocking gaps become **assumptions** stated in the plan.
- **FR-004**: The Planner MUST accept answers to its questions and produce the completed plan.
- **FR-005**: Empty, meaningless or off-topic requests MUST be refused with an explanation.

**Context**

- **FR-006**: The Planner MUST be able to use the Project Model (read-only) of the project concerned:
  languages, frameworks, units, entry points, test and build commands, conventions (Clarification Q2).
- **FR-007**: Without project context the Planner MUST still produce a generic plan, with lower confidence.

**Planning**

- **FR-008**: The Planner MUST select a planning strategy from the kind of work; built-in strategies:
  feature, bug fix, refactoring, migration, documentation, and a general software-engineering strategy as
  default.
- **FR-009**: The Planner MUST decompose the work into tasks: identifier, title, description, kind (analyze,
  inspect, design, implement, migrate, configure, test, review, document, report), required capabilities,
  inputs/targets, expected output, whether it modifies the project, and its validation criteria.
- **FR-010**: The Planner MUST determine the required capabilities of each task and of the plan among the
  capabilities available to the agent (filesystem, code intelligence, terminal, git, project understanding,
  and any registered later), without depending on them.
- **FR-011**: The Planner MUST resolve dependencies between tasks (declared by the strategy and implied by
  kinds: e.g. implementation after design, tests after implementation, report last) and detect cycles and
  unknown references.
- **FR-012**: The Planner MUST order tasks (topological order, deterministic tie-break) and group tasks that
  could run in parallel into stages; it MUST identify the critical path.
- **FR-013**: The Planner MUST estimate, per task and for the plan: complexity level, duration range,
  confidence, and required capabilities, with the reasons.
- **FR-014**: The Planner MUST estimate risks (description, likelihood, impact, mitigation) from the kind of
  work and the context (e.g. breaking changes in migrations, no tests in the project, monorepo coupling).
- **FR-015**: Every task that modifies the project (files, state-changing commands, version control) MUST be
  marked as requiring approval; the plan MUST list the approvals needed (Clarification Q2).
- **FR-016**: The plan MUST contain validation steps and the expected result.
- **FR-017**: The Planner MUST validate every plan it produces (structure, acyclicity, references,
  approvals, capabilities, validation coverage) and MUST be able to validate a given plan.
- **FR-018**: The Planner MUST explain a plan in plain language.
- **FR-019**: The Planner MUST NOT execute anything: no tool call through the Tool Manager, no command, no
  file or repository modification. Its only side-effect-free input is reading the Project Model.

**Integration**

- **FR-020**: Tools `create_plan`, `analyze_request`, `estimate_complexity`, `validate_plan`, `explain_plan`
  MUST be registered in the Tool System.
- **FR-021**: The plan MUST be a versioned structured model usable in-process by the future Supervisor Agent;
  plans are addressable by an identifier for follow-up calls (explain, validate).

### Non-Functional Requirements

- **NFR-001 (Deterministic)**: given the same analysis and the same context, the plan (including its
  identifier) is identical; the LLM is called at temperature 0 and the same request is not re-interpreted
  within a session (cached interpretation).
- **NFR-002 (Extensible)**: a new strategy, task kind rule or risk rule is added by registering one class or
  table entry, without changing the Planner.
- **NFR-003 (Reusable)**: the planning core has no dependency on tools, capabilities, the graph or any
  provider other than the LLM abstraction; capabilities are known by name only.
- **NFR-004 (Explainable)**: every task, dependency, estimate and risk carries the reason it exists.
- **NFR-005 (Language-independent)**: no strategy or rule is specific to a programming language or
  framework; project specifics come from the Project Model.
- **NFR-006 (Performance)**: excluding the LLM call, a plan is built in under 1 second; plans are bounded
  (at most 60 tasks).
- **NFR-007 (Quality)**: type-checked, linted, unit-tested with a fake LLM; no network.

### Key Entities

- **Request analysis**: goal, kind of work, targets, constraints, assumptions, questions, confidence,
  interpreter used.
- **Question**: identifier, text, why it matters, suggested answers, blocking flag.
- **Plan context**: project summary used (type, languages, frameworks, units, commands) or none.
- **Task**: identifier, title, description, kind, capabilities, targets, depends on, modifies, requires
  approval, estimate, validation criteria, reason.
- **Task graph**: tasks and dependency edges; stages; critical path.
- **Estimate**: complexity, duration range, confidence, reasons.
- **Risk**: description, likelihood, impact, mitigation, related tasks.
- **Execution plan**: schema version, identifier, status (ready, needs clarification, invalid), request,
  analysis, strategy, goal, context, required capabilities, tasks (ordered), dependencies, stages, risks,
  approvals, validation steps, expected result, estimate, warnings.
- **Validation report**: valid flag, errors, warnings.

## Success Criteria *(mandatory)*

- **SC-001**: For the 5 kinds of work (feature, bug fix, refactoring, migration, documentation), 100% of the
  sample requests produce a valid plan with the expected step sequence.
- **SC-002**: 100% of ambiguous sample requests produce questions instead of a plan; with answers, a
  complete plan.
- **SC-003**: 0 actions executed and 0 files changed by planning in the whole test suite.
- **SC-004**: 100% of modifying tasks in produced plans require approval.
- **SC-005**: Re-planning the same request on the same project yields an identical plan.
- **SC-006**: Adding a strategy requires one class and one registration, proven by a test.

## Constraints

- Planning core in `app/planning/`; tools exposed through a thin capability (constitution I, III).
- The core MUST NOT import capabilities, tools, orchestration or OS providers (constitution I, II).
- No new runtime dependency.

## Risks

| Risk | Impact | Mitigation |
|---|---|---|
| LLM misunderstands the request | High | schema validation, questions when unsure, confidence, explanation for the developer |
| Non-determinism of the LLM | Medium | temperature 0, cached interpretation, deterministic planning after interpretation |
| Small local models produce invalid JSON | Medium | retry once, rule-based fallback, warning |
| Generic plans too vague | Medium | Project Model context, framework-aware inspection targets from the model |
| Plans grow too large | Low | bounded tasks, stages |

## Acceptance Criteria

- AC-1: The 5 tools are registered and work through the Tool Manager.
- AC-2: Feature, bug fix, migration, refactoring and documentation requests produce valid plans (tests).
- AC-3: Invalid requests, dependency resolution, scheduling and strategy selection are tested.
- AC-4: Architecture tests and Graphify prove the planning core does not depend on capabilities, tools,
  orchestration or OS providers, and that no planning code reaches the Tool Manager.
- AC-5: README documents the Planner Engine, strategies, execution plans, task graph and the integration
  with the future Supervisor Agent.
- AC-6: Existing tests keep passing; ruff, format and mypy strict pass.

## Assumptions

- The configured LLM provider (Ollama by default) is used; tests use a fake model.
- The plan is written in English; the request may be in any language (the LLM translates the goal).
- Execution, approval prompts and progress tracking belong to the Supervisor sprint; this sprint only marks
  what needs approval.
- Durations are rough ranges for an AI agent working with a developer, not human-day estimates.

## Clarifications

### Session 2026-11-30

- Q1: How does the Planner understand requests? → A: the **LLM** understands what the user wants and **asks
  questions** when information is missing (rule-based interpretation only as a safety fallback).
- Q2: May the Planner read the project? → A: yes, it has access to all project information (Project Model,
  read-only); any step that **modifies** something must be **approved by the developer** before it is done
  ("it reads; if it wants to change, it asks; if the user says OK, it changes").
- Q3: Review gate? → A: stop after the specification and diagrams for the owner's approval before coding.
