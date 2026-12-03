# Contracts: Supervisor Agent

## Wiring (composition root)

```python
registry = AgentRegistry(bus=runtime.events)
for agent in discover_agents("app.agents", build=lambda profile, prompt: ToolLoopSpecialist(profile, prompt, llm, ...)):
    registry.register(agent)
supervisor = SupervisorAgent(registry, selector=CompositeSelector([RuleSelector(), LLMSelector(llm), FallbackSelection()]),
                             bus=runtime.events, reporter=SupervisorReporter(llm), ...)
runtime.dispatcher.register(supervisor)                         # TaskHandler "supervisor"
runtime.hooks.register(HookPoint.AFTER_PLANNING, supervisor.review_plan)
# response writer = supervisor.reporter (an AgentRuntime constructor argument)
```

## Agent Registry

| Method | Returns |
|---|---|
| `register(agent)` / `unregister(name)` | publishes `AgentRegistered` / `AgentUnregistered` |
| `get(name)` | `SpecialistAgent` (`AgentNotFound`) |
| `profiles()` | `list[AgentProfile]` |
| `capabilities()` | `dict[str, list[str]]` capability → agents |
| `discover(kind=None, capabilities=(), modifies=None)` | `list[Candidate]` scored, best first |

## Selection strategy

```python
class SelectionStrategy(Protocol):
    name: str

    async def select(
        self, task: WorkTask, candidates: list[Candidate], context: ExecutionContext
    ) -> Selection | Skip: ...
```

`CompositeSelector(strategies)` asks each in turn; the first `Selection` wins; a `Skip(reason)` passes to the next strategy.

## Specialist contract

```python
class SpecialistAgent(Protocol):
    profile: AgentProfile

    async def run(
        self, assignment: Assignment, context: ExecutionContext, tools: ToolInvoker
    ) -> AgentResult: ...
```

New agent = a package in `app/agents/` with `PROFILE = AgentProfile(...)` and `PROMPT = "..."`.

## Monitoring

`supervisor.monitor.snapshot(execution_id) -> MonitorSnapshot`; events on `runtime.events`
(`subscribe(AgentAssigned, ...)`), stored in the execution history.
