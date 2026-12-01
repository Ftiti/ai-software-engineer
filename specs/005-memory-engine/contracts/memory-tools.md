# Tool Contracts: Memory Engine

| Tool | Input | Output |
|---|---|---|
| `remember` | `content` (required), `type` (`project` default; `long_term`, `session`, `working`), `kind` (`decision`, `fact`, `preference`, `note`, `task`), `tags`, `importance`, `subject` (supersedes the previous decision on the same subject), `path` (project, default `.`) | `MemoryItem` (secrets redacted) |
| `recall` | `query`, `types`, `kinds`, `tags`, `k`, `path` | `RecallResult` (ranked hits with score parts and reasons) |
| `forget` | `id` | `{id, deleted: true}` |
| `summarize_memory` | `type` (`conversation` default), `path` | `Summary` |

Conversation messages are recorded by the orchestration (agent-loop sprint) through
`engine.record_message(...)`, not by the LLM.

## In-process contract (agents, orchestration)

```python
memory: MemoryEngine  # built by the composition root
await memory.record_message(session="s1", project=pid, role="user", content="Add JWT auth")
await memory.remember(NewMemory(content="We use PostgreSQL", type="project", kind="decision", scope=pid))
hits = await memory.recall(MemoryQuery(text="which database?", scopes=[pid]))
context = await memory.context("implement login", session="s1", project=pid, max_chars=4000)
```
