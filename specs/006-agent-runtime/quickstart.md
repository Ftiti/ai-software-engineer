# Quickstart: validate the Agent Runtime

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
uv run python scripts/run_request.py "explain how the tool manager executes a tool"   # read-only plan
uv run python scripts/run_request.py "add a docstring to scripts/test_agent.py"       # waits for approval
```

Expected:

- events printed in order: request started → memory loaded → knowledge retrieved → plan created → task
  started → tool executed … → execution finished;
- a modifying task asks for approval; answering `n` skips it and its dependants;
- the execution and its events are in `~/.local/share/ai-software-engineer/runtime/runtime.db`;
- `--history default` lists it; a waiting execution can be resumed with `--resume <id>` after restarting.

Use a model that supports tool calls for the tool loop, e.g. `RUNTIME_LLM_MODEL=llama3.1:8b` with Ollama.

Architecture validation:

```bash
graphify update .
$(cat graphify-out/.graphify_python) specs/006-agent-runtime/graphify/validate_design.py --phase implemented
```
