# Quickstart: validate the Architect Agent

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
uv run python scripts/run_request.py "analyse the architecture of this project"
uv run python scripts/run_request.py "design how to add rate limiting to the MCP manager"
ls ~/.local/share/ai-software-engineer/reports/*/
```

Expected:

- the Supervisor gives analyze/design tasks to the architect;
- the report lists the components (`app.runtime`, `app.mcp`, …), cycles if any, hubs, public API, smells
  with evidence, patterns (Registry, Adapter, Facade, Middleware…), coverage;
- a design task gives impacted components and their dependents, an ordered sequence, rollback, risks,
  acceptance criteria and a complexity estimate with reasons;
- the Markdown report is saved under `~/.local/share/ai-software-engineer/reports/<project-id>/`, and
  `git status` shows no change in the project.

Architecture validation:

```bash
graphify update .
$(cat graphify-out/.graphify_python) specs/009-architect-agent/graphify/validate_design.py --phase implemented
```
