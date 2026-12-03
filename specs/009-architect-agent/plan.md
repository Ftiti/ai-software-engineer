# Implementation Plan: Architect Agent

**Branch**: `009-architect-agent` (work on `main`) | **Date**: 2026-12-03 | **Spec**: [spec.md](spec.md)

## Summary

`app/agents/architect/` becomes a real Architect. It runs a deterministic pipeline:

1. gather facts with read-only tools: Project Model, a new project-wide `dependency_graph` tool of Code
   Intelligence, knowledge, memory;
2. analyse dependencies, cycles, metrics and the impact of the task;
3. detect smells and patterns;
4. estimate complexity;
5. build the strategy: sequence, migration, rollback, risks, acceptance criteria.

The LLM then writes the architecture proposal, with a template fallback.

The reporter renders the Architecture Report and the Technical Design in Markdown, saves them outside the
project through a new `documents` capability, and remembers the key decisions and risks with the `remember`
tool.

The Supervisor now equips each task with its agent's capabilities. Agent packages may provide their own
factory.

Decisions: [research.md](research.md). Diagrams: [diagrams.md](diagrams.md), validated in
[graphify/validation.md](graphify/validation.md).

## Technical Context

**Language/Version**: Python 3.12, `mypy --strict`

**Primary Dependencies**: none new.

**Storage**: Markdown documents in `~/.local/share/ai-software-engineer/reports/<project-id>/` (Q2); project
memory.

**Testing**:

- sample projects in `tmp_path`, with a planted cycle, a god module, a hub and no tests;
- the real tools through a real `ToolManager`;
- a fake LLM, and a failing LLM;
- real document files in `tmp_path`.

**Performance Goals**: analysis under 5 s for 300 modules (excluding the LLM); at most 6 tool calls per
task.

**Constraints**:

- the Architect imports no capability, engine, MCP, Supervisor or provider other than LLM;
- it reaches facts only through tools.

**Scale/Scope**:

- 11 architect files, 1 new tool, 1 capability (2 tools), 1 provider;
- small changes to the Supervisor and to agent discovery;
- about 10 test files.

## Constitution Check

**PASS with one proposed amendment.**

| Principle | How the design complies | Status |
|---|---|---|
| I. Layers & DI | The Architect depends on the agent contract and the Runtime's ports, and receives its LLM and settings from the factory. The `documents` capability is wired by the composition root. | PASS |
| II. OS isolation | Document files are written only by `providers/documents/`, added by the amendment and enforced by test. | PASS **after amendment** |
| III. Tools as the only gateway | Every fact comes from a tool, documents are saved with a tool, and decisions are remembered with a tool. | PASS |
| IV. Secure by default | Read-only only; documents go outside the project, owner-only and redacted. The project never changes. | PASS |
| V. Tests | Sample projects, real tools, a fake LLM, real document files. | PASS |
| VI. Reuse | Project Understanding, the Code Intelligence index (no re-parsing), Knowledge, Memory (tools and `Redactor`), the agent contract and the Supervisor. | PASS |

### Proposed constitution amendment (needs approval with this plan)

- **1.4.0 → 1.5.0 (MINOR)**: principle II adds "`providers/documents/` for documents the platform writes
  outside the project (reports, designs)".

## Project Structure

```text
app/agents/architect/
├── __init__.py          # PROFILE, PROMPT, build_agent
├── agent.py             # ArchitectAgent: the pipeline (implements SpecialistAgent)
├── analyzer.py          # FactGatherer: tools -> ArchitectureFacts (+ coverage notes)
├── dependency_analyzer.py  # components, edges, SCC cycles, fan-in/out, instability, public API, impact
├── smell_detector.py    # smells (with evidence and suggestion) and patterns
├── estimator.py         # complexity from facts and impact
├── strategist.py        # sequence, migration, rollback, risks, acceptance criteria
├── designer.py          # LLM proposal (JSON), template fallback
├── reporter.py          # Markdown report + technical design; save_document; remember
├── prompts.py           # PROMPT (agent role), DESIGN_PROMPT
├── schemas.py           # ArchitectureFacts, DependencyAnalysis, Smell, Pattern, Impact, Estimate, Strategy, TechnicalDesign, ArchitectureReport
└── exceptions.py

app/agents/base/specialist.py, discovery.py   # AgentBuildContext; packages may declare build_agent
app/agents/supervisor/agent.py                # review_plan equips tasks with their agent's capabilities
app/capabilities/code_intelligence/           # dependency_graph tool (+ schemas, service method)
app/capabilities/documents/                   # NEW: save_document, list_documents (read_only: outside the project)
app/providers/documents/                      # NEW: DocumentStore (filesystem outside the project, 0700/0600)
app/container.py, app/config/settings.py, .env.example, README.md, .specify/memory/constitution.md (1.5.0)

tests/unit/architect/
├── conftest.py               # sample projects (cycle, god module, hub, no tests), real tools, fake LLM
├── test_dependency_analyzer.py   # components, cycles, metrics, public API, impact (SC-005)
├── test_smell_detector.py    # each smell with evidence, patterns, no false smell without data (SC-001)
├── test_estimator.py         # levels, reasons, confidence with partial coverage
├── test_strategist.py        # dependency order, migration, rollback, risks, criteria
├── test_designer.py          # LLM JSON, invalid JSON, failure -> template (SC-002)
├── test_analyzer.py          # tool calls, coverage notes, determinism (SC-004)
├── test_reporter.py          # Markdown sections, saved document, remembered decisions
└── test_agent.py             # end to end through the Supervisor and the Runtime; no project change (SC-003)
tests/unit/documents/test_documents.py        # provider + tools: paths, permissions, redaction, limits
tests/unit/code_intelligence/test_dependency_graph.py
tests/unit/test_architecture.py               # architect decoupling; documents provider home
```

## Implementation Phases

1. **Setup**:
   - amendment, settings;
   - the `documents` provider and capability;
   - the `dependency_graph` tool;
   - `AgentBuildContext`, and the Supervisor's capability equipment.
2. **Analysis**: schemas, the analyzer (tools), the dependency analyzer, the smell detector.
3. **Design**: estimator, strategist, designer.
4. **Report**: the reporter (Markdown, save, remember) and the agent pipeline.
5. **Polish**:
   - architecture tests;
   - README;
   - Graphify `--phase implemented`;
   - real run (on this repository);
   - gates.

## Complexity Tracking

| Addition | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| `dependency_graph` tool | one call for the whole graph from the existing index | one call per file is slow and hits rate limits |
| `documents` capability + provider (+ amendment) | Q2 copy outside the project, through a tool, with the OS write in a provider | writing files from the agent breaks constitution II/III |
| `build_agent` factory hook | the Architect is not a generic tool-loop agent | a special case in the container couples it to one agent |
| capability equipment in `review_plan` | agents need their own tools (design tasks have none) | changing the Planner's capability defaults couples planning to agents |
