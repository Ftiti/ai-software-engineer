# Implementation Plan: Supervisor Agent

**Branch**: `008-supervisor-agent` (work on `main`) | **Date**: 2026-12-03 | **Spec**: [spec.md](spec.md)

## Summary

`app/agents/supervisor/` orchestrates specialized agents inside the Agent Runtime:

- **Plan review**: it reviews the plan through the `after_planning` hook and assigns an agent to every task.
- **Delegation**: it runs each task as the Runtime's `supervisor` task handler:
  - selection: rules, then the LLM;
  - delegation with a deadline and cancellation;
  - completion validation;
  - safe retries.
- **Report**: it writes the final execution report as the Runtime's response writer.
- **Agents**: the specialized agents (Architect, Coder, Tester, Reviewer) share one contract
  (`app/agents/base/specialist.py`). They are found by scanning their packages, reuse the Runtime's tool
  loop with their own instructions and permissions, and are kept in an `AgentRegistry`.
- **Events**: monitoring events go on the Runtime's bus and into its history.

Decisions: [research.md](research.md). Diagrams: [diagrams.md](diagrams.md), validated in
[graphify/validation.md](graphify/validation.md).

## Technical Context

**Language/Version**: Python 3.12, `mypy --strict`

**Primary Dependencies**: none new. The Runtime (ports, tool loop, events), `LLMProvider` and the tool
system.

**Storage**: none. Events and the report go to the Runtime's history.

**Testing**: fake agents, a fake LLM, the real Runtime with fake plan sources, the real tool loop with a
scripted chat model. No network.

**Performance Goals**: Supervisor overhead under 10 ms per task, excluding the agents.

**Constraints**:

- the Supervisor imports no specific agent, capability, MCP or engine;
- agents never import the Supervisor;
- the Runtime never imports agents.

**Scale/Scope**:

- 11 supervisor files;
- 1 shared contract;
- 4 agent packages;
- about 9 test files.

## Constitution Check

**PASS (no amendment).**

| Principle | How the design complies | Status |
|---|---|---|
| I. Layers & DI | Agents depend on the Runtime's ports and the tool system; the Runtime does not depend on agents. The registry receives agents built by the composition root, and the Supervisor creates none. | PASS |
| II. OS isolation | No OS access in agents (architecture test). | PASS |
| III. Tools as the only gateway | Agents act only through the Runtime's toolbox over `ToolManager`; the Supervisor uses no tool. | PASS |
| IV. Secure by default | Approvals stay in the Runtime. Read-only agents get read-only tools only. Modifying tasks are never retried automatically. The Supervisor never writes. | PASS |
| V. Tests | Fake agents and LLM; the real Runtime and tool loop. | PASS |
| VI. Reuse | Scheduler, approvals, cancellation, history, events and the tool loop are the Runtime's; the agents reuse the tool loop. | PASS |

## Project Structure

```text
app/agents/
├── base/specialist.py      # NEW: AgentProfile, Assignment, AgentResult, SpecialistAgent, ToolLoopSpecialist, AgentToolbox
├── base/discovery.py       # NEW: discover_agents(package, build) — scans packages declaring PROFILE
├── architect/  coder/  tester/  reviewer/     # __init__.py (PROFILE), prompts.py (PROMPT)
└── supervisor/
    ├── __init__.py
    ├── agent.py        # SupervisorAgent: review_plan (hook), run (task handler), report (response writer)
    ├── registry.py     # AgentRegistry: register, unregister, get, discover (scored), capabilities, events
    ├── selector.py     # SelectionStrategy; RuleSelector, LLMSelector, FallbackSelection, CompositeSelector
    ├── dispatcher.py   # Dispatcher: assignment -> agent, deadline, cancellation, crash containment
    ├── monitor.py      # ExecutionMonitor: per-execution snapshot; publishes supervisor events
    ├── coordinator.py  # Coordinator: one task: select -> dispatch -> validate -> retry policy
    ├── scheduler.py    # AgentSlots (per-agent concurrency), Deadline (shared task budget), plan assignment pass
    ├── reporter.py     # ExecutionReport builder; SupervisorReporter (LLM narrative + factual table, template fallback)
    ├── prompts.py      # selection prompt, report prompt
    ├── schemas.py      # Selection, TaskRecord, AttemptRecord, ExecutionReport, supervisor events
    └── exceptions.py

app/runtime/handlers/tool_loop.py   # system_prompt parameter (agents' instructions)
app/runtime/events.py               # register_event_type (supervisor events stored typed)
app/container.py                    # build_supervisor(); wired into build_runtime when SUPERVISOR_ENABLED
app/config/settings.py, .env.example, README.md, scripts/run_request.py (prints supervisor events)

tests/unit/agents/
├── conftest.py            # fake agents, plans, runtime with the supervisor
├── test_registry.py       # register, unregister, discovery by scanning, scoring, capabilities
├── test_selector.py       # rules, ties -> LLM, none -> LLM, invalid LLM -> fallback, custom strategy
├── test_dispatcher.py     # deadline, cancellation, crash containment, per-agent slots
├── test_coordinator.py    # validation, retries (transient, other agent, modifying never), budget
├── test_monitor.py        # snapshot, events, typed history
├── test_reporter.py       # structure, text, LLM fallback
├── test_specialists.py    # profiles, prompts, read-only toolbox, tool loop reuse
└── test_supervisor.py     # end to end through the Runtime: bug-fix scenario, approvals kept, failures
tests/unit/test_architecture.py     # supervisor decoupling rules
```

## Implementation Phases

1. **Contract**: specialist contract, discovery, the four agent packages, the tool loop's `system_prompt`.
2. **Supervisor core**:
   - schemas, exceptions;
   - registry, selector;
   - scheduler (slots, deadline);
   - dispatcher, monitor, coordinator, reporter;
   - agent facade.
3. **Runtime wiring**: `register_event_type`, container, settings, CLI events.
4. **Polish**:
   - architecture tests;
   - README;
   - Graphify `--phase implemented`;
   - real run;
   - gates.

## Complexity Tracking

| Addition | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| `base/specialist.py` contract | decouple the Supervisor from agents (both directions) | a contract inside `supervisor/` would make agents depend on the Supervisor |
| supervisor events as `RuntimeEvent`s | one bus, one history | a separate bus would need its own storage |
| `AgentSlots` / deadline in `scheduler.py` | per-agent limits and a shared budget across retries | the Runtime's waves know nothing about agents |
