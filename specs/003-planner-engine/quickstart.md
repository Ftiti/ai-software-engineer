# Quickstart: validate the Planner Engine

## 1. Quality gates

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
```

Expected: all green; `tests/unit/planning/` covers feature, bug fix, migration, refactoring,
documentation, invalid requests, dependency resolution, scheduling, strategy selection (fake LLM).

## 2. Plans on this repository (real LLM, e.g. Ollama)

```bash
uv run python scripts/test_tools.py planning
```

Expected:

- `create_plan "add a cache to the tool manager"` → a feature plan; tests use `uv run pytest`;
  modifying tasks require approval;
- `create_plan "migrate to the latest version"` → `needs_clarification` with a question;
- `explain_plan` → a short text;
- the repository is unchanged (`git status` clean).

## 3. Architecture validation (Graphify)

```bash
graphify update .
$(cat graphify-out/.graphify_python) specs/003-planner-engine/graphify/validate_design.py --phase implemented
```
