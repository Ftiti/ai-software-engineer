# AI Software Engineer Agent

An AI coding assistant, similar in concept to Claude Code or Cursor, that reads a codebase, plans changes, edits files, runs tests and reviews its own work.

It is built on:

- **LangGraph** for agent orchestration (stateful graphs, checkpoints, human-in-the-loop)
- **LangChain** for LLM and tool integration
- **Ollama** as the default local LLM, with OpenAI, Gemini and Groq available
- **MCP (Model Context Protocol)** as the main way to add tools

> **Status: Sprint 15.** The LangGraph engine runs end to end on a provider-independent LLM layer (Ollama, OpenAI, Gemini, Groq). The tool system (registry, manager, adapters) carries eight capabilities: safe filesystem access, code intelligence, safe command execution, safe Git operations, a project understanding engine that turns a repository into a reusable Project Model, a Planner Engine that turns a request into a validated execution plan (without executing anything), a Knowledge Engine that indexes the project and retrieves ranked, cited knowledge (hybrid search over Chroma or Qdrant, Ollama/OpenAI/Gemini embeddings), and a Memory Engine that remembers conversations, project decisions and preferences across sessions (five memory types, semantic recall, compression of long conversations). The **Agent Runtime** runs a request end to end: it gathers memory and knowledge, has it planned, asks the developer's approval before every change, runs each task with the tools the LLM chooses, and answers, with events, middleware and a resumable history. The **MCP layer** discovers external MCP servers (project file, personal folder) and keeps persistent, monitored sessions with them over stdio, HTTP or WebSocket; their tools join the tool system automatically, and the platform's own capabilities are served as MCP servers for other clients. The **Supervisor Agent** makes it multi-agent: it gives each task of the plan to the right specialized agent (Architect, Coder, Tester, Reviewer), monitors them, retries temporary failures safely and writes a consolidated report; it never changes a file itself. The **Architect Agent** analyses the project (structure, dependency graph, cycles, coupling, public API, smells, patterns) and designs changes (impacted components, ordered implementation sequence, migration, rollback, risks, acceptance criteria, complexity), saving its reports outside the project.

---

## Vision

A local-first engineering agent that:

1. Runs fully offline on a local model (Ollama), and can switch to a hosted model through configuration alone.
2. Gets its capabilities from MCP servers, so new tools need no change to agent code.
3. Starts as one agent and grows into a team of specialists (architect, coder, tester, reviewer) coordinated by a supervisor.
4. Understands large codebases through RAG and remembers context across sessions.

---

## Quick start

Requirements: [uv](https://docs.astral.sh/uv/). uv installs Python 3.12 automatically. For local inference, install [Ollama](https://ollama.com).

```bash
uv sync                           # install runtime and dev dependencies
cp .env.example .env              # adjust provider and model
ollama pull llama3.1:8b           # default local model (needs ~5.6 GiB free RAM)
uv run pytest                     # run the test suite
```

On a machine with less free memory, pull a smaller model (e.g. `ollama pull phi3`) and set `OLLAMA_MODEL=phi3:latest` in `.env`.

Hosted providers (OpenAI, Gemini, Groq) are optional extras. `uv sync` installs all of them for development; a production install picks only the one it needs:

```bash
uv sync --no-dev --extra openai   # or: --extra gemini, --extra groq
```

Try the agent end to end. The reply is streamed token by token (needs the configured provider running, e.g. Ollama):

```bash
uv run python scripts/test_agent.py                         # "Explain what you can do."
uv run python scripts/test_agent.py "Review this design..."  # custom prompt
```

Try the tool pipeline on this project (local tools plus the tools of every MCP server discovered; only reads, including requests the safety rules refuse):

```bash
uv run python scripts/test_tools.py
```

Run a request through the Agent Runtime (plan, supervisor and agents, approvals, tools, report). The tool loop needs a model that can call tools, e.g. `RUNTIME_LLM_MODEL=llama3.1:8b`:

```bash
uv run python scripts/run_request.py "explain how the ToolManager executes a tool"
uv run python scripts/run_request.py "add a docstring to scripts/test_agent.py"   # asks before changing
uv run python scripts/run_request.py --history default
```

Inspect MCP servers (declared in `mcp_servers.json` or `~/.config/ai-software-engineer/mcp.d/`), call their tools, or export the platform's own servers for Claude Desktop / Cursor:

```bash
uv run python scripts/mcp_servers.py servers
uv run python scripts/mcp_servers.py call echo_echo '{"text": "hello"}'
uv run python scripts/mcp_servers.py export
```

Quality checks:

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy
```

---

## Architecture

Dependencies point **inward**: agents depend on abstractions (`LLMProvider`, LangChain `BaseTool`, services), and only the `providers` layer knows about vendors.

```
┌──────────────────────────────────────────────────────────────┐
│  runtime/   AgentRuntime: lifecycle · scheduler · dispatcher │
│             events · hooks · middleware · history (ports)    │
├──────────────────────────────────────────────────────────────┤
│  orchestration/   LangGraph StateGraph · router              │
├──────────────────────────────────────────────────────────────┤
│  agents/          supervisor · architect · coder · tester ·  │
│                   reviewer          (prompts/ feeds these)   │
├───────────────────────────────┬──────────────────────────────┤
│  tools/                       │  memory/  (Memory Engine)    │
│   registry · manager ·        │  knowledge/                  │
│   adapters (local)            │  planning/                   │
│  mcp/  discovery · registry · │                              │
│   sessions · health · router  │                              │
├───────────────────────────────┤                              │
│  capabilities/                │                              │
│   filesystem                  │                              │
│   code_intelligence           │                              │
│   terminal                    │                              │
│   git                         │                              │
│   project (understanding)     │                              │
│   knowledge ─► app/knowledge/ │                              │
│   memory ─► app/memory/       │                              │
│   planning ─► app/planning/   │                              │
├───────────────────────────────┴──────────────────────────────┤
│  providers/   llm/  mcp/  filesystem/  terminal/  git/       │
│               embeddings/  vectorstore/  memorystore/        │
│               runtimestore/                                  │
├──────────────────────────────────────────────────────────────┤
│  config/   models/   utils/          (shared by all layers)  │
└──────────────────────────────────────────────────────────────┘
```

| Path | Responsibility |
|---|---|
| `app/config/` | Typed settings (`pydantic-settings`) loaded from the environment and `.env`. The only place that reads environment variables. |
| `app/providers/llm/` | `LLMProvider` abstraction (`invoke`, `stream`, `model_info`) plus Ollama, OpenAI, Gemini and Groq providers. `create_llm_provider()` picks one from `LLM_PROVIDER`. See [LLM providers](#llm-providers). |
| `app/container.py` | Composition root: the only place that creates the provider, the agent, the graph, the capabilities, the tool manager and the runtime (`build_runtime()`). |
| `app/runtime/` | Agent Runtime: runs every request through its lifecycle (context, memory, knowledge, plan, approvals, tasks, response). Only orchestrates; knows the engines through ports. See [Agent Runtime](#agent-runtime). |
| `app/capabilities/` | Domain features exposed to agents as tools plus usage instructions. `filesystem/`, `code_intelligence/`, `terminal/`, `git/`, `project/`, `knowledge/`, `memory/`, `documents/` and `planning/`. See [Filesystem capability](#filesystem-capability), [Code intelligence](#code-intelligence), [Terminal capability](#terminal-capability), [Git capability](#git-capability), [Project Understanding Engine](#project-understanding-engine), [Knowledge Engine](#knowledge-engine), [Memory Engine](#memory-engine) and [Planner Engine](#planner-engine). |
| `app/knowledge/` | Knowledge Engine core: loaders, chunker, indexer, retriever, ranking, caches, source ports. Imports no capability, tool or concrete provider. See [Knowledge Engine](#knowledge-engine). |
| `app/planning/` | Planner Engine core: request understanding, strategies, task graph, dependency resolution, scheduling, estimation, validation. Imports no capability, tool or OS provider; never executes. See [Planner Engine](#planner-engine). |
| `app/providers/filesystem/` | The only code that touches the operating system's filesystem. |
| `app/providers/terminal/` | The only code that starts operating-system processes. |
| `app/providers/git/` | Talks to the git executable, through the terminal provider. |
| `app/mcp/` | MCP layer: discovery, registry, persistent sessions, health, routing, authentication, transports, tool adapters and sync; `servers/` serves the platform's capabilities over MCP. No SDK import. See [MCP Integration](#mcp-integration). |
| `app/providers/mcp/` | The only home of the `mcp` SDK (constitution 1.4.0): `connector.py` (protocol sessions over stdio, streamable HTTP, SSE, WebSocket), `server.py` (serves tools as an MCP server), `config.py` (reads server files and the environment). |
| `app/providers/embeddings/` | `EmbeddingProvider` abstraction + Ollama, OpenAI, Gemini; factory by `KNOWLEDGE_EMBEDDING_PROVIDER`; the shared `EmbeddingService` (batching, concurrency, normalisation) used by knowledge and memory. |
| `app/providers/vectorstore/` | `VectorStore` abstraction + Chroma, Qdrant, in-memory; factory by `KNOWLEDGE_VECTOR_STORE`; the on-disk index. |
| `app/providers/documents/` | Writes the documents the platform produces (reports, designs) outside the project, owner-only. |
| `app/providers/runtimestore/` | `ExecutionStore` abstraction + SQLite and in-process stores: the runtime's execution history. |
| `app/providers/memorystore/` | `MemoryRepository` abstraction + SQLite (FTS5, WAL) and in-process repositories; the memory database. The only place that imports `sqlite3`. |
| `app/services/` | Reserved for future cross-capability services. No LLM code. (Project detection lives in `capabilities/project/`.) |
| `app/tools/` | Tool system: `interfaces.py` (contracts), `base.py` (`BaseTool`), `registry.py`, `manager.py`, `adapters/` (local; MCP tools are adapted by `app/mcp/tools.py`) and `local/echo.py` (demo tool). See [Tool system](#tool-system). |
| `app/agents/` | Agents. `base/` holds the chat `BaseAgent`, the specialized-agent contract (`specialist.py`) and agent discovery (`discovery.py`); `architect/`, `coder/`, `tester/`, `reviewer/` declare a profile and a prompt; `supervisor/` orchestrates them. See [Supervisor Agent](#supervisor-agent). |
| `app/orchestration/` | LangGraph engine: `state.py` (graph state), `nodes.py` (node factories), `router.py` (conditional edges), `graph.py` (wiring + composition root). Planning lives in `app/planning/`. |
| `app/memory/` | Memory Engine core: five memory types behind one interface, retriever, summarizers, compression, redaction, cache. Imports no capability, tool or concrete provider. See [Memory Engine](#memory-engine). |
| `app/prompts/` | Prompt templates, versioned separately from code. |
| `app/models/` | Shared Pydantic domain models, e.g. plans and task results (planned). |
| `app/utils/` | Small helpers with no dependencies. |

### Agent engine (Sprint 1)

```
user ──► graph.invoke / graph.stream({"messages": [HumanMessage]})
          │
        START
          │
        agent  ── create_agent_node(BaseAgent) ── BaseAgent.invoke(history)
          │                                         │  [SystemMessage, *history]
          │                                         ▼
          │                                       LLMProvider.invoke  ◄── injected by app/container.py
          │                                         │
          │      {"messages": [AIMessage(name=…)]} ◄┘   (appended by add_messages)
          │
   route_after_agent ──► END   (requests with tools run in the Agent Runtime, Sprint 12)
```

- `build_graph(agent)` only wires nodes. It never creates providers or agents; `app/container.py` does.
- The system prompt is added on each model call and never stored in state, so agents sharing one history keep their own instructions.
- Each agent reply carries `AIMessage.name`, so a shared multi-agent history stays attributable.
- Nodes support both `invoke` and `ainvoke` natively.
- `graph.stream(..., stream_mode="messages")` yields LLM tokens as they are generated, although nodes call `invoke`: LangGraph captures them through callbacks.

### Design rules

- **Nothing outside `providers/llm/` imports a vendor SDK.** Enforced by `tests/unit/test_architecture.py`.
- **Hosted vendor packages are optional extras** and are imported lazily, so an Ollama-only install never loads them.
- **All tool calls go through `ToolManager`.** Local and MCP tools share the `ToolAdapter` interface, so callers cannot tell them apart. The tool system knows no protocol: MCP adapters live in `app/mcp/`. The tool system does not depend on LangGraph.
- **Services hold no LLM logic** and can be tested without a model.
- **Only `app/providers/filesystem/` touches the OS filesystem** (`os`, `shutil`, `tempfile`...). Enforced by `tests/unit/test_architecture.py`.
- **Only `app/providers/terminal/` starts processes** (`subprocess`, `asyncio.create_subprocess_*`): the agent never talks to the OS shell. Enforced by `tests/unit/test_architecture.py`.
- **Git runs only through the Git capability**: only `capabilities/git/` uses `app/providers/git/`, which runs git through the terminal provider; the terminal refuses `git`. Enforced by `tests/unit/test_architecture.py` and the Graphify check in `specs/001-git-capability/`.
- **Code intelligence is language-independent outside `parsers/`**: no module but a parser imports a parsing library (`ast`...), and code is read only through `FilesystemService`. Enforced by `tests/unit/test_architecture.py`.
- **Settings are injected.** Constructors take a `Settings` object, which keeps tests hermetic.

---

## Configuration

All settings are environment variables (see [.env.example](.env.example)). Precedence: real environment variable > `.env` file > default in [settings.py](app/config/settings.py). Put only what you change, and every secret, in `.env`; it is git-ignored.

| Variable | Default | Notes |
|---|---|---|
| `LLM_PROVIDER` | `ollama` | `ollama` \| `openai` \| `gemini` \| `groq` |
| `LLM_TEMPERATURE` | `0.0` | 0.0–2.0, used by every provider unless overridden |
| `LLM_TIMEOUT` | unset | Request timeout in seconds; unset = no limit |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | |
| `OLLAMA_MODEL` / `OLLAMA_TEMPERATURE` | `llama3.1:8b` / unset | |
| `OPENAI_API_KEY` / `OPENAI_MODEL` / `OPENAI_TEMPERATURE` | – / `gpt-4o-mini` / unset | key checked only when OpenAI is used |
| `GOOGLE_API_KEY` / `GEMINI_MODEL` / `GEMINI_TEMPERATURE` | – / `gemini-2.0-flash` / unset | key checked only when Gemini is used |
| `GROQ_API_KEY` / `GROQ_MODEL` / `GROQ_TEMPERATURE` | – / `llama-3.1-8b-instant` / unset | key checked only when Groq is used |
| `TOOL_TIMEOUT` | `60` | Seconds per tool call |
| `FS_WORKSPACE_ROOT` | `.` | The only directory filesystem tools may access |
| `FS_READ_ONLY` | `false` | Refuse every modification |
| `FS_MAX_READ_BYTES` / `FS_MAX_WRITE_BYTES` | `1048576` | Size limits per file |
| `FS_MAX_LIST_ENTRIES` | `1000` | Entries returned by one listing (also bounds the files code intelligence analyzes; it reports `truncated`) |
| `FS_DENIED_PATTERNS` | `[".env", ".env.local", ".env.*.local", "*.pem", "*.key", "id_rsa*", "id_ed25519*"]` | No access at all, not even listing (JSON list) |
| `FS_PROTECTED_PATTERNS` | `[".git"]` | Readable, never modified |
| `FS_IGNORED_PATTERNS` | `[".git", ".venv", "node_modules", caches...]` | Skipped by recursive listings |
| `CODE_MAX_RESULTS` | `50` | Maximum symbols, imports or references returned by one code intelligence query |
| `TERMINAL_ENABLED` | `true` | Register the terminal tools |
| `TERMINAL_ALLOWED_COMMANDS` | `["python", "python3", "pytest", "ruff", "mypy", "make", "npm", "node", "composer", "php", "ls", "pwd", "echo"]` | Whitelist of program names (JSON list); `"*"` allows every program that is not denied |
| `TERMINAL_DENIED_COMMANDS` | `["git", "rm", "sudo", "curl", "ssh", "bash", "sh", "env", "npx", ...]` | Blacklist, always refused, even with `"*"` |
| `TERMINAL_ALLOWED_SUBCOMMANDS` | npm: `install`, `ci`, `test`, `run`...; composer: `install`, `update`, `test`... | JSON object: for these programs the first argument must be listed |
| `TERMINAL_DENIED_ARGUMENTS` | `["--exec*", "--upload-pack*", "--output*", ...]` | Arguments refused for every program (fnmatch) |
| `TERMINAL_DENIED_ENV` | `["PATH", "LD_*", "GIT_*", "PYTHONPATH", "NODE_OPTIONS", ...]` | Variables a command may not set |
| `TERMINAL_INHERITED_ENV` | `["PATH", "HOME", "USER", "LANG", ...]` | Host variables passed to commands; all others (API keys, tokens) are not |
| `TERMINAL_DEFAULT_TIMEOUT` / `TERMINAL_MAX_TIMEOUT` | `30` / `50` | Seconds. The max must stay below `TOOL_TIMEOUT` (checked at startup) |
| `TERMINAL_MAX_OUTPUT_BYTES` | `64000` | Per stream; longer output keeps its beginning and end |
| `TERMINAL_PYTHON` | `python3` | Interpreter used by `run_python`, `run_pytest` and `run_tests` |
| `GIT_ENABLED` | `true` | Register the Git tools |
| `GIT_ALLOW_PUSH` | `false` | `git_push` is offered to the agent only when true (never forced) |
| `GIT_PROTECTED_BRANCHES` | `[]` | Branches `git_push` refuses, e.g. `["main", "master"]` |
| `GIT_ALLOW_HOOKS` | `true` | Repository hooks run, like the project's Makefile; `false` disables them |
| `GIT_TIMEOUT` / `GIT_NETWORK_TIMEOUT` | `30` / `50` | Seconds for local / remote operations; both below `TOOL_TIMEOUT` (checked at startup) |
| `GIT_MAX_OUTPUT_BYTES` / `GIT_MAX_LOG_ENTRIES` | `64000` / `100` | Diff and show text returned to the agent; commits per log |
| `GIT_EXECUTABLE` | `git` | |
| `PROJECT_MAX_FILES` | `20000` | Files scanned by one project analysis; beyond, the model says it is partial |
| `PROJECT_IGNORED_PATTERNS` | `["vendor", "dist", "build", "out", "target", "coverage", ".next", "storage", "var", ...]` | Vendored or generated folders never scanned (in addition to `FS_IGNORED_PATTERNS`) |
| `PROJECT_MAX_KEY_FILE_BYTES` | `262144` | Larger manifests or configuration files are skipped with a warning |
| `PROJECT_CACHE_SIZE` | `8` | Analyzed projects kept in memory (LRU) |
| `PROJECT_CODE_INSIGHT` | `true` | Use code intelligence for application entry points and naming conventions |
| `PLANNING_USE_LLM` | `true` | The LLM understands requests; `false` = keyword rules only |
| `PLANNING_LLM_TIMEOUT` | `45` | Seconds to understand a request (retries included); beyond, rules take over. Must stay below `TOOL_TIMEOUT` (checked at startup) |
| `PLANNING_LLM_RETRIES` | `1` | Retries when the LLM's answer is not valid |
| `PLANNING_MAX_REQUEST_CHARS` | `4000` | Longer requests are truncated, with a warning |
| `PLANNING_MAX_TASKS` | `60` | A plan with more tasks is invalid |
| `PLANNING_PLAN_STORE_SIZE` | `32` | Plans kept for `explain_plan` / `validate_plan` by `plan_id` |
| `KNOWLEDGE_ENABLED` | `true` | Register the knowledge tools |
| `KNOWLEDGE_EMBEDDING_PROVIDER` / `KNOWLEDGE_EMBEDDING_MODEL` | `ollama` / provider default | `ollama` (`nomic-embed-text`), `openai` (`text-embedding-3-small`), `gemini` (`models/text-embedding-004`) |
| `KNOWLEDGE_EMBEDDING_TIMEOUT` | `40` | Seconds per embedding call; below `TOOL_TIMEOUT` (checked at startup) |
| `KNOWLEDGE_EMBEDDING_BATCH_SIZE` / `KNOWLEDGE_EMBEDDING_CONCURRENCY` | `8` / `1` | Texts per call; parallel calls. Small for a local CPU model; raise them for OpenAI or Gemini |
| `KNOWLEDGE_VECTOR_STORE` | `chroma` | `chroma` \| `qdrant` \| `memory` (`uv sync --extra chroma` / `--extra qdrant`) |
| `KNOWLEDGE_INDEX_DIR` | `~/.cache/ai-software-engineer/knowledge` | Where indexes are stored (owner-only), outside the project |
| `KNOWLEDGE_QDRANT_URL` | unset | A Qdrant server; unset = local mode in `KNOWLEDGE_INDEX_DIR` |
| `KNOWLEDGE_CHUNK_SIZE` / `KNOWLEDGE_CHUNK_OVERLAP` | `1500` / `200` | Characters per chunk / repeated between line windows |
| `KNOWLEDGE_MAX_FILE_BYTES` | `524288` | Larger files are skipped (listed in the report) |
| `KNOWLEDGE_INDEX_BUDGET` | `40` | Seconds of work per `index_project` call; a call can run one embedding batch past it, so it stays well below `TOOL_TIMEOUT`. Call again while `complete` is false |
| `KNOWLEDGE_TOP_K` / `KNOWLEDGE_MAX_TOP_K` | `8` / `50` | Default and maximum results |
| `KNOWLEDGE_CONTEXT_CHARS` | `6000` | Default size of a `retrieve_context` block |
| `KNOWLEDGE_MIN_SCORE` | `0.0` | Results below this final score are dropped |
| `MEMORY_ENABLED` | `true` | Register the memory tools |
| `MEMORY_DIR` | `~/.local/share/ai-software-engineer/memory` | Where `memory.db` lives (owner-only), outside the project |
| `MEMORY_BACKEND` | `sqlite` | `sqlite` \| `memory` (in-process, lost at exit) |
| `MEMORY_TTL_WORKING` / `_SESSION` / `_CONVERSATION` | `3600` / `604800` / `2592000` | Default lifetimes in seconds |
| `MEMORY_TTL_PROJECT` / `MEMORY_TTL_LONG_TERM` | `0` / `0` | `0` = never expires |
| `MEMORY_CONVERSATION_MAX_MESSAGES` / `MEMORY_CONVERSATION_KEEP_RECENT` | `60` / `20` | Compress a conversation above this many messages; keep the most recent ones |
| `MEMORY_SUMMARY_TIMEOUT` | `40` | Seconds for an LLM summary; beyond, the extractive summary is used. Below `TOOL_TIMEOUT` (checked at startup) |
| `MEMORY_SEMANTIC` | `true` | Embed memories (knowledge embedding provider and vector store) for semantic recall |
| `MEMORY_MAX_CONTENT_CHARS` | `8000` | Longer memories are truncated (flagged in their metadata) |
| `MEMORY_CONTEXT_CHARS` | `4000` | Default size of an agent's memory context |
| `MEMORY_TOP_K` / `MEMORY_MAX_TOP_K` | `8` / `50` | Default and maximum recall results |
| `MEMORY_PURGE_INTERVAL` | `600` | Seconds between automatic purges of expired memories |
| `MEMORY_WEIGHTS` | `{"semantic":0.45,"keyword":0.25,"recency":0.15,"importance":0.15}` | Recall score weights (JSON) |
| `RUNTIME_DIR` / `RUNTIME_STORE` | `~/.local/share/ai-software-engineer/runtime` / `sqlite` | Execution history (owner-only), outside the project; `memory` = in-process |
| `RUNTIME_LLM_MODEL` | unset (= `LLM` model) | Model of the tool loop; it must support tool calls (Ollama: `llama3.1:8b`, `mistral`, `qwen2.5`; not `phi3`) |
| `RUNTIME_MAX_TOOL_CALLS` / `RUNTIME_TASK_TIMEOUT` | `8` / `300` | Per task. The timeout is not lower than `TOOL_TIMEOUT` (checked at startup). With a local 8B model on CPU, one small task takes about 2–3 minutes, so raise the timeout (e.g. `900`) or use a hosted provider |
| `RUNTIME_RESPONSE_TIMEOUT` | `60` | Seconds for the LLM to write the answer; beyond, a template summary |
| `RUNTIME_MAX_PARALLEL` | `1` | Tasks run at once when their dependencies allow it |
| `RUNTIME_TOOL_OUTPUT_CHARS` | `4000` | Tool output given back to the model (and kept in the history) |
| `RUNTIME_MAX_REQUEST_CHARS` / `RUNTIME_MEMORY_CHARS` / `RUNTIME_KNOWLEDGE_CHARS` | `4000` / `2000` / `3000` | Request size; memory and knowledge context given to tasks |
| `RUNTIME_REQUESTS_PER_MINUTE` / `RUNTIME_TOOL_CALLS_PER_MINUTE` | `30` / `120` | Rate limits per session / per execution; `0` = unlimited |
| `RUNTIME_DENIED_TOOLS` | `[]` | Tools the runtime never calls, e.g. `["git_push"]` |
| `RUNTIME_RECORD_CONVERSATION` | `true` | Record requests and answers in the session's conversation memory |
| `ARCHITECT_LLM_TIMEOUT` | `90` | Seconds for the LLM to write the design proposal; beyond, a template from the same facts |
| `ARCHITECT_GOD_MODULE_LINES` / `ARCHITECT_GOD_MODULE_SYMBOLS` / `ARCHITECT_HUB_FAN` | `800` / `40` / `10` | Smell thresholds |
| `ARCHITECT_MAX_MODULES` | `2000` | Modules read from the dependency graph |
| `ARCHITECT_REMEMBER` | `true` | Key decisions and high risks into project memory |
| `DOCUMENTS_DIR` / `DOCUMENTS_MAX_BYTES` | `~/.local/share/ai-software-engineer/reports` / `1048576` | Where reports and designs are saved (owner-only, outside the project) |
| `SUPERVISOR_ENABLED` | `true` | Tasks go to specialized agents through the Supervisor (`false`: the Runtime's single tool loop) |
| `SUPERVISOR_MAX_ATTEMPTS` | `2` | Attempts per task; retries only temporary failures of tasks that do not change the project |
| `SUPERVISOR_LLM_SELECTION` / `SUPERVISOR_LLM_TIMEOUT` | `true` / `20` | The LLM chooses only on ties or when no agent is made for the kind |
| `SUPERVISOR_TASK_TIMEOUT` | unset | Budget per task shared by all attempts (unset: `RUNTIME_TASK_TIMEOUT`) |
| `SUPERVISOR_REPORT_LLM` | `true` | An LLM narrative above the report's factual table |
| `AGENT_MODELS` | `{}` | Model per agent, e.g. `{"coder": "llama3.1:8b"}` (default: `RUNTIME_LLM_MODEL`) |
| `AGENT_MAX_CONCURRENCY` | `1` | Tasks an agent runs at once when the Runtime runs tasks in parallel |
| `MCP_ENABLED` | `true` | Connect to the MCP servers discovered |
| `MCP_CONFIG_PATH` | `mcp_servers.json` | Project servers (`mcpServers` format); a missing file means none |
| `MCP_CONFIG_DIR` | `~/.config/ai-software-engineer/mcp.d` | Personal servers, one JSON file per server (overrides the project file) |
| `MCP_CONNECT_TIMEOUT` / `MCP_REQUEST_TIMEOUT` | `20` / `25` | Seconds to connect (handshake + tools) / per request; overridable per server (`connectTimeout`, `timeout`) |
| `MCP_MAX_ATTEMPTS` / `MCP_RETRY_BACKOFF` | `2` / `0.5` | Attempts per operation, backoff doubled each time. `MCP_REQUEST_TIMEOUT * MCP_MAX_ATTEMPTS` (+ backoff) stays below `TOOL_TIMEOUT` (checked at startup) |
| `MCP_HEARTBEAT_INTERVAL` | `30` | Seconds between pings of each server (reconnects unavailable ones); `0` = off |
| `MCP_MAX_FAILURES` / `MCP_DEGRADED_LATENCY_MS` | `3` / `2000` | Consecutive failures before `unavailable`; average latency above which a server is `degraded` |
| `MCP_MAX_RESULT_CHARS` / `MCP_MAX_TOOLS` | `20000` / `128` | Result size given back; tools used per server (`maxTools`) |

---

## LLM providers

| `LLM_PROVIDER` | Backend | API key | Package |
|---|---|---|---|
| `ollama` (default) | Local models via [Ollama](https://ollama.com) | none | `langchain-ollama` (always installed) |
| `openai` | OpenAI | `OPENAI_API_KEY` | `langchain-openai` (extra `openai`) |
| `gemini` | Google Gemini | `GOOGLE_API_KEY` | `langchain-google-genai` (extra `gemini`) |
| `groq` | Groq | `GROQ_API_KEY` | `langchain-groq` (extra `groq`) |

### Why an abstraction

Each vendor SDK names the same things differently (`model` vs `model_name`, `timeout` vs `request_timeout`, Ollama has no timeout field at all) and has its own error types. If agents used these classes directly, every agent, node and test would depend on one vendor, and changing provider would mean editing all of them.

Instead, everything goes through `LLMProvider`:

```
Settings (.env)
    │
    ▼
create_llm_provider()  ── the only code that maps LLM_PROVIDER to a class
    │
    ▼
LLMProvider  (base.py: invoke · ainvoke · stream · astream · model_info · chat_model)
    ├── OllamaProvider   ─► ChatOllama
    ├── OpenAIProvider   ─► ChatOpenAI
    ├── GeminiProvider   ─► ChatGoogleGenerativeAI
    └── GroqProvider     ─► ChatGroq
    │
    ▼  injected by app/container.py
BaseAgent ─► graph nodes ─► graph   (never see which provider is behind)
```

- **Template method.** The base class owns everything shared: resolving model, temperature (`<PROVIDER>_TEMPERATURE` > `LLM_TEMPERATURE`) and timeout, caching the chat model, `invoke` / `stream`. A provider is ~20 lines that only say which settings it reads and which vendor class it builds.
- **Lazy and safe.** Creating a provider never contacts the backend and never needs a key; the key is checked when the model is first built. Vendor packages are imported only when their provider is used, with an install hint if missing.
- **Open for extension.** `register_provider("name", "package.module:Class")` adds a provider without editing the factory.

### Switching provider

```bash
# .env
LLM_PROVIDER=groq
GROQ_API_KEY=gsk_...
```

No code changes. The same graph, agent and prompts now run on Groq. To try a provider for one run only: `LLM_PROVIDER=gemini GOOGLE_API_KEY=... uv run python scripts/test_agent.py`.

---

## Tool system

```
            Agent / graph node / CLI
                      │  ToolRequest(tool_name, arguments, call_id)
                      ▼
               ┌─────────────┐
               │ ToolManager │  single entry point: lookup, timeout, error handling
               └──────┬──────┘
                      │ get(name)
               ┌──────▼──────┐
               │ToolRegistry │  name ─► ToolAdapter (filled by app/container.py)
               └──────┬──────┘
          ┌───────────┴────────────┐
          ▼                        ▼
 ┌──────────────────┐     ┌──────────────────┐
 │ LocalToolAdapter │     │  MCPToolAdapter  │
 │ validates input, │     │ (app/mcp/tools)  │
 │ runs BaseTool    │     │ forwards to MCP  │
 └────────┬─────────┘     └────────┬─────────┘
          ▼                        ▼
   BaseTool.execute()       MCPManager.call() ─► router
   (in-process code)        ─► transport (stdio/HTTP/SSE/WS) ─► MCP server
          │                        │
          └──────────┬─────────────┘
                     ▼
        ToolResult(output | error, call_id)
```

| Piece | File | Responsibility |
|---|---|---|
| Contracts | `tools/interfaces.py` | `ToolSpec`, `ToolRequest`, `ToolResult`, `ToolAdapter`, error types |
| `BaseTool` | `tools/base.py` | Base class for local tools: `name`, `description`, Pydantic `input_model` (validation + JSON Schema), `execute()` |
| Registry | `tools/registry.py` | `register`, `unregister`, `get`, `list_specs`. Names are unique; agents never instantiate tools |
| Manager | `tools/manager.py` | Runs a `ToolRequest` and always returns a `ToolResult`: unknown tool, invalid arguments, tool failure, timeout and crashes become error results the LLM can read. `execute_many` runs calls concurrently |
| Local adapter | `tools/adapters/local.py` | Validates arguments against the tool's input model, then runs it |
| MCP adapter | `mcp/tools.py` | Exposes an MCP tool as `<server>_<tool>`, routes it through the MCP manager; `ToolRegistrySync` keeps the registry in sync with servers coming and going |

**Adding tools** means adding a capability (see [Filesystem capability](#filesystem-capability)): its tools subclass `BaseTool`, receive their service through the constructor, and the capability is listed once in `build_capabilities()` in `app/container.py`. Nothing in the tool system changes.

`app/tools/local/echo.py` is a demonstration tool used by tests and `scripts/test_tools.py`; the application does not register it.

---

## Filesystem capability

The first capability: lets the agent inspect and edit the project, safely. Tools: `list_files`, `read_file`, `write_file`, `create_file`, `delete_file`. The service also offers `create_directory`, `move_file` and `copy_file` for future capabilities.

```
 ToolManager ─► LocalToolAdapter ─► Filesystem tool          capabilities/filesystem/tool.py
                                    │  input model = request schema (schemas.py)
                                    │  runs the service in a worker thread
                                    │  FilesystemError ─► ToolExecutionError
                                    ▼
                             FilesystemService              capabilities/filesystem/service.py
                                    │  business logic: listing, recursion, text decoding,
                                    │  create vs overwrite, OS error translation
                         ┌──────────┴───────────┐
                         ▼                      ▼
                  PathValidator          FilesystemProvider  providers/filesystem/
                  (validator.py)         (base.py / local.py)
                  all safety rules       the ONLY code touching the OS:
                  in one place           stat, scandir, atomic write, move, copy
                                                │
                                                ▼
                                         Operating system
```

| Layer | File | Responsibility |
|---|---|---|
| Tools | `capabilities/filesystem/tool.py` | One small class per tool, mapping its input to one service call |
| Schemas | `capabilities/filesystem/schemas.py` | Typed requests (also the tools' JSON Schemas) and responses |
| Service | `capabilities/filesystem/service.py` | Business logic. Never touches the OS or builds paths itself |
| Validator | `capabilities/filesystem/validator.py` | Every safety rule, plus existence, type and size checks |
| Exceptions | `capabilities/filesystem/exceptions.py` | `FileNotFound`, `AccessDenied`, `InvalidPath`, `FileTooLarge`... with LLM-readable messages |
| Prompt | `capabilities/filesystem/prompts.py` | How the agent should use the tools (inspect first, never guess, read before editing) |
| Assembly | `capabilities/filesystem/capability.py` | provider ─► validator ─► service ─► tools, returned as a `Capability` |
| Provider | `providers/filesystem/` | `FilesystemProvider` interface and `LocalFilesystemProvider` |

### Safety model

Every path an LLM sends goes through `PathValidator.resolve()` before anything touches the disk:

1. **Well-formed**: not empty, no NUL byte.
2. **Confined to the workspace**: the *real* path (``..`` collapsed, symlinks followed) must be inside `FS_WORKSPACE_ROOT`. `../../etc/passwd`, absolute paths elsewhere and symlinks pointing outside are refused.
3. **Secrets are invisible**: paths with a component matching `FS_DENIED_PATTERNS` cannot be read, written or listed.
4. **Operation allowed**: modifications are refused in read-only mode, on `FS_PROTECTED_PATTERNS` (`.git`) and on the workspace root.
5. **Limits**: file size for reads and writes, entry count for listings; binary and non-UTF-8 files are refused as text.

Writes are atomic (temporary file + rename, permissions kept), so an interrupted write never leaves a half-written file. Every refusal is a normal tool error the LLM can read and react to.

---

## Code intelligence

Lets the agent **understand** the code instead of only reading text: what a project contains, where a symbol is defined, who uses it, which classes inherit from it, what a module depends on. Everything comes from parsed source (Python's `ast`), never from text search.

Tools: `analyze_code` (called `analyze_project` before Sprint 8), `analyze_file`, `find_symbol`, `find_class`, `find_function`, `search_import`, `find_definition`, `find_references`, `class_hierarchy`, `module_dependencies`.

```
 ToolManager ─► LocalToolAdapter ─► code intelligence tool      tool.py
                                    ▼
                          CodeIntelligenceService               service.py
                          builds a fresh index per query, applies limits
                 ┌──────────────────┼───────────────────────┐
                 ▼                  ▼                       ▼
           SymbolSearch       CodeNavigator           (analysis summary)
           search.py          navigator.py
           ranked lookups     resolution, definitions,
                              references, hierarchy, dependencies
                 └────────┬─────────┘
                          ▼
                    SymbolIndex  ◄── SymbolIndexer             indexer.py
                    dict lookups by qualified name, name, kind,
                    import binding, referenced name
                          ▲
                    CodeAnalyzer                               analyzer.py
                    lists + reads files, picks the parser,
                    caches parses by content hash
                 ┌────────┴──────────────┐
                 ▼                       ▼
         FilesystemService        ParserRegistry ─► LanguageParser   parsers/base.py
         (Sprint 4: same safety   by extension      └ PythonParser   parsers/python.py
          rules: workspace,                         └ (PHP, JS, TS, Java, Go: future)
          secrets, .venv ignored)
```

| Piece | File | Responsibility |
|---|---|---|
| Schemas | `schemas.py` | Language-neutral model: `Symbol` (module, class, function, method, variable), `ImportInfo`, `Reference`, `FileAnalysis`, plus tool requests and responses |
| Parser abstraction | `parsers/base.py` | `LanguageParser` (`language`, `extensions`, `module_name()`, `parse()`) and `ParserRegistry` (extension ─► parser) |
| Python parser | `parsers/python.py` | `ast`-based: symbols with signatures, bases, decorators, docstrings and lines; imports with relative ones made absolute; references with their dotted expression |
| Analyzer | `analyzer.py` | `CodeAnalyzer.analyze_file()` / `analyze_project()`. Unreadable or invalid files are reported as `failures`, not fatal |
| Index | `indexer.py` | `SymbolIndex`: every lookup is a dictionary access. `SymbolIndexer` builds an up-to-date one on demand |
| Search engine | `search.py` | `SymbolSearch`: symbols ranked exact ─► case-insensitive ─► prefix ─► substring; dotted queries match qualified names; import search |
| Navigator | `navigator.py` | `CodeNavigator`: name resolution (Go To Definition), references, parent and child classes, module dependencies |
| Service | `service.py` | `CodeIntelligenceService`: the API used by the tools |
| Errors | `exceptions.py` | `UnsupportedLanguage`, `ParserError`, `SymbolNotFound`, `AmbiguousSymbol`, `InvalidProject` |
| Prompt | `prompts.py` | Inspect code before modifying it, never guess implementations, analyze dependencies before editing |
| Assembly | `capability.py` | filesystem service ─► analyzer ─► indexer ─► service ─► tools |

### Parser abstraction

The parser is the **only** language-specific part. A parser converts one file into the neutral model; qualified names always use `.` (`package.module.Class.method`) whatever the language. To add a language:

```python
class GoParser(LanguageParser):
    language = "go"
    extensions = (".go",)

    def module_name(self, path: str) -> str: ...
    def parse(self, path: str, source: str) -> FileAnalysis: ...
```

and add `GoParser()` to `default_parsers()` in `parsers/__init__.py`. The analyzer, index, search engine, navigator, service and tools do not change (a test registers a toy language to prove it).

### Analyzer and index

`CodeAnalyzer` reads the project **through `FilesystemService`**, so code analysis obeys the filesystem safety rules: nothing outside the workspace, secrets never read, `.venv`/`node_modules` skipped, size limits. Parse results are cached by content hash, so each query sees the files as they are now and only changed files are parsed again.

`SymbolIndex` reorganises the analyses into dictionaries: by qualified name, by name, by kind, by referenced name, and per file the **bindings** created by imports (`from app.tools import BaseTool` binds `BaseTool` to `app.tools.BaseTool`).

### Search engine and navigation

- **Search** matches parsed definitions only: searching `execute` finds the methods named `execute`, not comments or strings containing the word.
- **Go To Definition**: a name used in a file is resolved through that file's imports, its own definitions and its star imports, then looked up while following re-exports (`app.tools.BaseTool` ─► `app.tools.base.BaseTool`).
- **References**: uses of the symbol's name and of its import aliases. A use resolved to the symbol is `confirmed`; a use that cannot be resolved statically (`self.method()`, `obj.run()`) is kept with `confirmed=false`; a use resolved to something else (another class, a library) is dropped.
- **Class hierarchy**: base classes resolved across files (or `null` when outside the project) and direct subclasses.
- **Module dependencies**: what a file imports (internal or external, with the file defining each import) and which files import it, including through re-exports.

Results are capped by `CODE_MAX_RESULTS` (default 50); responses include the `total` before the cap.

---

## Terminal capability

Lets the agent **run** things: tests, linters, type checkers, builds and package managers, so it can check its own changes. Commands run in the filesystem workspace, never through a shell, and go through the tool system like every other tool: the agent never reaches `subprocess`.

Tools: `execute_command`, `run_tests`, `run_python`, `run_pytest`, `run_make`, `run_npm`, `run_composer`. Git is not available here: it has its own [capability](#git-capability). Each returns `stdout`, `stderr`, `exit_code`, `succeeded`, `timed_out`, `duration_seconds` and `truncated`. Every tool accepts `working_directory` (relative to the workspace), `timeout` and `env`.

```
 ToolManager ─► LocalToolAdapter ─► terminal tool                 capabilities/terminal/tool.py
                                    │  async: runs on the event loop, so cancelling the
                                    │  call (ToolManager timeout) stops the process
                                    │  TerminalError ─► ToolExecutionError
                                    ▼
                             TerminalService                      service.py
                                    │  business logic: request ─► argument vector
                                    │  (python -m pytest, npm test -- ..., runner detection)
                                    ▼
                             CommandValidator                     validator.py
                                    │  every safety rule ─► ValidatedCommand
                                    │  workspace checks delegated to the filesystem PathValidator
                                    ▼
                             CommandExecutor                      executor.py
                                    │  environment (filtered), OS error translation,
                                    │  output decoding and truncation ─► CommandResult
                                    ▼
                             TerminalProvider                     providers/terminal/
                             (base.py / local.py)                 the ONLY code starting processes:
                                    │                             own process group, timeout,
                                    ▼                             bounded capture, kill on cancel
                             Operating system
```

| Layer | File | Responsibility |
|---|---|---|
| Tools | `capabilities/terminal/tool.py` | One small class per tool, mapping its input to one service call |
| Schemas | `capabilities/terminal/schemas.py` | `CommandOptions` (working directory, timeout, env), one request per tool, `CommandResult` |
| Service | `capabilities/terminal/service.py` | Business logic only: which command a request means. No process or OS code |
| Validator | `capabilities/terminal/validator.py` | `TerminalPolicy` and every safety rule |
| Executor | `capabilities/terminal/executor.py` | Runs a `ValidatedCommand` through the provider and builds the result |
| Exceptions | `capabilities/terminal/exceptions.py` | `InvalidCommand`, `CommandNotAllowed`, `WorkspaceViolation`, `CommandNotFound`, `CommandPermissionDenied` |
| Prompt | `capabilities/terminal/prompts.py` | How the agent should use the tools (dedicated tools first, read failures, never work around a refusal) |
| Assembly | `capabilities/terminal/capability.py` | provider ─► validator ─► executor ─► service ─► tools, returned as a `Capability` |
| Provider | `providers/terminal/` | `TerminalProvider` interface and `LocalTerminalProvider` (asyncio subprocesses) |

### Execution flow

1. The LLM calls, say, `run_tests` with `{"args": ["-x"]}`. `ToolManager` validates the arguments against the tool's input model.
2. `TerminalService` picks the runner from the project files (`pyproject.toml` ─► pytest, `package.json` ─► `npm test`, `composer.json` ─► `composer test`, `Makefile` ─► `make test`) and builds `["python3", "-m", "pytest", "-x"]`.
3. `CommandValidator` checks the program, subcommand, arguments, working directory, timeout and environment, and returns a `ValidatedCommand`.
4. `CommandExecutor` builds the environment and calls the provider.
5. `LocalTerminalProvider` starts the process in its own process group with an empty stdin, reads stdout and stderr concurrently, and stops the whole group on timeout (SIGTERM, then SIGKILL after 2 s).
6. The result comes back as data. **A failing command is a normal result** (`succeeded: false`, exit code, stderr) for the agent to read and fix; only a refused or impossible command is a tool error.

### Security model

- **No shell, ever.** A command line is split with POSIX quoting (`shlex`) and executed as an argument vector. Pipes, redirections, `&&`, `;`, globs and `$VARIABLES` cannot do anything; shell operators are refused with an explanation instead of being passed as arguments.
- **Whitelist and blacklist.** The program must be a bare name (no `/usr/bin/x`, no `./script`) in `TERMINAL_ALLOWED_COMMANDS`. `TERMINAL_DENIED_COMMANDS` always wins, even over `"*"`. Shells and wrappers (`bash`, `sh`, `env`, `xargs`, `npx`) are blacklisted because they would run a command that skipped these checks.
- **Subcommands.** npm and composer are limited to development commands. Options before the subcommand (`npm --prefix /x test`) are refused. `git` is blacklisted: Git goes through the Git capability.
- **Dangerous arguments.** `TERMINAL_DENIED_ARGUMENTS` blocks options that run other programs or write files (`--exec`, `--upload-pack`, `--output`...).
- **Workspace confinement.** The working directory must be inside `FS_WORKSPACE_ROOT`. Path arguments that leave it (absolute paths, `..`) are refused, and so are arguments naming a secret (`FS_DENIED_PATTERNS`), so `python3 .env` fails just like `read_file(".env")`. Both capabilities share the filesystem `PathValidator`: one definition of the workspace.
- **Clean environment.** Commands receive only `TERMINAL_INHERITED_ENV` from the host, so API keys and tokens in the agent's environment do not leak. Variables that change what runs (`PATH`, `LD_PRELOAD`, `GIT_*`...) cannot be set. `NO_COLOR`, `PAGER=cat` and `GIT_TERMINAL_PROMPT=0` keep commands non-interactive.
- **Limits.** Timeout per command (max `TERMINAL_MAX_TIMEOUT`, below `TOOL_TIMEOUT`); output capped per stream, keeping the beginning and the end; cancellation and timeout kill child processes too.

**Limits of the model.** These rules prevent mistakes and obvious misuse; they are not a sandbox. An allowed interpreter (`python3 -c ...`, `node -e ...`) or a project script (`make`, `npm run`) can do anything the user running the agent can. For untrusted work, run the agent in a container (Sprint 17), or trim `TERMINAL_ALLOWED_COMMANDS`, or set `TERMINAL_ENABLED=false`.

### Integration with the next sprints

- **Git capability (Sprint 7)**: done. It reuses the same `TerminalProvider`, through `app/providers/git/`, with its own rules (see [Git capability](#git-capability)).
- **Project understanding (Sprint 8)**: done. The engine only reads; the commands it deduces (`build.commands`, `tests.commands`) are what the tester will run through `run_tests` / `execute_command`.
- **Planner (Sprint 9, done) and supervisor (Sprint 14, done)**: they call tools through `ToolManager` like the agent does; per-agent tool allowlists will give the tester `run_tests` and the reviewer read-only tools, without changes here.
- **MCP**: terminal tools are ordinary `BaseTool`s, so they can be exposed by the agent's own MCP server later, and a remote MCP terminal would sit next to them unchanged.

---

## Git capability

Lets the agent **inspect and change Git repositories** safely: see what changed, save work as commits on a branch, undo its own edits, and keep up to date with remotes. Git is never run directly. Every operation goes through the Tool Manager, is validated, and runs the `git` executable through the terminal provider (no shell, timeout, cancellation).

It was built with the Spec Kit workflow. Spec, plan, research, data model, contracts, tasks and the 7 architecture diagrams are in [specs/001-git-capability/](specs/001-git-capability/), and the design was validated against the Graphify graph of the code before and after implementation ([validation report](specs/001-git-capability/graphify/validation.md)).

| Tool | What it does | Changes the repository |
|---|---|---|
| `git_status` | branch, upstream, ahead/behind, staged / modified / untracked / conflicted files | no |
| `git_diff` | changes of the working copy, the staging area (`staged`), or between commits (`ref`, `target`) | no |
| `git_log` | recent commits (hash, author, date, subject), optionally for a ref, a range or paths | no |
| `git_show` | a commit's changes, or a file's content at a commit (`path`) | no |
| `git_branch` | list branches (`include_remote`), or create one (`create`) | only with `create` |
| `git_checkout` | switch branch, or create and switch (`create`); never overwrites local changes | yes |
| `git_add` | stage changed files under `paths`, or `all`; secret files are never staged | yes |
| `git_commit` | commit the staged changes with a message | yes |
| `git_restore` | unstage (`staged=true`) or discard the changes of named files | yes |
| `git_remote` | remotes and URLs, credentials masked | no |
| `git_fetch` | download from a remote | only `.git` |
| `git_pull` | fast-forward the current branch; refused when histories diverged | yes |
| `git_push` | push the current branch; **only registered when `GIT_ALLOW_PUSH=true`**, never forced | remote |

Every tool takes `repository` (default `.`): the repository folder relative to the workspace. Inspection results are structured data (lists of files, commits, branches), so the agent never parses Git's text output.

### Architecture

```
 ToolManager ─► LocalToolAdapter ─► git tool                   capabilities/git/tool.py
                                    │  AsyncCapabilityTool: GitError ─► readable tool error
                                    ▼
                               GitService                       service.py
                                    │  workflows: find the repository, read its state when
                                    │  needed (secrets, conflicts, staged files), build the
                                    │  git arguments, parse the result
              ┌─────────────────────┼──────────────────────┐
              ▼                     ▼                      ▼
        GitValidator           repository.py          GitProvider            providers/git/
        validator.py           pure parsers:          (base.py / local.py)
        policy + every rule    porcelain v2 status,   global flags, non-interactive
        + final argv guard     log, branches,         environment, hooks switch
        │                      remotes, URL masking         │
        ▼                                                   ▼
  PathValidator (filesystem)                         TerminalProvider       providers/terminal/
  same workspace and secrets                         the ONLY code starting processes
                                                            │
                                                            ▼
                                                   git executable ─► repository
```

| Layer | File | Responsibility |
|---|---|---|
| Tools | `capabilities/git/tool.py` | One class per tool; `git_tools(service, allow_push=...)` |
| Schemas | `capabilities/git/schemas.py` | Requests (the tools' JSON Schemas) and structured results |
| Service | `capabilities/git/service.py` | Business logic and Git workflows. No process or OS code |
| Repository analysis | `capabilities/git/repository.py` | Pure parsers of machine-readable Git output, URL masking |
| Validator | `capabilities/git/validator.py` | `GitPolicy`, `GitOperation`, every rule, the final argument guard |
| Exceptions | `capabilities/git/exceptions.py` | `NotARepository`, `RepositoryOutsideWorkspace`, `InvalidGitArgument`, `GitOperationNotAllowed`, `NothingToCommit`, `ConflictsPresent`, `GitCommandFailed`, `GitNotInstalled`, `GitTimeout` |
| Prompt | `capabilities/git/prompts.py` | How the agent should use Git (status first, branch per task, stage only what belongs to the change...) |
| Assembly | `capabilities/git/capability.py` | terminal provider ─► git provider ─► validator ─► service ─► tools |
| Provider | `providers/git/` | `GitProvider` interface and `LocalGitProvider` (runs git through `TerminalProvider`) |

### Execution flow (example: `git_commit`)

1. The LLM calls `git_commit` with `{"message": "Fix login"}`. `ToolManager` checks the arguments against the input model.
2. `GitService.commit` checks the operation is allowed (not in a read-only workspace) and validates the message.
3. The repository folder is resolved by the filesystem `PathValidator`. `git rev-parse --show-toplevel` gives the repository root, which must be inside the workspace.
4. `git status --porcelain=v2 -z` is parsed. The commit is refused if conflicts remain, if nothing is staged, or if a secret file was staged.
5. The argument vector `commit --cleanup=strip --message=...` goes through the validator's final guard, then `LocalGitProvider` adds its global flags and hands it to `TerminalProvider`.
6. The new commit is read back with `git log -1` and returned as a `CommitResult`. Any refusal or Git failure becomes a readable tool error.

### Security model

- **Validated before execution.** Paths stay inside the workspace (and inside the repository), references and branch names follow Git's rules, remotes must exist, messages are checked. Nothing the agent sends can start with `-`, and paths always come after `--`, so an argument is never read as an option. Patterns are literal (`--literal-pathspecs`).
- **Repository root inside the workspace.** If the workspace is a sub-folder of a bigger repository, operations are refused: they would affect files outside the workspace.
- **No destructive or history-rewriting operation exists.** There is no reset, clean, rebase, amend, stash, tag, config, init, branch or tag deletion, and no force push. `git_checkout` uses `git switch`, which refuses to overwrite local changes. `git_restore` only discards files named one by one (never `.` or a folder). `git_pull` is `--ff-only`. A final guard rejects any argument vector with a forbidden sub-command or flag (`--force`, `--hard`, `-D`, `--delete`, `--mirror`, `--amend`, `--no-verify`, `+refspec`...), so a bug in the service could not run one either.
- **Secrets stay invisible**, like in the filesystem capability:
  - `.env` and keys are hidden from `git_status` (only counted);
  - they are skipped by `git_add` (even for `.` or a folder) and refused when named;
  - `git_commit` refuses when one was staged outside the agent;
  - they are left out of `git_diff` and `git_show`, including old commits.
- **Push is off by default.** The `git_push` tool does not even exist for the agent until `GIT_ALLOW_PUSH=true`. When enabled, it pushes only the current branch, never forced, never deleting, and refuses `GIT_PROTECTED_BRANCHES`.
- **Read-only workspace.** `FS_READ_ONLY=true` refuses every Git operation that changes the repository; inspection still works.
- **No prompts, no leaks.** Git runs without input or terminal (`GIT_TERMINAL_PROMPT=0`, `GIT_EDITOR=true`), so it never waits for a password or an editor. It receives only the allowed host variables: your `HOME` (identity, credential helper) and ssh agent, but not the agent's API keys. Credentials in remote URLs are masked.

**Limits of the model.** Repository hooks are the project's own code and run like its Makefile. Disable them with `GIT_ALLOW_HOOKS=false`. The developer's own Git configuration (identity, credential helpers) applies as usual.

### Examples

```jsonc
// git_status
{"repository": {"repository": ".", "branch": "fix/login", "detached": false, "head": "3f2a9c1", "has_commits": true},
 "upstream": "origin/fix/login", "ahead": 1, "behind": 0,
 "staged": [{"path": "app/auth.py", "change": "modified", "original_path": null}],
 "modified": [], "untracked": ["notes.txt"], "conflicted": [],
 "clean": false, "secrets_hidden": 1, "truncated": false}

// git_add {"all": true}
{"repository": ".", "staged": ["app/auth.py", "notes.txt"], "skipped_secrets": [".env"]}

// git_commit {"message": "Fix login redirect"}  (nothing staged)
"Nothing to commit: no staged changes (use git_add first)"

// git_push  (GIT_ALLOW_PUSH=false)
"Unknown tool 'git_push'. Available: ..."
```

Run the demo on this repository: `uv run python scripts/test_tools.py`.

---

## Project Understanding Engine

Lets the agent **understand a whole project**, not only its files. In one call it learns:

- what kind of project it is and which languages, frameworks and architecture it uses;
- how the project is split into units (sub-projects);
- what it depends on and where it starts (entry points);
- how it is configured, built, tested and deployed;
- which conventions its code follows.

The result is a structured, versioned **Project Model** that every later agent (planner, supervisor, architect, coder, tester, reviewer) can reuse without re-reading the repository.

It was built with the Spec Kit workflow. Spec, plan, research, data model, contracts, tasks and 7 architecture diagrams are in [specs/002-project-understanding/](specs/002-project-understanding/). The design was validated against the Graphify graph of the code before and after implementation ([validation report](specs/002-project-understanding/graphify/validation.md)).

| Tool | Returns |
|---|---|
| `analyze_project` | the complete Project Model |
| `detect_language` | languages with file count and share, primary language, per unit |
| `detect_framework` | frameworks with version constraint, unit, confidence and evidence; project type |
| `detect_architecture` | project type, architecture styles, layers, monorepo, services, units, modules |
| `detect_dependencies` | declared dependencies (`include_dev`, `unit` filters), package managers, dependencies between units |
| `detect_entrypoints` | entry points and the commands to install, build, test, run and lint |
| `summarize_project` | a short description (≤ 400 words) plus the key facts |

Every tool takes `path` (default `.`), a folder of the project or inside it; the engine climbs to the project root. Every tool also takes `refresh` (default `false`) to ignore the cache.

The engine is **read-only**. It reads files through the Filesystem capability and never runs project code, package managers or commands.

> Code intelligence's former `analyze_project` tool (source modules, classes and functions) is now called **`analyze_code`**, so both capabilities are registered together.

### Detection pipeline

```
 path ─► 1. root ─► 2. scan ─► 3. key files + fingerprint ─► 4. cache? ──hit──────────────► model
                                                                 │ miss
         5. index ─► 6. code facts ─► 7. detect ─► 8. resolve ─► 9. understand ─► 10. cache ─► model
```

1. **Root** (`scanner.py`): from `path` up to the workspace root, the nearest folder holding a project marker (`.git`, a manifest, a workspace or compose file).
2. **Scan** (`scanner.py`): breadth-first walk through `FilesystemService`:
   - the workspace rules apply (secrets invisible, symlinks not followed, `.git`/`.venv`/`node_modules` skipped);
   - vendored and generated folders (`vendor`, `dist`, `build`, `.next`, `target`, `storage`, `var`...) are skipped too;
   - so is whatever the project's root `.gitignore` excludes (negations such as `!.env.example` are honoured);
   - the walk stops at `PROJECT_MAX_FILES` and says so.
3. **Key files** (`scanner.py` `FileReader`): manifests and configuration are read once (JSON, TOML, YAML, INI). A malformed file becomes a warning, never an error. Their digests and the `(path, size)` list form the **fingerprint**.
4. **Cache** (`cache.py`): an unchanged fingerprint returns the stored model.
5. **Index** (`indexer.py`):
   - files by name and folder;
   - **units**: the root plus every folder holding a manifest, each file belonging to its deepest unit;
   - manifests parsed by the **ecosystem plug-ins**.
6. **Code facts** (`integrations.py`): modules, imports and symbol names from the **Code Intelligence** index (reused, not re-parsed).
7. **Detect** (`detector.py`):
   - languages;
   - frameworks (plug-ins);
   - package managers, build tools, test frameworks, linters, formatters, type checkers, CI and containers (`rules.py` tables);
   - environment files, monorepo, microservices, architecture styles and project type.
8. **Resolve** (`resolver.py`):
   - dependencies, including the dependencies between units;
   - modules (PSR-4 namespaces, Python packages, Django apps, Nest modules, workspace packages);
   - entry points (framework conventions, `main`/`bin`/console scripts, `__main__.py`, application modules found by Code Intelligence, Dockerfile `CMD`);
   - commands (declared scripts and Makefile targets first, then framework and tool defaults).
9. **Understand** (`analyzer.py`): conventions (`.editorconfig`, line length, naming styles from the code), test setup, description and summary.

| Piece | File | Responsibility |
|---|---|---|
| Tools | `tool.py` | 7 thin tools over the service (`AsyncCapabilityTool`) |
| Service | `service.py` | `ProjectService`: snapshot ─► cache ─► analysis (in a worker thread) ─► fresh VCS info ─► slices |
| Analyzer | `analyzer.py` | The pipeline; conventions, tests, description, summary |
| Scanner | `scanner.py` | Root, walk, budget, `FileReader` |
| Indexer | `indexer.py` | `ProjectIndex`, `UnitContext`, `ProjectContext` |
| Detector | `detector.py` | Languages, frameworks, tools, CI, Docker, environment, monorepo, services, architecture |
| Resolver | `resolver.py` | Dependencies, modules, entry points, commands |
| Cache | `cache.py` | `ProjectCache` interface, thread-safe LRU `InMemoryProjectCache` |
| Rules | `rules.py` | Declarative knowledge: languages, tools, CI, config, conventions, architecture folders |
| Ecosystems | `ecosystems/` | Manifest plug-ins: Node (npm, Yarn, pnpm, Bun), PHP (Composer), Python (pip, Poetry, uv, PDM, Pipenv), Go, Cargo, Bundler, Maven, Gradle |
| Frameworks | `frameworks/` | Framework plug-ins: Laravel, Symfony, FastAPI, Django, Flask, React, Next.js, Vue, Angular, Express, NestJS |
| Ports | `integrations.py` | `CodeInsight` and `VersionControl` protocols, with adapters over Code Intelligence and Git |
| Paths | `paths.py` | Pure workspace-path helpers |
| Schemas, errors, prompt, assembly | `schemas.py`, `exceptions.py`, `prompts.py`, `capability.py` | |

### Project Model

```
ProjectModel (schema_version "1.0", fingerprint)
├── project        name, root, type, primary_language, description
├── languages      name, kind, files, bytes, share
├── frameworks     name, category, language, version, unit, confidence, evidence
├── architecture   type, styles (mvc, layered, clean, hexagonal, modular, component_based, monolith,
│                  monorepo, microservices, library, cli), layers, monorepo, services
├── units          sub-projects: path, name, ecosystems, manifests, package managers, languages, frameworks
├── modules        namespaces, packages, apps, workspace packages
├── dependencies   external (name, constraint, scope, ecosystem, unit, manifest) + internal (unit ─► unit)
├── entry_points   path, kind (web, cli, frontend, script, container), unit, source, command, evidence
├── configuration  files by category, environment files, CI pipelines, Docker (files, compose services)
├── tests          frameworks, folders, file patterns, file count, commands
├── build          package managers, build tools, commands (install, build, test, run, dev, lint...)
├── conventions    indentation, line length, naming styles, linters, formatters, type checkers
├── vcs            repository root, branch, HEAD (fresh on every request, never cached)
├── scan           files, folders, bytes, truncated, skipped folders
└── warnings       malformed files, failing plug-ins, partial scan
```

Every detected fact has a **confidence** (0–1) and its **evidence** (files, dependencies, settings), so an agent can judge it and cite it. The model has no timestamps: the same project always gives the same model. Future agents use it in-process through one call, `await project_service.model(path)`, and `schema_version` protects them from silent format changes.

Example (abridged), for a Laravel project:

```jsonc
{"project": {"name": "acme/shop", "root": ".", "type": "backend", "primary_language": "PHP",
             "description": "A backend PHP project using Laravel, managed with composer and npm."},
 "frameworks": [{"name": "Laravel", "version": "^11.0", "category": "backend", "unit": ".", "confidence": 1.0,
                 "evidence": ["dependency laravel/framework ^11.0 in composer.json", "artisan exists",
                              "bootstrap/app.php exists", "routes/web.php exists"]}],
 "architecture": {"type": "backend", "styles": [
     {"name": "mvc", "confidence": 1.0,
      "evidence": ["Laravel follows the mvc style", "folders app/Http/Controllers, app/Models, resources/views"]},
     {"name": "monolith", "confidence": 0.6, "evidence": ["one deployable application in ."]}]},
 "entry_points": [{"path": "artisan", "kind": "cli", "command": "php artisan"},
                  {"path": "public/index.php", "kind": "web", "command": "php artisan serve"},
                  {"path": "routes/api.php", "kind": "web"}, {"path": "routes/web.php", "kind": "web"}],
 "build": {"commands": [{"purpose": "install", "command": "composer install"},
                        {"purpose": "install", "command": "npm install"},
                        {"purpose": "build", "command": "npm run build"},
                        {"purpose": "test", "command": "php artisan test"},
                        {"purpose": "run", "command": "php artisan serve"},
                        {"purpose": "dev", "command": "npm run dev"}]},
 "configuration": {"environment": [{"path": ".env.example", "template": true,
                                    "variables": ["APP_KEY", "APP_NAME", "DB_PASSWORD"]}]}}
```

### Framework detection

A framework plug-in **declares** what characterises the framework, and the base class scores the signals:

| Signal | Weight |
|---|---|
| a **direct** dependency of the unit (`laravel/framework`, `django`, `@angular/core`...); also gives the version constraint | +0.6 |
| each marker file or folder (`artisan`, `manage.py`, `angular.json`, `nest-cli.json`...) | +0.2 (max +0.4) |
| an application import found by Code Intelligence (`fastapi.FastAPI`, `flask.Flask`) | +0.3 |

A framework is reported from 0.5, so a lone `artisan` file is not Laravel. Only direct dependencies count:

- Laravel's Symfony components do not make a Symfony project;
- NestJS's `@nestjs/platform-express` does not make an Express project;
- Next.js and React are both reported, because both are declared.

A failing plug-in becomes a warning, never a crash.

Adding a framework is one class and one line in `default_frameworks()`. The pipeline does not change, and a test registers a Svelte detector to prove it:

```python
class SvelteDetector(FrameworkDetector):
    name = "Svelte"
    category = FrameworkCategory.FRONTEND
    language = "JavaScript"
    dependencies = ("svelte",)
    markers = ("svelte.config.js",)
    entry_points = (ConventionalEntry("src/main.js", EntryPointKind.FRONTEND),)
```

A new package ecosystem is an `Ecosystem` subclass in `ecosystems/` (manifest ─► neutral `Manifest`). A new tool, CI system or convention source is a line in `rules.py`. The pipeline modules contain no framework or ecosystem name; an architecture test checks it.

### Integration with existing capabilities

| Capability | Reused for | How |
|---|---|---|
| Filesystem | every directory listing and file read | `FilesystemService` (workspace confinement, secrets, symlinks, size limits) |
| Code Intelligence | application modules (FastAPI/Flask entry points), framework evidence, naming conventions | new public `CodeIntelligenceService.index()`, wrapped by the `CodeInsight` port |
| Git | repository root, branch and HEAD | new read-only `GitService.repository()` probe, wrapped by the `VersionControl` port |
| Tool system | the 7 tools, errors as readable results | `AsyncCapabilityTool`, registered by `app/container.py` |

The ports in `integrations.py` are the only place where the engine knows other capabilities (dependency inversion). Both are optional:

- with `GIT_ENABLED=false` the model has no `vcs` part;
- with `PROJECT_CODE_INSIGHT=false` it has no code-derived facts.

The analysis still works in both cases.

### Cache

The model is cached per project root, with the **fingerprint** of the files it was computed from (`PROJECT_CACHE_SIZE` entries, LRU, thread-safe).

- **What a request costs**: a scan and the key-file reads. A changed fingerprint (file added, removed or resized, manifest or configuration edited) triggers a new analysis; otherwise the cached model is returned in milliseconds.
- **Not cached**: version-control information is asked fresh every time, because a branch switch changes no file.
- **Known limit**: an edit to an ordinary source file that keeps its exact size is not seen until another change. Only naming statistics and code-derived entry points could be stale; `refresh=true` forces a new analysis.
- **Persistence**: none, the cache lives in memory. A persistent cache can be plugged in through the `ProjectCache` interface.

The test suite checks the targets on a generated 10,000-file project: first analysis under 10 s, cached answer under 2 s. On the development machine the whole test, file creation included, takes about 2 s.

### Security model

- **Read-only.** Files are read through the Filesystem capability: nothing outside the workspace, no symlink followed, size limits. The engine writes nothing and starts no process.
- **Secrets stay invisible.** `.env`, keys and other `FS_DENIED_PATTERNS` never appear. Environment **templates** (`.env.example`, `.env.dist`...) are read for variable **names** only, never values. Other visible environment files are listed by name and never read.
- **Bounded.** File budget (`PROJECT_MAX_FILES`), key files at most `PROJECT_MAX_KEY_FILE_BYTES`, bounded cache, summary of at most 400 words.
- **Errors are readable.** An invalid path (missing, a file, outside the workspace, secret) is a tool error naming the cause. Problems *inside* a project (malformed manifest, unreadable file, failing plug-in, Git or Code Intelligence unavailable) become `warnings`.

Run the demo on this repository: `uv run python scripts/test_tools.py project`.

---

## Planner Engine

The Planner is the brain of the agent: it turns a request ("add authentication", "fix the crash when the cart is empty", "migrate to the next major version", "document the API") into a structured, validated **execution plan**.

**It never executes.** It calls no tool, runs no command and changes no file. Execution belongs to the future Supervisor Agent. Every step that would change the project is marked as needing the developer's **approval**.

It works for every kind of project. Nothing in it is specific to a language or a framework: project specifics come from the Project Model of Sprint 8.

It was built with the Spec Kit workflow, and the specification and diagrams were approved before any code was written. Everything is in [specs/003-planner-engine/](specs/003-planner-engine/):

- spec, plan, research, data model, contracts and tasks;
- 8 diagrams: workflow, task graph, state machine, component, class, sequence, dependency, pipeline;
- the Graphify validation before and after implementation ([validation report](specs/003-planner-engine/graphify/validation.md)).

| Tool | What it does |
|---|---|
| `create_plan` | request (+ `path`, + `answers`) ─► `ExecutionPlan`; status `ready`, or `needs_clarification` with questions |
| `analyze_request` | what the request means: goal, kind of work, targets, technologies, constraints, assumptions, questions, confidence |
| `estimate_complexity` | complexity (low ─► very_high), duration range, confidence and reasons, plan-wide and per task |
| `validate_plan` | checks a plan (by `plan_id`, or a full plan edited by hand) and lists every problem |
| `explain_plan` | the plan in plain words (≤ 400 words): steps, order, risks, approvals |

### How a request becomes a plan

```
request ─► guard ─► context ─► understand ─► questions? ─► strategy ─► dependencies ─► schedule
        ─► estimate ─► risks · approvals · validation steps ─► validate ─► ExecutionPlan
```

1. **Guard.** Empty or meaningless requests are refused; very long ones are truncated, with a warning.
2. **Context.** The Project Model is read (read-only, cached): type, frameworks, units, entry points, real commands.
3. **Understand** (`interpreter.py`):
   - the LLM turns the request (any language) into a validated `RequestAnalysis`, at temperature 0;
   - an invalid answer is retried once with the error;
   - if the LLM fails, keeps answering invalid JSON or exceeds `PLANNING_LLM_TIMEOUT`, keyword rules take over, with low confidence and a warning;
   - each request is interpreted once per session.
4. **Ask before guessing.** Missing information that changes the plan becomes a **question**, with suggestions taken from the project. The plan's status is then `needs_clarification`, and the developer answers with `answers: {"Q1": "..."}`. Minor gaps become stated **assumptions**.
5. **Strategy** (`strategy/`): the kind of work selects how it is broken into tasks.
6. **Dependencies** (`dependency_resolver.py`, `task_graph.py`): edges declared by the strategy, plus edges implied by kinds of work. Cycles and unknown references are errors; redundant edges are removed.
7. **Schedule** (`scheduler.py`): topological order (deterministic), stages of tasks that could run in parallel, critical path.
8. **Estimate** (`estimator.py`): per task and for the plan, with reasons.
9. **Validate** (`validator.py`): every plan is checked before it is returned.

Same analysis + same project state ─► same plan, same `plan_id`.

### Planning strategies

| Strategy | Kind of work | Steps |
|---|---|---|
| `feature` | feature | analyze ─► inspect each area concerned ─► design ─► implement ─► write tests ─► run tests ─► document ─► review ─► report |
| `bug_fix` | bug fix | analyze ─► reproduce ─► locate ─► root cause ─► failing test ─► fix ─► regression tests ─► review ─► report |
| `refactoring` | refactoring | analyze ─► map code and callers ─► baseline tests ─► plan small steps ─► refactor ─► run tests ─► review ─► report |
| `migration` | migration | analyze ─► inventory dependencies ─► breaking changes ─► baseline tests ─► upgrade versions ─► adapt code ─► update tests ─► run tests ─► migration report |
| `documentation` | documentation | analyze ─► existing docs ─► read the code ─► outline ─► write ─► review |
| `software_engineering` | testing, analysis, anything else (default) | analyze ─► inspect ─► design ─► change ─► tests ─► verify ─► review ─► report |

Strategies name kinds of work, never frameworks: "run the tests" becomes `python manage.py test` on a Django project and `npm test` on a NestJS one, because the command comes from the Project Model.

Adding a strategy is one class and one registration; a test registers a "security audit" strategy to prove it:

```python
class AuditStrategy(PlanningStrategy):
    name = "security_audit"
    kinds = frozenset({WorkKind.ANALYSIS})

    def draft(self, analysis, context):
        return [
            TaskDraft(key="scan", title="Scan dependencies", kind=TaskKind.ANALYZE),
            TaskDraft(key="report", title="Write the audit report", kind=TaskKind.REPORT),
        ]


planner.strategies.register(AuditStrategy())
```

### Execution plans

```
ExecutionPlan (schema_version "1.0", plan_id, status: ready | needs_clarification | invalid)
├── goal, request, analysis (kind, targets, technologies, versions, confidence, interpreter)
├── context                 the project as the planner saw it
├── required_capabilities   filesystem, code_intelligence, terminal, git, project (by name)
├── tasks                   in execution order: id, kind, title, targets, capabilities, depends_on,
│                           modifies, requires_approval, estimate, validation, reason
├── dependencies, stages, critical_path
├── risks                   description, likelihood, impact, mitigation, tasks
├── approvals               every task that modifies the project
├── validation_steps, expected_result, estimate
└── questions, assumptions, warnings, errors
```

Every task, dependency (`declared`, `after-analysis`, `after-change`...), estimate and risk says **why** it exists.

The plan for "add a cache to the tool manager", as `explain_plan` presents it (run on this repository):

```
Goal: Add a cache to the tool manager.
Strategy 'feature' for a library project: 9 tasks in 8 stages, about 99-354 minutes (high complexity, confidence 50%).
Steps:
T01. Analyze the project
T02. Inspect the code affected by the request after T01
T03. Design: add a cache to the tool manager after T02
T04. Implement: add a cache to the tool manager after T03 [needs your approval]
T05. Write tests for the feature after T04 [needs your approval]
T06. Run the test suite after T05
T07. Document the feature after T04 [needs your approval]
T08. Review the changes after T06, T07
T09. Report the result after T08
Nothing is changed without your approval: 3 steps need it.
```

### Task graph

The tasks form a directed acyclic graph. The strategy declares some edges and the kinds of work imply the others:

| Rule | A task of kind... | depends on... |
|---|---|---|
| after-analysis | inspect | the last analyze |
| after-inspection | design | every analyze/inspect since the last design |
| after-preparation | implement, fix, migrate, configure | the last design, else the last analyze/inspect |
| after-change | test, document, verify | the last code change |
| wrap-up | review, report | every earlier task nothing depends on yet |

The scheduler orders the graph:
- **stages** group tasks whose dependencies are all in earlier stages, so they could run in parallel (e.g. the inspections);
- the **critical path** is the longest chain by estimated duration, and it sets the plan's duration.

The validator rejects:
- cycles and unknown or out-of-order dependencies;
- duplicate ids and plans with more than `PLANNING_MAX_TASKS` tasks;
- a task that modifies the project without approval;
- a code change that nothing verifies;
- a capability that does not exist. A capability that exists but is disabled is only a warning.

### Integration with the future Supervisor Agent

- **In-process contract.** `plan = await planner.plan(request, path, answers)`, `planner.validate(plan)`, `planner.explain(plan)`. The Supervisor receives the versioned `ExecutionPlan` directly; the tools are for agents.
- **Execution.** The Supervisor walks the plan in order (stage by stage):
  - it gives each task to the specialist that has its `capabilities`;
  - it **asks the developer for approval** before every `requires_approval` task, and runs it only if the developer agrees;
  - it uses `validation` and `validation_steps` to decide whether a task succeeded.

  The states after `ready` in the lifecycle diagram (approved, executing, done, failed) belong to that sprint.
- **No coupling.** The planning core (`app/planning/`) imports no capability, tool, graph, agent or OS provider. Its only outside dependency is the LLM abstraction, which reaches nothing but the configuration (Graphify-checked). Capabilities are named, never imported. The thin `app/capabilities/planning/` package exposes the tools and adapts the Project Model.

Run the demo on this repository (uses the configured LLM; on a slow local model the rules take over after `PLANNING_LLM_TIMEOUT`): `uv run python scripts/test_tools.py planning`.

---

## Knowledge Engine

The knowledge layer of the platform: it **indexes** a project's documentation and code and **retrieves** ranked, cited passages for every agent (the planner today; the supervisor, architect, coder, tester and reviewer later).

It is more than "RAG":
- several sources (project files today, Git history and external docs designed for);
- typed documents;
- structure-aware chunks;
- hybrid search;
- metadata filters;
- incremental indexing;
- interchangeable embedding providers and vector databases.

It was built with the Spec Kit workflow, and the specification, diagrams and constitution amendment were approved before any code was written. Everything is in [specs/004-knowledge-engine/](specs/004-knowledge-engine/):

- spec, plan, research, data model, contracts and tasks;
- 8 diagrams: component, indexing pipeline, retrieval pipeline, embedding flow, vector database, knowledge architecture, class, sequence;
- the Graphify validation before and after implementation ([validation report](specs/004-knowledge-engine/graphify/validation.md)).

| Tool | What it does |
|---|---|
| `index_project` | indexes the project (incremental); `complete=false` means "call again to continue" |
| `search_knowledge` | ranked passages for a query: path, lines, section, kind, scores, excerpt; `mode` hybrid / semantic / keyword; filters `kinds`, `languages`, `units`, `path_prefix` |
| `retrieve_context` | a ready-to-use context block with `[n] path:lines` citations, within `max_chars` |
| `rebuild_index` | drops the project's index and indexes everything again |

The engine **reads only**: secrets stay invisible, and nothing in the project changes. The index lives outside the project, in `~/.cache/ai-software-engineer/knowledge/` (owner-only permissions), because it contains copies of the project's text.

### Indexing pipeline

```
index_project ─► source snapshot ─► per file: unchanged? ─► load ─► chunk ─► embed new chunks ─► store
```

1. **Source**: the files come from the **Project Understanding scanner**, reused rather than rewritten:
   - workspace rules, `.gitignore`, vendored folders skipped, file budget;
   - languages and units from the Project Model;
   - reading through the **Filesystem capability**, so `.env` and keys are never read.
2. **Loaders** (`app/knowledge/loaders/`): Markdown, source code (any language) and plain text/config are implemented. Each document is classified: readme, changelog, architecture, design, api, documentation, source, test, config, text. PDF, HTML and DOCX have their loader interface and are reported as `skipped` ("not supported yet") until a converter is added. Lock files and images are ignored.
3. **Chunker**, which splits by structure:
   - Markdown by headings, each chunk labelled with its heading path ("Architecture > Tools");
   - code by top-level definition, using **Code Intelligence**'s spans (`PaymentGateway`, `create_token`), with overlapping line windows for languages it does not parse;
   - text by paragraphs, within `KNOWLEDGE_CHUNK_SIZE`.

   Every chunk keeps its line range for citations.
4. **Incremental**:
   - a file whose hash did not change is skipped, so an unchanged project costs **0 embeddings**;
   - in a changed file, only chunks whose text is new are embedded; the others keep their vectors;
   - deleted files leave the index.
5. **Time budget**: one call indexes for at most about `KNOWLEDGE_INDEX_BUDGET` seconds.
   - Chunks are embedded and written batch by batch, so even a single very large file progresses over several calls.
   - A document stays *pending* until its last chunk is written; only then does it count as indexed.
   - Each call writes at least one batch, and an embedding failure after some progress ends the call with a warning instead of losing the work.
   - A large first index on a local CPU model takes several calls, each resuming where the last stopped (the demo script loops until `complete`).

### Retrieval pipeline

```
query ─► semantic search (embedding) ─┐
      ─► keyword search (exact terms) ─┴─► reciprocal rank fusion ─► ranking ─► results / context block
```

- **Semantic** finds passages with the same meaning; **keyword** finds exact identifiers and rare words an embedding blurs (`ToolRegistry`, `SIGTERM`). **Hybrid** (default) fuses both with Reciprocal Rank Fusion, so it needs no calibration between a cosine similarity and a keyword score.
- **Ranking** (`ranking.py`):
  - optional weights per document kind;
  - duplicates (the same text in two files) returned once;
  - ties go to the stronger exact-word evidence;
  - a minimum score, then the top `k`.

  Each result shows its semantic and keyword scores.
- **Filters**: `kinds`, `languages`, `units`, `path_prefix`, translated into each store's own filter language.
- **Caches**: query embeddings are cached, and results are cached per index version, so they never outlive a change.
- **Context**: `retrieve_context` assembles the best passages, in rank order, as `[n] path:lines (section)` blocks within the budget, ready to put in a prompt and to cite.

### Embeddings

`app/providers/embeddings/` has one interface, `EmbeddingProvider` (`embed_documents`, `embed_query`), with three implementations chosen by `KNOWLEDGE_EMBEDDING_PROVIDER`:

| Provider | Default model | Notes |
|---|---|---|
| `ollama` (default) | `nomic-embed-text` | local and offline: `ollama pull nomic-embed-text` |
| `openai` | `text-embedding-3-small` | needs `OPENAI_API_KEY` |
| `gemini` | `models/text-embedding-004` | needs `GOOGLE_API_KEY` |

A new provider is one class plus `register_provider(name, builder)`.

The engine's `EmbeddingService`:
- batches texts;
- limits concurrent calls;
- normalises vectors to unit length;
- checks that dimensions match;
- reports `embeddings_computed`.

Every call is bounded by `KNOWLEDGE_EMBEDDING_TIMEOUT`.

Each (project, embedding model) pair has its own collection, `kb_<project>_<model>`, so changing the model never mixes incompatible vectors: the new model simply needs an `index_project`.

### Vector store abstraction

`app/providers/vectorstore/` defines one interface, `VectorStore`. The engine depends on nothing else:

- writing: `ensure`, `upsert`, `set_metadata`, `delete`, `drop`;
- searching: `search` (cosine), `keyword_search`;
- incremental bookkeeping: `values`, `ids_where`, `existing`, `count`.

| Store | How it runs | Install |
|---|---|---|
| `chroma` (default) | embedded, persisted under `KNOWLEDGE_INDEX_DIR/chroma` | `uv sync --extra chroma` |
| `qdrant` | local mode under `KNOWLEDGE_INDEX_DIR/qdrant`, or a server with `KNOWLEDGE_QDRANT_URL` | `uv sync --extra qdrant` |
| `memory` | in-process (numpy), no persistence: tests and quick trials | built in |

Keyword hits are scored by one shared function, so the stores rank identically. The test suite runs the same contract tests, and the same index ─► search ─► re-index ─► rebuild scenario, on Chroma and Qdrant.

The store is created on **first use**, so building the application (or its tests) never opens an index. Per constitution 1.1.0, vector database SDKs are importable only in `providers/vectorstore/` and embedding SDKs only in `providers/embeddings/` (architecture tests).

### Integration with the Planner and future agents

- **Planner**: `knowledge` is one of the capabilities the planner knows by name. Analysis and inspection tasks require it, so the Supervisor will give them to an agent that can search the project's knowledge.
- **In-process contract**: future agents receive the `KnowledgeEngine` from the composition root and call `await engine.retrieve_context(topic, max_chars=...)` before planning, coding, testing or reviewing. The block's citations let them quote the project instead of guessing.
- **New sources** (Git history, external documentation) implement the `DocumentSource` port of `app/knowledge/sources.py`. Indexing, retrieval and the tools stay unchanged.
- **No coupling**: the knowledge core (`app/knowledge/`) imports no capability, tool, graph, agent, planner or concrete provider (Graphify and architecture tests). The thin `app/capabilities/knowledge/` package adapts the project scanner, the filesystem and Code Intelligence, and exposes the tools.

Run the demo on this repository (Ollama with `nomic-embed-text`): `uv run python scripts/test_tools.py knowledge`.

---

## Memory Engine

The memory of the platform: what agents should **not forget** between messages, sessions and restarts. The conversation, the decisions taken on a project, the developer's preferences, the current task. Any future agent (Supervisor, Architect, Coder, Tester, Reviewer) gets its context from one engine, without architectural change.

It was built with the Spec Kit workflow; the specification, diagrams and constitution amendment 1.2.0 were approved before any code was written. Everything is in [specs/005-memory-engine/](specs/005-memory-engine/):

- spec, plan, research, data model, contracts and tasks;
- diagrams: memory architecture, retrieval pipeline, memory flow, storage, class, sequence;
- the Graphify validation before and after implementation ([validation report](specs/005-memory-engine/graphify/validation.md)).

| Tool | What it does |
|---|---|
| `remember` | stores a memory (default: a project decision); `subject` makes it replace the previous decision on the same subject; secrets are redacted |
| `recall` | ranked memories for a question, with the parts of each score and the reasons; filters `types`, `kinds`, `tags`, `k` |
| `forget` | deletes a memory by id |
| `summarize_memory` | a short summary of the conversation (default), the project's memories or the long-term preferences |

Conversation messages are recorded by the orchestration (`engine.record_message(...)`), not by the LLM.

### Memory architecture

```
tools (remember · recall · forget · summarize_memory)        agents / orchestration (in-process)
                 └──────────────────────┬─────────────────────────────┘
                                   MemoryEngine  (facade: remember, record_message, recall, update,
                                        │          forget, summarize, context, purge_expired)
          ┌──────────────────┬──────────┴──────────┬────────────────────┐
     MemoryManager      MemoryRetriever     CompressionPolicy       RecallCache
   (type ─► store,      (meaning + words    (rolling summary,       (until memory
    scope rules,         + recency +         decisions kept)          changes)
    lazy purge)          importance)               │
          │                    │             Summarizer: LLM ─► extractive fallback
   5 stores, one interface (BaseMemoryStore): store · retrieve · update · delete · search · summarize · list
          │                                        │
   Redactor (secrets ─► [REDACTED])          SemanticIndex (shared EmbeddingService + VectorStore)
          │
   MemoryRepository  ─►  SQLite + FTS5 (~/.local/share/ai-software-engineer/memory/memory.db)
                     ─►  in-process (working memory, tests)
```

- **Ports, not vendors**: the core (`app/memory/`) depends on `MemoryRepository`, `SemanticIndex`, `Summarizer` and `Clock`. The composition root injects SQLite, the knowledge embedding provider and vector store, and the configured LLM. Architecture tests forbid the core from importing a capability, tool, graph, agent, another engine, `sqlite3` or a concrete provider.
- **Storage** (`app/providers/memorystore/`, constitution 1.2.0): one SQLite file, WAL mode, a full-text index (FTS5, bm25) kept in sync by triggers, a single worker thread (`asyncio.to_thread`) so the event loop never blocks and concurrent writes are serialized. The folder is `0700`, the file `0600`, outside the project. The database is opened on **first use**: building the application never creates it.
- **Embeddings**: the `EmbeddingService` moved from the Knowledge Engine to `app/providers/embeddings/` and is shared. Memories are embedded into collections `mem_<type>_<model>` of the knowledge vector store. Embedding is best effort: if the provider is down, the memory is stored anyway (`embedded=false`) and embedded later (`embed_pending`).

### Memory types

All five types implement the same interface; each one only declares its kinds, scope and lifetime.

| Type | Holds | Scope | Default lifetime | Persisted |
|---|---|---|---|---|
| `working` | the current task, intermediate notes and facts (at most 50) | task | 1 hour | no (process only) |
| `conversation` | the messages of a session and their rolling summary | session | 30 days | yes |
| `session` | notes, facts and tasks of a session | session | 7 days | yes |
| `project` | decisions, conventions, facts of a project | project (shared identity with the Knowledge Engine) | never | yes |
| `long_term` | the developer's preferences and lessons, across projects | `global` | never | yes |

Every memory carries: type, scope, kind (`message`, `decision`, `fact`, `preference`, `note`, `summary`, `task`), content, role, tags, metadata, importance (default by kind: decision 0.9, preference 0.8, message 0.3…), creation and update times, optional expiration, `superseded_by` and its embedding state.

- **Expiration**: expired memories are never returned (filtered in every query) and are purged automatically at most every `MEMORY_PURGE_INTERVAL` seconds.
- **Supersession**: a decision stored with a `subject` ("database") marks the previous decision on the same subject as superseded. The old one is kept for history but is hidden from recall unless asked for.
- **Privacy**: before anything is written or embedded, API keys (OpenAI, AWS, GitHub, Slack, Google), JWTs, private keys, passwords in URLs and `password = …` / `mot de passe : …` assignments are replaced by `[REDACTED]`, in the content and in the metadata.
- **Pluggable**: a new memory type is one class (kinds, scope, lifetime) registered in `MEMORY_TYPES`; a new storage is one `MemoryRepository` registered with `register_backend`.

### Retrieval strategy

```
query ─► filters (types, scopes, kinds, tags, since/until, alive, not superseded)
      ─► candidates: keyword search (FTS5 bm25) ∪ semantic search (embeddings, similarity ≥ 0.2)
      ─► score = 0.45·semantic + 0.25·keyword + 0.15·recency + 0.15·importance
      ─► ranked hits with reasons ("similar meaning (0.73)", "matching words (1.00)", "recency 1.00", …)
```

- **keyword**: bm25 normalised among the candidates; **recency**: `0.5 ^ (age / half-life)`, with a half-life per type (working 1 h, conversation 1 day, session 3 days, project 90 days, long-term 1 year); superseded memories (when asked for) count for 30%.
- **Empty query**: the most recent and most important memories of the scope.
- **Degraded mode**: if the embedding provider is unavailable, recall continues on keywords with a warning.
- **Cache**: identical questions are served from a cache that is invalidated by any change to memory.
- **Isolation**: recall is always restricted to scopes (the project, the session, `global`), so one project's memories never appear in another.
- **Agent context**: `engine.context(query, session=, project=, task=, max_chars=)` builds one cited block, in this order: current task, conversation summary, recent messages, relevant project decisions, preferences. Each section has a share of the budget, and unused space carries over to the next. Citations `m1=<id>` let agents refer to the memory.

Measured in the tests: the expected memory ranks first for ≥ 90% of the recall questions; recall over 10,000 memories takes well under 300 ms (excluding the query embedding).

### Compression strategy

Long conversations would overflow any context. After each recorded message, the `CompressionPolicy` checks the session:

1. **Trigger**: more than `MEMORY_CONVERSATION_MAX_MESSAGES` (60) messages.
2. **Rolling summary**: every message except the `MEMORY_CONVERSATION_KEEP_RECENT` (20) most recent is summarized *together with the previous summary*. The new summary replaces both, with metadata (`covered`, `method`, `from`, `to`). However long the session, it is one summary plus at most 60 messages.
3. **LLM first, extractive fallback**: the LLM writes the summary within `MEMORY_SUMMARY_TIMEOUT`. If it is slow, fails or returns nothing, an extractive summary is used instead (first request, decisions, last messages) and a warning says so. A slow local model therefore never blocks the session.
4. **Decisions are never lost**: sentences that state a decision ("we decided…", "we use…", "let's go with…", "on a décidé…", "Decision: …") in the compressed messages are stored as **project decisions**, de-duplicated. A 500-message conversation keeps every decision it contained (tested).

Run the demo (Ollama with `nomic-embed-text`; the summary uses the configured LLM): `uv run python scripts/test_tools.py memory`. It remembers decisions (one containing a key, shown `[REDACTED]`), recalls them, compresses a 100-message conversation, builds a context and then deletes what it created.

---

## Agent Runtime

The execution engine of the platform: every request goes through it, from "the developer asked" to "here is the answer". It **only orchestrates**: planning, memory, knowledge and task execution belong to other components, which it reaches through ports. It is the base the Supervisor and the specialist agents will plug into.

It was built with the Spec Kit workflow, and the specification, diagrams and constitution amendment 1.3.0 were approved before any code was written. Everything is in [specs/006-agent-runtime/](specs/006-agent-runtime/):

- spec, plan, research, data model, contracts and tasks;
- 8 diagrams: runtime architecture, lifecycle, sequence, state machine, event flow, component, dependency, context flow;
- the Graphify validation before and after implementation ([validation report](specs/006-agent-runtime/graphify/validation.md)).

```python
runtime = await build_runtime(settings)  # composition root
result = await runtime.submit("add a /health endpoint", session="s1")
# result.state == "waiting", result.pending_approvals == [ApprovalRequest(task_id="T03", action="…")]
result = await runtime.resume(result.execution_id, approvals={"T03": True})
# result.state == "completed", result.response == "…"
```

### Runtime architecture

```
front-end (scripts/run_request.py today; the Supervisor later)
   │ submit · resume · cancel · get · history
   ▼
AgentRuntime ── SessionManager (one running execution per session, cancellation)
   │          ── Lifecycle (state machine) ──► EventBus ──► journal, MemoryRecorder, CLI, …
   │          ── Hooks (enrich or veto)    ── Scheduler (ready tasks, waves)
   │          ── ExecutionHistory ──► providers/runtimestore (SQLite runtime.db)
   ▼
Dispatcher ── MiddlewareChain: tracing ─ logging ─ metrics ─ rate limit ─ authorization
   ├─ plan  ──► PlanSource         ◄── PlannerPlanSource          (capabilities/planning/runtime.py)
   ├─ task  ──► TaskHandler(name)  ◄── ToolLoopHandler (LLM ⇄ tools), later Supervisor / agents
   └─ tool  ──► ToolManager        ──► capability tools + MCP tools
ContextSource ◄── MemoryContextSource, KnowledgeContextSource  (capabilities/{memory,knowledge}/runtime.py)
ProjectIdentifier ◄── WorkspaceProjectIdentifier (the project id shared with memory and knowledge)
ResponseWriter ◄── LLMResponseWriter ─► TemplateResponseWriter (fallback)
```

- **Independent by construction**: `app/runtime/` imports no capability, engine (planning, knowledge, memory), agent or graph; only the tool system, the LLM provider and the execution-store contract. Adapters live in the capabilities they adapt; `build_runtime()` wires them. This is enforced by architecture tests and Graphify rules. Replacing the planner, adding a context source or plugging the Supervisor in is one class and one registration.
- **History**: every execution is saved with its events in `~/.local/share/ai-software-engineer/runtime/runtime.db` (folder `0700`, file `0600`; constitution 1.3.0), when it waits and when it ends. A waiting execution can be resumed after a restart (`--resume <id>`). If the history cannot be written, the execution still runs, with a warning.

### Lifecycle

```
submit ─► CREATED: context, trace id, project id ─► memory + knowledge (in parallel)
       ─► PLANNING: plan source ──► questions? ─► WAITING ─► resume(answers) ─► PLANNING
       ─► EXECUTING: scheduler ─► ready tasks ─► run (tool loop) ─► …
                     a ready task needs approval and nothing else can run ─► WAITING ─► resume(approvals)
       ─► response ─► COMPLETED (or FAILED when a task failed)          CANCELLED at any safe point
```

| State | Meaning | Next |
|---|---|---|
| `created` | context built | planning |
| `planning` | the plan source works | executing, waiting (questions) |
| `executing` | tasks run in dependency order | waiting (approvals), completed |
| `waiting` | the developer must answer or approve | planning (answers), executing (approvals) |
| `completed` / `failed` / `cancelled` | terminal | none |

Any other transition is refused (`InvalidTransition`). Tasks have their own states: `pending → (waiting_approval →) running → completed | failed`, or `rejected` (refused by the developer) and `skipped` (a dependency failed, was refused or skipped).

**Approvals** (constitution IV):
- a task that changes the project never runs before the developer approves it;
- approvals are asked when the task becomes ready, after all the work that does not need them;
- a refused task is `rejected`, and its dependants are `skipped`;
- a task that does not change the project is only **offered read-only tools**, and the authorization middleware refuses any other tool even if the model asks for it.

Tools declare `read_only`; unmarked tools, MCP tools included, count as modifying. `run_tests` and `run_pytest` count as read-only because they check the project rather than change it. Like every terminal rule, this is not a sandbox: a project's tests can run any code.

### Event system

Every step publishes a typed event on an in-process `EventBus`. Subscribers run in order, and a failing subscriber is logged, never fatal. Every event carries the execution id, the session, the trace id and the time, and is stored in the history.

`RequestStarted` · `StateChanged` · `MemoryLoaded` · `KnowledgeRetrieved` · `PlanCreated` · `ApprovalRequested` · `TaskStarted` · `ToolExecuted` · `TaskCompleted` · `TaskFailed` · `TaskSkipped` · `ExecutionWaiting` · `ExecutionFinished` · `ExecutionFailed` · `ExecutionCancelled`

Three extension mechanisms, for three needs:

| Mechanism | When | Can change the flow? | Built-in uses |
|---|---|---|---|
| **Event** | after something happened | no (observe) | history journal, conversation recording in memory, CLI output |
| **Hook** (`before_planning`, `after_planning`, `before_task`, `after_task`, `before_response`) | at a lifecycle point | yes: return a new context, or raise `Vetoed` | none (extension point) |
| **Middleware** | around every operation (request, plan, task, tool call) | yes: refuse, throttle | tracing (trace and span ids), logging (tool argument *names* only), metrics (`snapshot()`), rate limiting (per session and per execution), authorization (read-only rule, `RUNTIME_DENIED_TOOLS`, allowed handlers) |

### Execution context

`ExecutionContext` is an **immutable, versioned** snapshot of everything a step may read:
- execution id, session id, project path and project id, the request, the state, the plan;
- memory and knowledge pieces, every tool call record, the outputs of finished tasks;
- answers and approvals, metadata (trace id and hooks' additions), warnings.

A step never modifies it: `context.evolve(...)` returns version n+1. Hooks and handlers therefore cannot corrupt shared state, and the latest version is what the history stores.

### Scheduler

The scheduler recomputes from task states, at every step:
- the **ready** tasks: pending, with every dependency completed;
- the **blocked** ones: a dependency failed, was refused or skipped, directly or transitively.

Ready tasks run in waves of up to `RUNTIME_MAX_PARALLEL` (default 1). Because readiness comes from states, not from a precomputed order, resuming after an approval or a restart, and partial failures, stay correct. A failed task never stops independent work; the execution ends `failed` if any task failed.

### Dispatcher

The dispatcher sends each operation through the middleware chain to its handler:
- plans to the `PlanSource`;
- tasks to the `TaskHandler` named by the task (`tool_loop` by default);
- tool calls to the `ToolManager`, the only gateway to the project.

A handler receives a `TaskToolbox` with the tools of its task's capabilities that the policy allows. It records every call and turns refusals into tool errors the model can read.

The default handler, `ToolLoopHandler`, sends the model the task, the memory and knowledge context and the results of the tasks it depends on. It loops model ⇄ tools until the model answers, within `RUNTIME_MAX_TOOL_CALLS` and `RUNTIME_TASK_TIMEOUT`, with tool outputs cut at `RUNTIME_TOOL_OUTPUT_CHARS`. A model that cannot call tools gets a clear error naming `RUNTIME_LLM_MODEL`.

The future Supervisor and specialist agents are other handlers: `dispatcher.register(handler)`, and plans route tasks to them by name.

---

## Supervisor Agent

The first multi-agent component. The Supervisor **orchestrates**: it validates the plan, gives each task to the agent made for it, monitors the agents, retries temporary failures when it is safe, checks what they claim, and writes one consolidated report. It **never changes a file**: specialized agents do the work, through the tools, and the developer still approves every change.

It was built with the Spec Kit workflow, and the specification and diagrams were approved before any code was written. Everything is in [specs/008-supervisor-agent/](specs/008-supervisor-agent/):

- spec, plan, research, data model, contracts and tasks;
- 9 diagrams plus the as-is graph;
- the Graphify validation before and after implementation ([validation report](specs/008-supervisor-agent/graphify/validation.md)).

### Supervisor responsibilities

```mermaid
flowchart TD
    subgraph runtime["Agent Runtime (unchanged: scheduler, approvals, cancellation, history, events)"]
        rt["AgentRuntime"]
        hook["hook after_planning"]
        disp["Dispatcher (task handlers)"]
        writer["ResponseWriter port"]
        bus["EventBus → history"]
        loop["ToolLoopHandler"]
    end
    subgraph supervisor["app/agents/supervisor (orchestrates, never writes)"]
        sa["SupervisorAgent<br/>review_plan · run · report"]
        coord["Coordinator<br/>select → delegate → validate → retry"]
        reg["AgentRegistry"]
        sel["Selector<br/>rules → LLM → fallback"]
        sdisp["Dispatcher<br/>deadline · cancellation · crash containment"]
        sched["Scheduler<br/>shared deadline · per-agent slots"]
        mon["ExecutionMonitor<br/>snapshot + events"]
        rep["SupervisorReporter"]
    end
    subgraph contract["app/agents/base/specialist.py (shared contract)"]
        spec["AgentProfile · Assignment · AgentResult<br/>SpecialistAgent · ToolLoopSpecialist · AgentToolbox"]
    end
    subgraph specialists["Specialized agents (found by scanning)"]
        arch["Architect"]
        coder["Coder"]
        tester["Tester"]
        reviewer["Reviewer"]
    end
    rt --> hook --> sa
    rt --> disp --> sa
    rt --> writer --> rep
    sa --> coord
    sa --> reg
    sa --> rep
    coord --> sel --> reg
    coord --> sdisp
    coord --> sched
    coord --> mon --> bus
    sdisp --> spec
    reg --> spec
    arch & coder & tester & reviewer -. implement .-> spec
    spec --> loop
    loop --> tm["ToolManager → local tools + MCP tools"]
    container["app/container.py"] -. discovers agents, registers them, wires the Supervisor .-> reg
```

The Supervisor plugs into three extension points of the Agent Runtime and re-implements nothing. Scheduling, approvals, cancellation, the history and the events stay in the Runtime.

| Runtime extension point | Supervisor | Responsibility |
|---|---|---|
| hook `after_planning` | `SupervisorAgent.review_plan` | validate the plan: names an agent for every task, warns when code changes have no test, verification or review task, routes tasks to itself, publishes `PlanReviewed` |
| task handler `supervisor` | `SupervisorAgent.run` → `Coordinator` | one task: select an agent, delegate under the task's deadline, validate the result, retry when safe |
| response writer | `SupervisorReporter` | the consolidated execution report |

- **Decoupled in both directions.** The Supervisor knows agents only through the shared contract (`app/agents/base/specialist.py`) and the registry, and never imports a specific agent. Agents never import the Supervisor. The Runtime imports no agent. Architecture tests and Graphify rules check all three.
- **Never writes.** The Supervisor imports no tool, capability, MCP or OS module (architecture test). Every tool call happens inside an agent, through the Runtime's toolbox.

### Agent Registry

`AgentRegistry` holds the specialized agents: `register`, `unregister`, `get`, `profiles()`, `capabilities()` (capability → agents), `kinds()` (task kind → agents) and `discover(kind, capabilities, modifies)`, which returns scored candidates. Registering and unregistering publish `AgentRegistered` and `AgentUnregistered`.

Agents are **found, not listed**: every package of `app/agents/` that declares a `PROFILE` and a `PROMPT` is discovered at start-up (`base/discovery.py`). The composition root builds each one, so the Supervisor never creates an agent.

| Agent | Handles (task kinds) | May modify | Instructions |
|---|---|---|---|
| `architect` | analyze, inspect, design | no | its own deterministic analysis pipeline; see [Architect Agent](#architect-agent) |
| `coder` | implement, fix, migrate, configure, document | yes | read first, minimal changes, follow conventions, report the files changed |
| `tester` | test, verify | yes | write and run tests, report the exact commands and results |
| `reviewer` | review, report | no | review diffs and code, list problems by severity, never edit |

Each agent is a `ToolLoopSpecialist`: the Runtime's tool loop with the agent's own system prompt and model (`AGENT_MODELS`, e.g. `{"coder": "llama3.1:8b"}`). Its `AgentToolbox` narrows the task's tools: an agent that may not modify gets **only read-only tools**, and any other call is refused (on top of the Runtime's own rule). It also records the files changed. A new agent is a package with a `PROFILE` and a `PROMPT`; no other change is needed.

### Delegation strategy

```mermaid
flowchart TD
    T["Runtime: task ready (dependencies done, approved if modifying)"] --> C["Coordinator.run(task)"]
    C --> D["Deadline = start + task budget (shared by attempts)"]
    D --> R["Registry.discover(kind, capabilities, modifies) → scored candidates"]
    R --> S1{"RuleSelector:<br/>one best score?"}
    S1 -->|yes| SEL["Selection (rules)"]
    S1 -->|tie or none| S2{"LLMSelector (timeout):<br/>valid known agent?"}
    S2 -->|yes| SEL2["Selection (llm)"]
    S2 -->|no| S3["FallbackSelection: best score, then name (warning)"]
    SEL & SEL2 & S3 --> SL["AgentSlots: wait for the agent's slot"]
    SL --> X["Dispatcher: agent.run(assignment, context, AgentToolbox) under the deadline"]
    X --> O{"result"}
    O -->|ok + summary| V["validate: modifying task → a successful write? else unverified"]
    V --> DONE["TaskOutcome ok → Runtime"]
    O -->|failed| P{"retry policy:<br/>temporary? not modifying?<br/>attempt and time left?"}
    P -->|yes| ALT["next attempt: best other candidate, else same agent · TaskRetried"]
    ALT --> SL
    P -->|no| FAIL["TaskOutcome failed (+ recommendation) → Runtime skips dependants"]
    X -->|cancelled| CAN["CancelledError propagates: no retry"]
```

- **Selection: rules first** (`RuleSelector`). Each allowed agent gets a score: +100 when it handles the task's kind, +10 per capability of the task it uses. An agent that may not modify is never a candidate for a modifying task. The best score wins when it is unique.
- **The LLM only when the rules cannot decide** (`LLMSelector`): on a tie, or when no agent is made for the kind. It answers JSON within `SUPERVISOR_LLM_TIMEOUT`, and its answer must name one of the candidates.
- **Deterministic last resort** (`FallbackSelection`): best score, then name, with a note.

  `CompositeSelector` chains the strategies, and any of them can be replaced or added.
- **Delegation** (`Dispatcher`):
  - each attempt runs under the task's **single time budget** (`RUNTIME_TASK_TIMEOUT`, or `SUPERVISOR_TASK_TIMEOUT` if lower), shared by every attempt;
  - a cancellation stops the agent and starts no retry;
  - an agent's crash becomes a failure, never a crash of the Supervisor;
  - `AgentSlots` limits the tasks each agent runs at once (`AGENT_MAX_CONCURRENCY`) when the Runtime runs tasks in parallel.
- **Retries** (`RetryPolicy`):
  - only a **temporary** failure (timeout, unavailable model or server) of a task that **does not change the project**;
  - by another capable agent first;
  - at most `SUPERVISOR_MAX_ATTEMPTS` attempts, within the budget;
  - a modifying task is **never retried automatically**: the report recommends what to do.
- **Completion validation**: an empty result is a failure. A modifying task that recorded no successful change is reported **unverified**. A task's validation criteria are listed for the Tester and the developer, never claimed as checked.

```mermaid
flowchart LR
    U["Developer: fix the login bug"] --> RT["Runtime"]
    RT --> PL["Planner → plan<br/>T01 analyze · T02 fix · T03 verify · T04 review"]
    PL --> SV["Supervisor.review_plan<br/>assign: T01→architect · T02→coder · T03→tester · T04→reviewer"]
    SV --> A1["T01 Architect<br/>reads code (read-only tools)"]
    A1 --> AP{"T02 modifies:<br/>developer approval (Runtime)"}
    AP -->|approved| A2["T02 Coder<br/>edits files (write tools)"]
    AP -->|refused| SK["T02 rejected · T03, T04 skipped"]
    A2 --> A3["T03 Tester<br/>runs the tests"]
    A3 --> A4["T04 Reviewer<br/>reviews the diff (read-only)"]
    A4 --> RP["Supervisor report<br/>table + narrative"]
    SK --> RP
    RP --> RT2["Runtime response → developer"]
```

### Execution lifecycle

```mermaid
stateDiagram-v2
    [*] --> pending: plan reviewed, agent pre-assigned
    pending --> assigned: Runtime runs the task · selection
    assigned --> running: agent slot obtained
    running --> succeeded: result validated
    running --> failed: error
    running --> timed_out: deadline reached
    running --> cancelled: Runtime cancels
    failed --> assigned: temporary · read-only · attempt + time left (other agent first)
    timed_out --> assigned: time left (another attempt)
    failed --> [*]: permanent, or modifying task (report recommends)
    timed_out --> [*]: no time left
    succeeded --> [*]
    cancelled --> [*]
    note right of succeeded
        modifying task without a successful
        write: succeeded but unverified
    end note
```

1. **Plan review** (`after_planning`): every task gets an agent (or "decided at run time" when ambiguous), and warnings go to the developer.
2. **Approvals** (Runtime): modifying tasks wait for the developer, exactly as before.
3. **Delegation**: when the Runtime runs a task, the Supervisor selects, delegates, validates and retries.
4. **Report**: the Runtime's response is the Supervisor's report:
   - a short narrative written by the LLM from the facts (`SUPERVISOR_REPORT_LLM`), or a template;
   - a factual table that never depends on the LLM:

```
| Task | Agent | Result | Attempts | Duration |
|---|---|---|---|---|
| T01 Analyze the login flow | architect | succeeded | 1 | 41.2s |
| T02 Fix the token check | coder | succeeded | 1 | 88.0s |
| T03 Run the tests | tester | succeeded | 2 | 35.1s |
| T04 Review the change | reviewer | succeeded | 1 | 27.4s |
```

The structured `ExecutionReport` lists:
- the objective and the plan;
- per task: agent, result, attempts, duration, summary, changes;
- the files changed, the failures with their causes, the retries and the unverified tasks;
- the warnings and the next steps.

### Monitoring model

```mermaid
flowchart LR
    subgraph producers["Producers"]
        sa["SupervisorAgent (plan review, report)"]
        co["Coordinator via ExecutionMonitor"]
        rg["AgentRegistry"]
        rtx["Runtime (RequestStarted, TaskStarted, ToolExecuted, …)"]
    end
    sa -->|"PlanReviewed · ReportProduced"| bus
    co -->|"AgentAssigned · AgentStarted · AgentCompleted · AgentFailed<br/>TaskRetried · CompletionValidated"| bus
    rg -->|"AgentRegistered · AgentUnregistered"| bus
    rtx --> bus
    bus["Runtime EventBus<br/>(app/utils/events.py)"]
    bus --> hist["Execution history (typed, register_event_type)"]
    bus --> cli["CLI (scripts/run_request.py)"]
    bus --> mem["MemoryRecorder"]
    bus --> fut["future: dashboards, metrics"]
```

- **Events**: `PlanReviewed`, `AgentAssigned`, `AgentStarted`, `AgentCompleted`, `AgentFailed`, `TaskRetried`, `CompletionValidated` and `ReportProduced` are Runtime events (`register_event_type`). They travel on the Runtime's bus, are stored typed in the execution history, and are printed by `scripts/run_request.py`.
- **Snapshot**: `supervisor.monitor.snapshot(execution_id)` gives, for every task, its state, active agent, attempts (agent, selector, state, duration, error, temporary or not) and summary.

---

## Architect Agent

The Architect **analyses** a project and **designs** changes. It never modifies the project: every fact comes from read-only tools, and its documents are saved outside the project. The Supervisor gives it `analyze`, `inspect` and `design` tasks.

It was built with the Spec Kit workflow, and the specification, diagrams and constitution amendment 1.5.0 were approved before any code was written. Everything is in [specs/009-architect-agent/](specs/009-architect-agent/):

- spec, plan, research, data model, contracts and tasks;
- 8 diagrams plus the as-is graph;
- the Graphify validation before and after implementation ([validation report](specs/009-architect-agent/graphify/validation.md)).

```mermaid
flowchart TD
    sup["Supervisor<br/>(assigns analyze / inspect / design tasks,<br/>equips them with the Architect's capabilities)"] --> agent
    subgraph architect["app/agents/architect (read-only, deterministic except the proposal)"]
        agent["ArchitectAgent<br/>(SpecialistAgent)"]
        an["analyzer<br/>FactGatherer"]
        da["dependency_analyzer"]
        sd["smell_detector"]
        es["estimator"]
        st["strategist"]
        de["designer"]
        rp["reporter"]
        agent --> an --> da --> sd --> es --> st --> de --> rp
    end
    an -->|read-only tools via ToolInvoker| tm["ToolManager"]
    rp -->|save_document · remember| tm
    de --> llm["LLMProvider"]
    tm --> proj["analyze_project<br/>(Project Understanding)"]
    tm --> depgraph["dependency_graph (new)<br/>(Code Intelligence index)"]
    tm --> know["retrieve_context<br/>(Knowledge Engine)"]
    tm --> mem["recall · remember<br/>(Memory Engine)"]
    tm --> docs["save_document (new capability)<br/>→ providers/documents<br/>~/.local/share/…/reports"]
    rp -->|AgentResult: summary + report location| sup
```

### Analysis: deterministic

```mermaid
flowchart LR
    T["task + request"] --> G1["analyze_project → ProjectFacts<br/>structure · units · frameworks · style · layers<br/>config · tests · build · conventions"]
    T --> G2["dependency_graph → GraphFacts<br/>modules · edges · lines · classes · external"]
    T --> G3["retrieve_context → passages (citations)"]
    T --> G4["recall → previous decisions"]
    G1 & G2 & G3 & G4 --> F["ArchitectureFacts + coverage notes<br/>(a missing tool = a note, never a failure)"]
    F --> D["DependencyAnalyzer<br/>components · edges · SCC cycles<br/>fan-in/out · instability · public API · hubs"]
    D --> I["Impact<br/>seeds (targets, paths, citations, words)<br/>+ dependents (depth 2) → components"]
    D --> S["SmellDetector<br/>cycles · god · hub · unstable dependency<br/>long functions · missing tests · config sprawl<br/>+ patterns"]
    I & S --> E["ComplexityEstimator<br/>level · hours · confidence · reasons"]
```

- **Facts through tools only** (constitution III). At most 4 read-only calls:
  - `analyze_project`: the Project Model;
  - `dependency_graph`, a **new** Code Intelligence tool: the whole module graph in one call, read from the existing index without re-parsing;
  - `retrieve_context`: the Knowledge Engine;
  - `recall`: earlier decisions from memory.

  A tool that is missing or fails becomes a **coverage note**: the report says what was not analysed. The same project always gives the same facts.
- **What is analysed**: project structure, units, languages, frameworks, architecture style and layers, module boundaries, entry points, configuration, CI, Docker, testing strategy, build system and conventions (every project). For the languages Code Intelligence parses (Python today), it also analyses the dependency graph, components, cycles, coupling and the public API.
- **Components** are packages: `app.runtime`, or one level deeper under a container of sub-packages (`app.capabilities.git`).
  - Coupling: fan-in, fan-out and instability per component.
  - Cycles: strongly connected components (Tarjan) of the module and component graphs.
  - Public API: the modules most used by other components.
  - External libraries: the standard library is excluded.
- **Impact of a task**:
  - the modules named by path or module name in the task (a bare file name only when it designates one file) and by the knowledge search;
  - without such names, words of the task matching module names (the root package excluded);
  - plus the modules that **import them directly**.

  A run on this repository showed that going one level further reaches the composition root, and through it almost everything.
- **Smells**: every smell comes with its evidence and a refactoring suggestion. Without data, no smell is reported.

| Smell | Rule | Severity |
|---|---|---|
| cyclic dependency | modules or components importing each other in a loop | high |
| god module | ≥ `ARCHITECT_GOD_MODULE_LINES` lines or ≥ `ARCHITECT_GOD_MODULE_SYMBOLS` classes and functions | medium |
| hub module | fan-in ≥ `ARCHITECT_HUB_FAN` and fan-out ≥ half of it | medium |
| unstable dependency | a stable component (I < 0.3) depending on an unstable one (I > 0.7) | low |
| long functions | ≥ 3 functions of 60 lines or more in a module | low |
| missing tests | no test framework and no test file (high), or tests without a command to run them (medium) | high / medium |
| configuration sprawl | ≥ 15 configuration files | low |

- **Patterns**: classes named as Factory, Registry, Adapter, Strategy, Repository, Service, Facade (Engine, Manager), Observer (EventBus), Middleware, Command or Builder, plus the architecture styles found by the Project Model.

### Design: deterministic strategy, LLM proposal

```mermaid
flowchart TD
    IN["facts · analysis · impact · smells · estimate"] --> ST["Strategist (deterministic)"]
    ST --> SEQ["sequence: prepare tests if missing →<br/>impacted components in dependency order → verify → document"]
    ST --> MIG{"migrate task or<br/>public API impacted?"}
    MIG -->|yes| MS["migration: expand → migrate callers (listed) → contract"]
    MIG -->|no| NM["no migration"]
    ST --> RB["rollback: small commits · reversible config · old path kept · backup if data"]
    ST --> RK["risks: smells in impact · cycles touched · no tests · high fan-in changed · partial coverage"]
    ST --> AC["acceptance criteria: task validation · tests pass · no new cycle · API unchanged or callers migrated"]
    SEQ & MS & NM & RB & RK & AC --> DS{"Designer: LLM within ARCHITECT_LLM_TIMEOUT"}
    DS -->|valid JSON| P1["proposal + decisions + alternatives (llm)"]
    DS -->|text only| P2["text as proposal (llm, warning)"]
    DS -->|timeout / failure| P3["template proposal from the strategy (warning)"]
    P1 & P2 & P3 --> TD["TechnicalDesign"]
```

- **Complexity**: level, hours range and confidence, computed from:
  - impacted modules and components;
  - cycles and smells in the impacted area;
  - a changed public API;
  - missing tests;
  - migration.

  Every point is a stated reason; the confidence drops when the analysis was partial.
- **Implementation sequence**: tests first when there are none, then the impacted components in **dependency order** (dependencies first; the members of a cycle together), then verification and documentation.
- **Migration** (migrate tasks, or a changed public API): expand → migrate the callers (listed) → contract.
- **Rollback**: separate revertible commits, reversible configuration, the old path kept until the contract step, a backup before data or schema changes.
- **Risks** (likelihood, impact, mitigation): cycles touched, god or hub modules changed, public API changes, missing tests, partial analysis.
- **Acceptance criteria**: the task's own validation, the project's test command, no new cycle, the public API unchanged or its callers migrated, the documentation updated.
- **Proposal**: the LLM writes the architecture proposal, decisions and alternatives as JSON, from the facts, within `ARCHITECT_LLM_TIMEOUT`. A text answer is kept with a warning. A failure or a timeout gives the template proposal built from the same facts, so the design is never missing. The LLM never changes facts, sequence, risks, estimate or criteria.

### Deliverables

Every task produces one Markdown document. Its sections:
- architecture report;
- dependency analysis (components table, cycles, hubs, public API, external libraries);
- patterns and smells;
- impacted components;
- technical design: proposal, decisions, alternatives, implementation sequence, migration, rollback, risk analysis, acceptance criteria;
- complexity;
- previous decisions;
- sources;
- coverage.

- **Saved outside the project** with the new `save_document` tool (`documents` capability, read-only because it never touches the project). Documents go to `~/.local/share/ai-software-engineer/reports/<project-id>/`, owner-only, with secrets redacted; `list_documents` finds them again. The OS write lives in `providers/documents/` (constitution 1.5.0).
- **Remembered**: up to 5 decisions and the high risks go into project memory (`remember`), so the Coder and later sessions recall them.
- **Returned to the Supervisor**: an executive summary (components, smells, impact, proposal, sequence, high risks, complexity, coverage, the document's location), shown in the final report and kept in the history.

### Decoupling

The Architect imports no capability, engine, MCP module, Supervisor or provider other than the LLM. Its analysis modules import neither the tool system nor any provider (architecture tests, Graphify).

Two small, generic changes made it possible without coupling:
- **Capabilities follow the agent**: the Supervisor gives each task the capabilities of the agent it assigns. A design task has none in the plan; the read-only rules are unchanged.
- **Custom agents**: an agent package may declare `build_agent(ctx)` to provide its own implementation. The Architect uses it; the others keep the generic tool loop.

---

## MCP Integration

The Model Context Protocol is the platform's standard way to use external tools and services. The MCP layer discovers servers, connects to them, keeps their sessions healthy, and puts their tools in the tool system. The runtime, the planner and future agents then use them through `ToolManager`, exactly like local tools, with no change to their code. In the other direction, the platform's own capabilities are served as MCP servers for other clients.

It was built with the Spec Kit workflow, and the specification, diagrams and constitution amendment 1.4.0 were approved before any code was written. Everything is in [specs/007-mcp-integration/](specs/007-mcp-integration/):

- spec, plan, research, data model, contracts and tasks;
- 9 diagrams plus the as-is graph;
- the Graphify validation before and after implementation ([validation report](specs/007-mcp-integration/graphify/validation.md)). It found and removed a dependency cycle between the tool system and the old MCP client.

### MCP architecture

```mermaid
flowchart TD
    subgraph consumers["Consumers (unchanged)"]
        rt["Agent Runtime / Planner / future Supervisor and agents"]
        tm["ToolManager + ToolRegistry (app/tools)"]
        rt --> tm
    end
    subgraph mcp["app/mcp (MCP layer, no SDK)"]
        sync["ToolRegistrySync<br/>(event subscriber)"]
        adapter["MCPToolAdapter"]
        mgr["MCPManager"]
        disc["Discovery<br/>platform · file · folder"]
        reg["MCPRegistry<br/>servers · tools · versions · health"]
        router["MCPRouter"]
        client["MCPServerClient<br/>timeouts · retries · versions"]
        sess["MCPSession<br/>open · close · reconnect · heartbeat"]
        health["HealthMonitor<br/>ping · latency · availability"]
        auth["Authenticator<br/>none · api_key · oauth (declared)"]
        tr["Transport abstraction<br/>stdio · http/sse · websocket"]
        ser["Serializer"]
        bus["EventBus (app/utils/events.py)"]
    end
    subgraph provider["app/providers/mcp (only home of the mcp SDK)"]
        conn["Connector → ProtocolSession"]
        srvbridge["ToolServer bridge"]
        cfg["config reader"]
    end
    tm --> adapter
    adapter --> router
    sync --> tm
    mgr --> disc --> cfg
    mgr --> reg
    mgr --> router --> client --> sess
    client --> ser
    mgr --> health --> client
    sess --> auth
    sess --> tr
    sess --> conn
    mgr --> bus --> sync
    conn --> ext["External MCP servers<br/>(processes, HTTP, WebSocket)"]
    subgraph servers["app/mcp/servers (platform servers)"]
        ps["filesystem · git · terminal · knowledge · memory"]
    end
    ps --> srvbridge
    ps -. reuse tools via .-> container["app/container.py build_components"]
    extclient["Claude Desktop / Cursor"] --> ps
```

- **Two layers.** `app/mcp/` holds the logic and imports no SDK. `app/providers/mcp/` is the only place that imports the `mcp` SDK (constitution 1.4.0): protocol sessions over every transport, the server processes started for stdio servers, the bridge that serves tools, and the reading of server files and of the environment. Architecture tests and Graphify rules enforce it, and also check that the tool system, the runtime and the engines never depend on MCP.
- **Event driven.** `MCPManager` publishes `ServerDiscovered`, `ServerConnected`, `ServerConnectionFailed`, `ServerDisconnected`, `ServerUpdated` (new version), `ServerRemoved`, `ToolsChanged` and `ServerHealthChanged` on the shared event bus (`app/utils/events.py`, also used by the runtime). `ToolRegistrySync` subscribes and keeps the `ToolRegistry` in sync. The manager never writes into the tool system.

| Component | File | Responsibility |
|---|---|---|
| Manager | `mcp/manager.py` | start, stop, refresh, add/remove servers, servers, tools, call, ping, heartbeat |
| Registry | `mcp/registry.py` | servers, versions, capabilities, tools by qualified name (`<server>_<tool>`), conflicts |
| Discovery | `mcp/discovery.py` | sources, validation, merge by precedence |
| Session | `mcp/session.py` | one persistent session per server: open, close, reconnect |
| Client | `mcp/client.py` | one server: version check, paginated tool discovery, calls with timeouts and safe retries, ping |
| Router | `mcp/router.py` | qualified tool name → server client |
| Health | `mcp/health.py` | latency, availability, status; retry policy; heartbeat |
| Authentication | `mcp/authentication.py` | pluggable schemes; no literal secret |
| Transports | `mcp/transport.py`, `mcp/transports/` | the abstraction; stdio, HTTP (streamable, SSE), WebSocket |
| Serializer | `mcp/serializer.py` | JSON arguments; results as text (images, resources described) |
| Tools | `mcp/tools.py` | `MCPToolAdapter`, `ToolRegistrySync` |
| Platform servers | `mcp/servers/` | filesystem, git, terminal, knowledge, memory served over MCP |

### Discovery process

```mermaid
flowchart TD
    A["start() / refresh()"] --> B["PlatformServersSource<br/>scan app.mcp.servers packages (DEFINITION)"]
    A --> C["ConfigFileSource<br/>MCP_CONFIG_PATH (mcpServers)"]
    A --> E["DirectorySource<br/>MCP_CONFIG_DIR/*.json (one server per file)"]
    B & C & E --> F["parse + validate<br/>transport, auth (no literal secret), names"]
    F --> G["merge by name<br/>folder > file > platform · conflicts warned"]
    G --> H{"compare with the registry<br/>(fingerprint)"}
    H -->|new| I["register · ServerDiscovered"]
    H -->|changed| J["close + reopen"]
    H -->|removed| K["close · unregister · ServerRemoved"]
    H -->|same| L["keep"]
    I & J --> M{"role"}
    M -->|"exposed (platform server)"| N["status exposed (never connected here)"]
    M -->|disabled| O["status disabled"]
    M -->|connect| P["open session (concurrently)"]
    P --> Q["initialize → name, version, protocol, capabilities"]
    Q --> R{"minVersion met?"}
    R -->|no| S["unavailable: IncompatibleServer"]
    R -->|yes| T["list tools (pagination, maxTools)<br/>qualified names, read-only (trusted hints)"]
    T --> U["ServerConnected · ToolsChanged → ToolRegistrySync"]
    V["notifications/tools/list_changed"] --> T
```

No server is written in the code. Three sources are read at start and on `refresh()`, by increasing precedence:

1. **the platform's servers**: every package of `app/mcp/servers/` declaring a `DEFINITION`. They are *exposed* (listed and exportable) but never connected by the platform itself, because their tools are already local;
2. **the project file** `mcp_servers.json` (`MCP_CONFIG_PATH`), in the `mcpServers` format of Claude Desktop and Cursor;
3. **the personal folder** `~/.config/ai-software-engineer/mcp.d/` (`MCP_CONFIG_DIR`), one JSON file per server (the file name is the server name).

Servers added by code (`manager.add_server`) override them all. A conflict is reported with both origins. `refresh()` connects new servers, reconnects changed ones (the configuration fingerprint changed) and closes removed ones.

Each server's tools are listed through every page, up to `maxTools`. They are listed again when the server sends `notifications/tools/list_changed`, and after a reconnection; a new version publishes `ServerUpdated`. A server below its `minVersion` is not used.

```json
{"mcpServers": {
  "docs": {"url": "https://docs.example.com/mcp", "auth": {"type": "api_key", "env": "DOCS_TOKEN"},
           "capability": "knowledge", "minVersion": "1.2", "trustReadOnlyHints": true, "timeout": 20},
  "fs":   {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "."]}
}}
```

`"capability"` says which platform capability a server extends (default `mcp`). The runtime offers its tools to the tasks that need that capability, so the planner needs no change to use them.

### Transport abstraction

```mermaid
classDiagram
    class Transport {
        <<abstraction>>
        +type: str
        +endpoint(credentials) Endpoint
        +describe() str
    }
    class StdioTransport {
        command
        args
        env: secrets as VAR references only
        cwd
    }
    class HttpTransport {
        type: streamable_http | sse
        url
        headers: secrets as VAR references only
    }
    class WebSocketTransport {
        url
        headers
    }
    class Credentials {
        headers
        env
        __repr__ masked
    }
    class Endpoint {
        <<provider record>>
        transport, command, args, env, cwd, url, headers
    }
    class Connector {
        <<provider>>
        +open(endpoint, on_notification) ProtocolSession
    }
    class SdkConnector {
        stdio_client · streamablehttp_client · sse_client · websocket_client
    }
    Transport <|-- StdioTransport
    Transport <|-- HttpTransport
    Transport <|-- WebSocketTransport
    Transport ..> Credentials : applies
    Transport ..> Endpoint : builds
    Connector <|-- SdkConnector
    Connector ..> Endpoint : opens
```

| Transport | Declared with | Notes |
|---|---|---|
| `stdio` | `command`, `args`, `env`, `cwd` | the server is a local process; it receives a minimal safe environment plus its declared variables, never the platform's |
| `streamable_http` | `url` (`http(s)://`), `headers` | the MCP standard for remote servers |
| `sse` | `"transport": "sse"` | kept for older servers |
| `websocket` | `url` (`ws(s)://`), `headers` | outside the MCP specification (the SDK deprecates it); supported with headers for authentication |

The session, client and manager depend only on the `Transport` abstraction: `endpoint(credentials)` and `describe()`. A new transport is one class registered with `register_transport`.

### Session lifecycle

```mermaid
stateDiagram-v2
    [*] --> discovered
    discovered --> disabled: enabled false
    discovered --> exposed: platform server
    discovered --> connecting: open()
    connecting --> ready: initialize + tools listed
    connecting --> unavailable: timeout / refused / auth / version
    ready --> degraded: slow (latency EWMA) or last request failed
    degraded --> ready: healthy again
    ready --> unavailable: MCP_MAX_FAILURES consecutive failures / process exited
    degraded --> unavailable: failures
    unavailable --> connecting: backoff elapsed (heartbeat) or next call
    ready --> closed: close() / removed
    degraded --> closed
    unavailable --> closed
    connecting --> closed
    closed --> [*]
    note right of ready
        heartbeat: ping every MCP_HEARTBEAT_INTERVAL
        latency + availability recorded
    end note
```

- **Persistent sessions**: one per server, held open by a background task (the SDK requires its context to be opened and closed in one task). Requests from any task share it.
- **Timeouts**: `MCP_CONNECT_TIMEOUT` for the handshake and tool discovery; `MCP_REQUEST_TIMEOUT` per request.
- **Heartbeat**: every `MCP_HEARTBEAT_INTERVAL` seconds each ready server is pinged. Its latency (last value and average) and availability (successes over the last 50 operations) are recorded. An unavailable server is retried at each beat.
- **Status**:
  - `ready`;
  - `degraded`: slow, or the last request failed;
  - `unavailable`: `MCP_MAX_FAILURES` failures in a row, or the process exited;
  - `closed`, `disabled`, `exposed`.
- **Retries** (exponential backoff with jitter):
  - connections, tool lists and pings are always retried;
  - a tool call is retried only when it **cannot have run twice**: the request was never sent, or the tool is read-only;
  - a write that timed out is never repeated, and an error answered by the tool is never retried.
- **Notifications**: a server's notifications (tool list changed) are handled outside the SDK's receive loop, so reacting to them, which means sending requests, never blocks the session.

### Request routing

```mermaid
flowchart TD
    U["Developer request"] --> RT["Agent Runtime"]
    RT --> PL["Planner → WorkPlan (tasks need capabilities)"]
    PL --> TL["Tool loop: tools of the task's capabilities<br/>(MCP tools grouped by their server's 'capability')"]
    TL --> TM["ToolManager.execute (timeout TOOL_TIMEOUT)"]
    TM --> AD["MCPToolAdapter(qualified name)"]
    AD --> RO["MCPRouter: qualified name → server + tool"]
    RO --> ST{"server status"}
    ST -->|ready / degraded| CL["MCPServerClient.call"]
    ST -->|unavailable, backoff elapsed| RC["reconnect, then call"]
    ST -->|unavailable, waiting| ER["readable error: unavailable, retry in N s"]
    CL --> TO["request timeout"]
    TO --> SV["MCP server → tool"]
    SV --> RS{"result"}
    RS -->|isError| TE["ToolCallError (no retry)"]
    RS -->|ok| SE["serializer → text"]
    TO -->|failed before sending, or read-only tool| RP["RetryPolicy: backoff, bounded attempts"]
    RP --> CL
    SE --> TM
    TE --> TM
    ER --> TM
    TM --> R["ToolResult → model → task output → response"]
```

### Security model

- **Secrets only from the environment.**
  - An `Authorization`, `*-Api-Key`, `*token*` header or a `*KEY*`, `*TOKEN*`, `*SECRET*`, `*PASSWORD*` environment entry written literally in a server file is refused, with a message: use `${VAR}` or an `auth` block.
  - References are expanded at connect time from the environment, by the provider.
  - Credentials never appear in logs, events, `servers()` views or the CLI; endpoints print header names only.
- **Authentication** (pluggable, `register_authenticator`):
  - `none` for local servers;
  - `api_key`: a token from an environment variable, sent as a header over HTTP or WebSocket, or given as an environment variable to a stdio server;
  - `oauth`: declared, reported as not available yet.
- **MCP tools count as modifying.** A tool is read-only only if its server is trusted (`"trustReadOnlyHints": true`) and the tool says so (`readOnlyHint`). Otherwise the runtime offers it only to tasks the developer approved.
- **No hijacking.** A local tool keeps its name when an MCP tool has the same qualified name: the MCP tool is skipped, with a warning.
- **The platform's servers apply the capabilities' own rules.** The workspace, secrets, command whitelists and `GIT_ALLOW_PUSH` come from the same settings, because they serve the very same tools.
- **Not a sandbox.** An MCP server is a program you chose to run or reach. Declare only servers you trust.

### The platform's servers

```bash
python -m app.mcp.servers                         # list them
python -m app.mcp.servers.filesystem              # stdio (for Claude Desktop, Cursor)
python -m app.mcp.servers.git --http --port 8765  # streamable HTTP at /mcp, WebSocket at /mcp/ws
uv run python scripts/mcp_servers.py export       # the mcpServers snippet to paste in another client
```

| Server | Tools (read-only hints from each tool's `read_only` flag) |
|---|---|
| `platform-filesystem` | list_files ✓, read_file ✓, write_file, create_file, delete_file |
| `platform-git` | git_status ✓, git_diff ✓, git_log ✓, git_show ✓, git_remote ✓, branches, commits… (git_push only with `GIT_ALLOW_PUSH`) |
| `platform-terminal` | run_tests ✓, run_pytest ✓, execute_command and the other whitelisted commands |
| `platform-knowledge` | index_project ✓, search_knowledge ✓, retrieve_context ✓, rebuild_index ✓ |
| `platform-memory` | remember ✓, recall ✓, summarize_memory ✓, forget |

Point a server at a project with `"env": {"FS_WORKSPACE_ROOT": "/path/to/project"}` in the client's configuration.

### Extension strategy

| To add | Write | Register |
|---|---|---|
| a server | a JSON file in `mcp.d/` (or an entry in `mcp_servers.json`) | nothing: `refresh()` or the next start |
| a transport | a `Transport` class (`endpoint`, `describe`) | `@register_transport` |
| an authentication scheme (OAuth, enterprise SSO) | an `Authenticator` | `register_authenticator(...)` |
| a discovery source (a registry service, a team catalog) | a `DiscoverySource` (`discover()`) | `build_mcp_manager(sources=[...])` |
| a platform server | a package in `app/mcp/servers/` with a `DEFINITION` and a `__main__` | nothing: found by scanning |
| an observer (metrics, UI) | an async function | `manager.events.subscribe(MCPEvent, ...)` |

Future agents need nothing new: they receive `ToolManager`, where MCP tools already are.

---

## Multi-agent evolution

The graph is designed so that going from one agent to several only adds nodes; existing code does not change.

1. **Single agent with a runtime (Sprints 1–12).** One agent node (`BaseAgent` from `agents/base/`) for chat. Since Sprint 12, the Agent Runtime runs requests end to end: plan, approvals, and a tool loop over `ToolManager` for each task.
2. **Supervisor and specialists (Sprint 14, done).** The Supervisor plugs into the Runtime. It reviews the plan, gives each task to the Architect, Coder, Tester or Reviewer, retries temporary failures safely and reports. The Runtime keeps the approvals, the history and the events.
3. **Richer specialists (Sprint 16+).** The Architect already runs its own analysis pipeline (Sprint 15). Each specialist gets context from the Knowledge Engine and the Memory Engine. Every specialist receives the same Project Model. The supervisor routes work to the architect, coder, tester and reviewer. Each runs as its own subgraph with its own prompt, provider or model and tool set. Agents communicate only through the shared graph state (`app/orchestration/state.py`); each reply is tagged with the agent's name.
4. **Review loops.** Tester and reviewer findings send work back to the coder, with a limit on iterations and human-in-the-loop interrupts before destructive actions.

---

## Roadmap

| Sprint | Goal |
|---|---|
| **0** ✅ | Architecture, configuration, LLM provider abstraction, MCP client wiring, tests |
| **1** ✅ | LangGraph engine: graph state, base agent, agent node, router foundation, end-to-end script |
| **2** ✅ | LLM provider layer: `invoke`/`stream`/`model_info` abstraction, per-provider settings, timeout, factory registry, dependency injection via `app/container.py` |
| **3** ✅ | Tool system: `BaseTool`, registry, manager, local and MCP adapters, MCP transports, server registry and client (`connect` / `list_tools` / `execute_tool`) |
| **4** ✅ | Filesystem capability: provider, validator (workspace confinement, secrets, protection, limits), service, 5 tools, usage prompt |
| **5** ✅ | Code intelligence: parser abstraction, Python parser, analyzer, symbol index, search engine, navigator (definitions, references, hierarchy, dependencies), 10 tools |
| **6** ✅ | Terminal capability: provider (process groups, timeout, cancellation, bounded output), validator (no shell, whitelist/blacklist, subcommands, workspace, environment), executor, service, usage prompt (7 tools; Git moved to its own capability in Sprint 7) |
| **7** ✅ | Git capability (Spec Kit spec + Graphify-validated design): git provider over the terminal provider, validator (workspace, secrets, names, read-only, argument guard), repository parsers, service, 12 tools + `git_push` when enabled |
| **8** ✅ | Project Understanding Engine (Spec Kit spec + Graphify-validated design): scanner, indexer, ecosystem plug-ins, 11 framework plug-ins, declarative rules, detector, resolver, analyzer, fingerprint cache, versioned Project Model, 7 tools; Code Intelligence's tool renamed `analyze_code` |
| **9** ✅ | Planner Engine (Spec Kit spec + Graphify-validated design, approved before coding): LLM request understanding with clarifying questions and rule fallback, 6 planning strategies, task graph, dependency resolver, scheduler (stages, critical path), estimator, validator, approvals for every modifying task, deterministic `plan_id`, 5 tools; never executes |
| **10** ✅ | Knowledge Engine (Spec Kit spec + Graphify-validated design, approved before coding; constitution 1.1.0): embedding abstraction (Ollama, OpenAI, Gemini), vector store abstraction (Chroma, Qdrant, memory), loaders, structure-aware chunker, incremental indexer, hybrid retrieval with rank fusion, filters, ranking, cited context, 4 tools |
| **11** ✅ | Memory Engine (Spec Kit spec + Graphify-validated design, approved before coding; constitution 1.2.0): five memory types behind one interface, SQLite + FTS5 storage, semantic recall on the shared embedding service, explained ranking, expiration, supersession, secret redaction, rolling compression with LLM/extractive summaries, agent context, 4 tools |
| **12** ✅ | Agent Runtime (Spec Kit spec + Graphify-validated design, approved before coding; constitution 1.3.0): state machine, immutable execution context, memory and knowledge context sources, planner plan source, scheduler, dispatcher, LLM tool loop over `ToolManager`, approvals and questions with resume, read-only enforcement, events, hooks, middleware (logging, metrics, tracing, authorization, rate limiting), SQLite history, cancellation, CLI |
| **13** ✅ | MCP Integration (Spec Kit spec + Graphify-validated design, approved before coding; constitution 1.4.0): discovery (platform servers, project file, personal folder), registry, persistent sessions with heartbeat and reconnection, health (latency, availability), router with safe retries, pluggable authentication (API key; OAuth declared), stdio/HTTP/SSE/WebSocket transports, event-driven tool sync, the platform's capabilities as MCP servers, CLI |
| **14** ✅ | Supervisor Agent (Spec Kit spec + Graphify-validated design, approved before coding): plan review, Agent Registry with discovery by scanning, rules-then-LLM selection, delegation under a shared deadline with cancellation and per-agent slots, safe retries (never for modifying tasks), completion validation, monitoring events in the history, consolidated report; Architect, Coder, Tester and Reviewer agents with their own prompts and permissions |
| **15** ✅ | Architect Agent (Spec Kit spec + Graphify-validated design, approved before coding; constitution 1.5.0): deterministic analysis through read-only tools (new `dependency_graph` tool), components, Tarjan cycles, coupling, public API, impact by direct importers, 7 smells with evidence, patterns, complexity with reasons, dependency-ordered strategy with migration, rollback, risks and acceptance criteria, LLM proposal with template fallback, Markdown reports saved outside the project (new `documents` capability), decisions remembered |
| **16** | Richer specialists: review loops (tester and reviewer findings back to the coder, bounded), plan revision by the supervisor, per-agent context from the Project Model, Knowledge and Memory |
| **17** | OAuth for MCP servers, Git history and external documentation as knowledge sources, evaluation harness, Docker packaging, observability |

---

## Project layout

```
app/          application package (see Architecture)
tests/        pytest suite: unit/ (including real MCP servers over stdio, HTTP and WebSocket), fixtures/
specs/        Spec Kit feature specs (spec, plan, diagrams, tasks, Graphify validation)
scripts/      developer and maintenance scripts
docs/         design notes and ADRs
docker/       container build files
```
