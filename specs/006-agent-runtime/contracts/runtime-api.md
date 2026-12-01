# Contracts: Agent Runtime

## In-process API (front-ends, the future Supervisor)

```python
runtime: AgentRuntime = await build_runtime(settings)  # composition root

result = await runtime.submit("add a /health endpoint", session="s1", path=".")
# result.state == "waiting", result.pending_approvals == [ApprovalRequest(task_id="T03", action=...)]

result = await runtime.resume(result.execution_id, approvals={"T03": True})
# result.state == "completed", result.response == "..."

result = await runtime.resume(execution_id, answers={"Q1": "PostgreSQL"})  # re-plans with the answers
await runtime.cancel(execution_id)  # -> cancelled
record = await runtime.get(execution_id)  # ExecutionRecord
summaries = await runtime.history(session="s1", limit=20)  # list[ExecutionSummary]
runtime.events.subscribe(ToolExecuted, handler)  # observe
```

## Ports (`app/runtime/ports.py`)

| Port | Method | Default adapter |
|---|---|---|
| `ContextSource` | `name`, `kind`; `async load(context) -> ContextPiece` (raise `SourceUnavailable` → warning) | `MemoryContextSource`, `KnowledgeContextSource` |
| `PlanSource` | `async plan(context) -> WorkPlan` | `PlannerPlanSource` |
| `TaskHandler` | `name`; `async run(task, context, tools: ToolInvoker) -> TaskOutcome` | `ToolLoopHandler` (`"tool_loop"`) |
| `ToolInvoker` | `specs(task) -> list[ToolSpec]`; `async call(task, request) -> ToolResult` (through middleware) | provided by the runtime |
| `ResponseWriter` | `async write(context, runs) -> str` | `LLMResponseWriter` → `TemplateResponseWriter` |
| `ExecutionStore` (defined in `providers/runtimestore/base.py`, like `MemoryRepository`: plain `StoredExecution` / `StoredEvent` records with JSON payloads, so the provider never imports the runtime) | `save`, `load`, `list`, `append_events`, `events`, `delete_older_than`, `close` | `SqliteExecutionStore`, `InProcessExecutionStore` |
| `ProjectIdentifier` | `async identify(path) -> str` | `WorkspaceProjectIdentifier` |
| `Middleware` | `async __call__(operation, call_next) -> Any` | 5 built-ins |
| Hook | `async (point, context) -> ExecutionContext \| None` (raise `Vetoed`) | none |

## CLI (`scripts/run_request.py`)

```bash
uv run python scripts/run_request.py "explain how tools are registered"
uv run python scripts/run_request.py "add a health endpoint" --session s1 --path .
#   prints events as they happen; asks "approve T03 (write app/health.py)? [y/N]"; prints the response
uv run python scripts/run_request.py --history s1
uv run python scripts/run_request.py --resume <execution_id>
```

No new tool is exposed to the LLM in this sprint: the runtime is what *runs* the LLM.
