# Quickstart: validate the Memory Engine

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
uv run python scripts/test_tools.py memory     # remember, recall, compress, summarize (Ollama + nomic-embed-text)
```

Expected:

- recall ranks the stored decision first;
- a 100-message conversation is compressed to one summary plus the 20 recent messages;
- a stored API key appears as `[REDACTED]`;
- memories persist in `~/.local/share/ai-software-engineer/memory/memory.db`.

Architecture validation:

```bash
graphify update .
$(cat graphify-out/.graphify_python) specs/005-memory-engine/graphify/validate_design.py --phase implemented
```
