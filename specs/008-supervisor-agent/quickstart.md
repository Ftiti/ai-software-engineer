# Quickstart: validate the Supervisor Agent

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
RUNTIME_LLM_MODEL=llama3.1:8b RUNTIME_TASK_TIMEOUT=900 \
  uv run python scripts/run_request.py "explain how the ToolManager executes a tool"
```

Expected:

- `PlanReviewed` lists an agent per task (analysis tasks → architect, report → reviewer);
- each task shows `AgentAssigned`, `AgentStarted`, `AgentCompleted` (or `AgentFailed` and `TaskRetried`);
- the final response is the execution report with a table: task, agent, result, attempts, duration.

Architecture validation:

```bash
graphify update .
$(cat graphify-out/.graphify_python) specs/008-supervisor-agent/graphify/validate_design.py --phase implemented
```
