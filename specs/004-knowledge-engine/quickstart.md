# Quickstart: validate the Knowledge Engine

## 1. Install the vector stores (Q1) and run the gates

```bash
uv sync --extra chroma --extra qdrant
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
```

Tests use deterministic fake embeddings and the real Chroma and Qdrant in temporary folders; no network.

## 2. Index and search this repository (Ollama `nomic-embed-text`)

```bash
ollama pull nomic-embed-text   # once
uv run python scripts/test_tools.py knowledge
```

Expected:

- `index_project` reports documents indexed (README, specs, source) and skipped files with reasons;
  call it again while `complete` is false;
- `search_knowledge "how are tools registered?"` ranks `app/tools/registry.py` / the README's "Tool system"
  section first;
- a second `index_project` computes 0 embeddings;
- the repository is unchanged; the index is in `~/.cache/ai-software-engineer/knowledge/`.

## 3. Switch the vector store

```bash
KNOWLEDGE_VECTOR_STORE=qdrant uv run python scripts/test_tools.py knowledge
```

## 4. Architecture validation (Graphify)

```bash
graphify update .
$(cat graphify-out/.graphify_python) specs/004-knowledge-engine/graphify/validate_design.py --phase implemented
```
