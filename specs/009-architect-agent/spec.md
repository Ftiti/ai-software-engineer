# Feature Specification: Architect Agent

**Feature Branch**: `009-architect-agent` (work happens on `main`; the spec directory name is independent)

**Created**: 2026-12-03

**Status**: Draft, awaiting the owner's approval (Clarification Q4)

**Input**: User description: "Sprint 15 — Architect Agent. A production-ready Architect Agent that analyses a
software project and designs implementation strategies: understand the project, analyse the existing
architecture (structure, module boundaries, dependency graph, public APIs, configuration, testing strategy,
build system, framework conventions), identify impacted components, detect dependencies, design patterns and
architectural smells, propose refactoring and implementation strategies, migration and rollback strategies,
risk analysis, acceptance criteria, estimate complexity, and produce architecture reports and technical design
documents. It reuses the Knowledge Engine, Project Understanding and Code Intelligence, works under the
Supervisor, and never modifies source code." (The request was cut after "Deliverables"; tests, README and
Graphify diagrams follow the previous sprints.)

## User Scenarios & Testing *(mandatory)*

The users are the developer (who reads the design before approving changes) and the Supervisor and the
other agents (the Coder implements from the design; the Tester and Reviewer check against its acceptance
criteria).

### User Story 1 - An architecture report for any project (Priority: P1)

Asked to analyse a project, the Architect produces an Architecture Report:

- **Structure**: units, languages, frameworks, architecture style, layers and module boundaries.
- **Dependency analysis**: components, dependencies between them, cycles, the most depended-on modules,
  external libraries.
- **Public APIs**: the most used modules and their public symbols.
- **Project setup**: configuration, testing strategy, build system and framework conventions.
- **Patterns and smells**: design patterns found, and architectural smells with evidence and a refactoring
  suggestion.
- **Coverage**: what could not be analysed and why.

**Why this priority**: every design starts from an accurate picture of the existing system.

**Independent Test**: run the analysis on a sample project with a known cycle, a very large module and no
tests; check the report finds them with evidence.

**Acceptance Scenarios**:

1. **Given** a Python project, **Then** the dependency graph, cycles, hubs and large modules come from the
   code itself (Code Intelligence).
2. **Given** a project in a language Code Intelligence does not parse yet, **Then** the structural analysis
   (Project Model) is still complete, and the report says which detailed analyses were not possible (Q3).
3. **Given** the same project twice with nothing changed, **Then** the facts of the report are identical:
   the analysis is deterministic (Q1).

---

### User Story 2 - A technical design for a change (Priority: P1)

For a task ("design JWT authentication", "how to split the planner module"), the Architect identifies the
impacted components (from the task, the knowledge search and reverse dependencies) and designs the change.
The Technical Design contains:

- the architecture proposal;
- the implementation strategy: an ordered sequence, dependencies first;
- a migration strategy when needed, and a rollback strategy;
- a risk analysis;
- acceptance criteria;
- a complexity estimate with reasons.

The LLM writes the proposal from the facts. When the LLM is slow or unavailable, a template built from the
same facts is used (Q1).

**Independent Test**: a design task on the sample project with a fake LLM, then with a failing LLM; check
every section is present, the impacted components include the reverse dependencies, and the estimate gives
reasons.

---

### User Story 3 - The design is kept and shared (Priority: P2)

The report goes back to the Supervisor (in the final report and the history). A Markdown copy is saved
outside the project, and the key decisions and risks are remembered as project memories, so the Coder and
later sessions can use them (Q2). Nothing in the project changes.

**Independent Test**: run a design task; check the document is saved under the documents folder, the
decisions are in project memory, and no project file changed.

### User Story 4 - Under the Supervisor (Priority: P2)

The Supervisor gives analysis, inspection and design tasks to the Architect. The Architect receives the tools
of its own capabilities (project understanding, code intelligence, knowledge, memory, documents), in
read-only mode. Its result is validated and reported like any agent's.

### Edge Cases

- Knowledge not indexed, or the memory unavailable → those parts are skipped with a coverage note.
- A very large project → the dependency graph is capped; the report says so.
- No task details (a bare "analyse the project") → a full report with no impact section.
- The LLM returns an invalid design → the template design is used, with a warning.
- A tool is not offered (capability disabled) → the corresponding analysis is reported as not available.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The Architect MUST analyse:
  - project structure, module boundaries, the dependency graph and public APIs;
  - configuration, testing strategy, build system and framework conventions.

  It uses Project Understanding, Code Intelligence and the Knowledge Engine through tools only.
- **FR-002**: It MUST detect dependencies (internal and external), cycles, design patterns and architectural
  smells, each with evidence and a refactoring suggestion.
- **FR-003**: It MUST identify the components impacted by a task, including the modules that depend on them.
- **FR-004**: It MUST produce:
  - an implementation strategy, ordered by dependencies;
  - an architecture proposal;
  - a migration strategy, when relevant;
  - a rollback strategy;
  - a risk analysis and acceptance criteria.
- **FR-005**: It MUST estimate complexity (level, effort range, confidence, reasons) from the facts.
- **FR-006**: It MUST produce an Architecture Report and a Technical Design as Markdown documents. It saves
  them outside the project and remembers the key decisions and risks in project memory (Q2).
- **FR-007**: It MUST NOT modify the project: only read-only tools; writing tools are never offered or
  executed.
- **FR-008**: The analysis MUST be deterministic for the same project. Only the proposal's wording comes
  from the LLM, with a template fallback.
- **FR-009**: It MUST work on every project. Detailed code analyses depend on the languages Code
  Intelligence parses, and the report MUST state its coverage (Q3).

### Non-Functional Requirements

- **NFR-001 (Decoupling)**: the Architect uses capabilities only through tools; it imports no capability,
  engine, MCP or Supervisor module (architecture tests, Graphify).
- **NFR-002 (Reuse)**: the platform's engines are reused through their tools; one new read-only tool gives
  the project-wide dependency graph from the existing Code Intelligence index.
- **NFR-003 (Performance)**: analysis (excluding the LLM) under 5 s for a 300-module project; under 10 tool
  calls per task.
- **NFR-004 (Quality)**: tested on sample projects with a fake LLM; no network.

### Key Entities

- **Architecture facts**: structure, units, frameworks, style, layers, configuration, tests, build,
  conventions, dependency graph, external libraries, knowledge passages, coverage notes.
- **Dependency analysis**: components, edges, cycles, fan-in/fan-out, instability, hubs, public API.
- **Smell**: kind, severity, location, evidence, suggestion.
- **Pattern**: name, where, evidence.
- **Impact**: seeds, impacted components, reverse dependencies, blast radius.
- **Technical design**: proposal, decisions, implementation sequence, migration, rollback, risks, acceptance
  criteria, complexity.
- **Architecture report**: all of the above, rendered as Markdown, with the saved document's location.

## Success Criteria *(mandatory)*

- **SC-001**: On the sample projects:
  - 100% of the planted cycles, very large modules and missing-test situations are reported, with
    evidence;
  - 0 smell is reported without evidence.
- **SC-002**: Every design contains the 7 design sections, even with the LLM unavailable.
- **SC-003**: 0 project file changed by the Architect in the test suite.
- **SC-004**: Identical facts on two runs over an unchanged project.
- **SC-005**: The impacted components of a task include every module that directly imports an impacted
  module.

## Constraints

- Constitution III: agents act only through tools. Constitution II: saving documents is a file write, so it
  goes through a provider (amendment in plan.md).

## Assumptions

- The Planner's task kinds route `analyze`, `inspect` and `design` tasks to the Architect (Sprint 14).
- Effort estimates are indicative, given with a range and a confidence.

## Clarifications

### Session 2026-12-03

- Q1: How does the Architect analyse? → A: hybrid: deterministic fact gathering with read-only tools and
  rule-based analysis; the LLM writes the design from the facts, with a template fallback.
- Q2: Where do the documents go? → A: in the report to the Supervisor (and the history), a Markdown copy
  outside the project (`~/.local/share/ai-software-engineer/reports/`), and key decisions and risks in project
  memory.
- Q3: Languages? → A: structural analysis for every project; detailed dependencies and smells where Code
  Intelligence understands the language (Python today); the report states its coverage.
- Q4: Review gate? → A: stop after the specification and diagrams for approval before coding.
