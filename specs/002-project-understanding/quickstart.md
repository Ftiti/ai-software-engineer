# Quickstart: validate the Project Understanding Engine

## Prerequisites

`uv sync` done; run from the repository root.

## 1. Quality gates

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
```

Expected: everything green; `tests/unit/project/` covers every sample project of the spec.

## 2. Analyze this repository

```bash
uv run python scripts/test_tools.py project
```

Expected (abridged), on this repository: "A Python library, managed with uv."; languages Python first;
package manager `uv`; build tool `Hatch`; test framework `pytest` (`uv run pytest`); linter `Ruff`;
type checker `mypy`; conventions `line_length: 110`, naming `snake_case` functions / `PascalCase`
classes; `analyze_project` on `app/tools` climbs to the root and is served from the cache;
`analyze_project` on `../` is refused.

## 3. Through the tool manager

```python
from app.container import build_tool_manager
from app.tools import ToolRequest

manager = await build_tool_manager()
await manager.execute(ToolRequest(tool_name="detect_framework", arguments={"path": "."}))
await manager.execute(ToolRequest(tool_name="summarize_project", arguments={}))
await manager.execute(ToolRequest(tool_name="analyze_code", arguments={}))  # renamed code intelligence tool
```

## 4. Architecture validation (Graphify)

```bash
graphify update .
$(cat graphify-out/.graphify_python) specs/002-project-understanding/graphify/validate_design.py --phase implemented
```

Expected: `OK`. See [graphify/validation.md](graphify/validation.md).

## 5. Error behaviour

| Request | Expected |
|---|---|
| `analyze_project {"path": "missing"}` | tool error: not a project folder |
| `analyze_project {"path": "../"}` | tool error: outside the workspace |
| `analyze_project {"path": "README.md"}` | tool error: not a directory |
| empty folder | model with `type: unknown` and a warning |
