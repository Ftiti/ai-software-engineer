# Tool Contracts: Knowledge Engine

All tools read the project only; the index lives outside it (`KNOWLEDGE_INDEX_DIR`).

| Tool | Input | Output |
|---|---|---|
| `index_project` | `path` (default `.`) | `IndexReport`; `complete=false` means the time budget was reached: call again to continue |
| `search_knowledge` | `query` (required), `k` (default `KNOWLEDGE_TOP_K`), `mode` (`hybrid` \| `semantic` \| `keyword`), `kinds`, `languages`, `units`, `path_prefix`, `path` (project, default `.`) | `SearchResponse` |
| `retrieve_context` | `query`, `k`, `max_chars` (default `KNOWLEDGE_CONTEXT_CHARS`), filters, `path` | `ContextBlock` |
| `rebuild_index` | `path` | `IndexReport` (index dropped, then rebuilt) |

Errors (readable `ToolResult` errors): `"The project is not indexed yet: call index_project first"`, `"The
embedding provider 'ollama' is unavailable: ..."`, `"The query is empty"`, path outside the workspace.

## In-process contract (Planner, Supervisor, agents)

```python
engine: KnowledgeEngine  # built by the composition root
await engine.index(".")
response = await engine.search(
    "how are tools registered?", k=5, filters=SearchFilters(kinds=["documentation"])
)
context = await engine.retrieve_context("tool registration", max_chars=4000)
```
