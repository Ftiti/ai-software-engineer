"""Application settings loaded from environment variables and an optional ``.env`` file."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LLMProviderName = Literal["ollama", "openai", "gemini", "groq"]
Temperature = Annotated[float, Field(ge=0.0, le=2.0)]


class Settings(BaseSettings):
    """Typed runtime configuration. Every field maps to an upper-case environment variable."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Active LLM provider and defaults shared by every provider
    llm_provider: LLMProviderName = "ollama"
    llm_temperature: Temperature = 0.0
    llm_timeout: float | None = Field(default=None, gt=0)  # seconds; None = no limit

    # Ollama
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b"
    ollama_temperature: Temperature | None = None  # None = use LLM_TEMPERATURE

    # OpenAI
    openai_api_key: SecretStr | None = None
    openai_model: str = "gpt-4o-mini"
    openai_temperature: Temperature | None = None

    # Google Gemini
    google_api_key: SecretStr | None = None
    gemini_model: str = "gemini-2.0-flash"
    gemini_temperature: Temperature | None = None

    # Groq
    groq_api_key: SecretStr | None = None
    groq_model: str = "llama-3.1-8b-instant"
    groq_temperature: Temperature | None = None

    # Tools
    tool_timeout: float | None = Field(default=60.0, gt=0)  # seconds per tool call; None = no limit

    # Filesystem capability. Patterns are matched against each path component (fnmatch).
    fs_workspace_root: Path = Path(".")  # the only directory tools may touch
    fs_read_only: bool = False
    fs_max_read_bytes: int = Field(default=1_048_576, gt=0)
    fs_max_write_bytes: int = Field(default=1_048_576, gt=0)
    fs_max_list_entries: int = Field(default=1000, gt=0)
    # No access at all (secrets).
    fs_denied_patterns: list[str] = [
        ".env",
        ".env.local",
        ".env.*.local",
        "*.pem",
        "*.key",
        "id_rsa*",
        "id_ed25519*",
    ]
    # Readable but never modified.
    fs_protected_patterns: list[str] = [".git"]
    # Skipped by recursive listings (still listable explicitly).
    fs_ignored_patterns: list[str] = [
        ".git",
        ".venv",
        ".venv-*",
        "node_modules",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
    ]

    # Code intelligence
    code_max_results: int = Field(default=50, gt=0)  # cap on symbols/imports/references per query

    # Terminal capability. Commands run without a shell, in the filesystem workspace.
    terminal_enabled: bool = True
    # Whitelist of program names; "*" allows every program that is not denied.
    terminal_allowed_commands: list[str] = [
        "python",
        "python3",
        "pytest",
        "ruff",
        "mypy",
        "make",
        "npm",
        "node",
        "composer",
        "php",
        "ls",
        "pwd",
        "echo",
    ]
    # Blacklist: always refused, even with "*". Shells and wrappers would bypass the other rules;
    # git goes through the Git capability only.
    terminal_denied_commands: list[str] = [
        "git",
        "rm",
        "rmdir",
        "sudo",
        "su",
        "doas",
        "dd",
        "mkfs",
        "fdisk",
        "shutdown",
        "reboot",
        "halt",
        "poweroff",
        "kill",
        "killall",
        "pkill",
        "chmod",
        "chown",
        "chgrp",
        "curl",
        "wget",
        "ssh",
        "scp",
        "rsync",
        "nc",
        "netcat",
        "telnet",
        "sh",
        "bash",
        "zsh",
        "dash",
        "fish",
        "env",
        "xargs",
        "nohup",
        "eval",
        "exec",
        "npx",
        "crontab",
        "mount",
        "umount",
        "systemctl",
    ]
    # For these programs the first argument must be one of the listed subcommands.
    terminal_allowed_subcommands: dict[str, list[str]] = {
        "npm": ["install", "ci", "test", "run", "run-script", "ls", "list", "outdated"],
        "composer": [
            "install",
            "update",
            "require",
            "dump-autoload",
            "validate",
            "show",
            "outdated",
            "test",
            "run-script",
        ],
    }
    # Arguments refused for every program (fnmatch); they can run arbitrary programs or write files.
    terminal_denied_arguments: list[str] = [
        "--exec*",
        "--upload-pack*",
        "--receive-pack*",
        "--ext-diff",
        "--output*",
        "--config-env*",
    ]
    # Environment variables a command may not set (fnmatch): they change what actually runs.
    terminal_denied_env: list[str] = [
        "PATH",
        "LD_*",
        "DYLD_*",
        "GIT_*",
        "PYTHONSTARTUP",
        "PYTHONPATH",
        "NODE_OPTIONS",
        "BASH_ENV",
        "ENV",
        "IFS",
        "PERL5OPT",
    ]
    # Host variables passed on to commands. Everything else (API keys, tokens) is not.
    terminal_inherited_env: list[str] = [
        "PATH",
        "HOME",
        "USER",
        "LOGNAME",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "TERM",
        "TMPDIR",
        "TZ",
        "VIRTUAL_ENV",
    ]
    terminal_default_timeout: float = Field(default=30.0, gt=0)  # seconds
    terminal_max_timeout: float = Field(default=50.0, gt=0)  # must stay below TOOL_TIMEOUT
    terminal_max_output_bytes: int = Field(default=64_000, gt=0)  # per stream (stdout, stderr)
    terminal_python: str = "python3"  # interpreter used by run_python, run_pytest and run_tests

    # Git capability. Git runs through the terminal provider (no shell), in repositories whose root is
    # inside FS_WORKSPACE_ROOT; FS_READ_ONLY also refuses every modifying git operation.
    git_enabled: bool = True
    git_executable: str = "git"
    git_allow_push: bool = False  # git_push is registered only when true; never forced
    git_protected_branches: list[str] = []  # branches git_push refuses, e.g. ["main", "master"]
    git_allow_hooks: bool = True  # repository hooks run like the project's Makefile; false disables them
    git_timeout: float = Field(default=30.0, gt=0)  # seconds, local operations
    git_network_timeout: float = Field(default=50.0, gt=0)  # seconds, fetch / pull / push
    git_max_output_bytes: int = Field(default=64_000, gt=0)  # diff / show text returned to the agent
    git_max_log_entries: int = Field(default=100, gt=0)
    # Host variables passed to git in addition to TERMINAL_INHERITED_ENV (ssh agent, config location).
    git_extra_inherited_env: list[str] = ["SSH_AUTH_SOCK", "XDG_CONFIG_HOME"]

    # Project understanding engine. Read-only; files are read through the filesystem capability.
    project_max_files: int = Field(default=20_000, gt=0)  # scan budget; the model says when it is partial
    project_max_key_file_bytes: int = Field(default=262_144, gt=0)  # larger manifests/config are skipped
    project_cache_size: int = Field(default=8, gt=0)  # analyzed projects kept in memory (LRU)
    project_code_insight: bool = True  # use code intelligence for entry points, modules and naming
    # Vendored or generated folders never scanned (in addition to FS_IGNORED_PATTERNS).
    project_ignored_patterns: list[str] = [
        "vendor",
        "dist",
        "build",
        "out",
        "target",
        "coverage",
        "htmlcov",
        ".next",
        ".nuxt",
        ".angular",
        ".svelte-kit",
        ".turbo",
        ".cache",
        ".tox",
        ".nox",
        ".gradle",
        "bower_components",
        "site-packages",
        "*.egg-info",
        "storage",
        "var",
    ]

    # Planner engine. Plans only: it never executes, calls tools or changes files.
    planning_use_llm: bool = True  # the LLM understands requests; false = rule-based interpretation only
    planning_llm_retries: int = Field(default=1, ge=0, le=3)  # retries when the LLM answer is invalid
    # Seconds for understanding a request (retries included); beyond, rules take over. Below TOOL_TIMEOUT.
    planning_llm_timeout: float = Field(default=45.0, gt=0)
    planning_max_request_chars: int = Field(default=4000, gt=0)  # longer requests are truncated
    planning_max_tasks: int = Field(default=60, gt=0)  # a plan with more tasks is invalid
    planning_plan_store_size: int = Field(default=32, gt=0)  # plans kept for explain_plan / validate_plan

    # Knowledge engine. Reads the project through the workspace rules; the index lives outside it.
    knowledge_enabled: bool = True
    knowledge_embedding_provider: str = "ollama"  # ollama | openai | gemini (or a registered provider)
    knowledge_embedding_model: str | None = None  # None = the provider's default
    knowledge_embedding_timeout: float = Field(default=40.0, gt=0)  # seconds per call; below TOOL_TIMEOUT
    # Small batches, one call at a time: a local model on CPU must answer each call within the timeout.
    # Raise both for hosted providers (OpenAI, Gemini).
    knowledge_embedding_batch_size: int = Field(default=8, gt=0)
    knowledge_embedding_concurrency: int = Field(default=1, gt=0)
    knowledge_vector_store: str = "chroma"  # chroma | qdrant | memory
    knowledge_index_dir: Path = Path("~/.cache/ai-software-engineer/knowledge")
    knowledge_qdrant_url: str | None = None  # None = Qdrant local mode in KNOWLEDGE_INDEX_DIR
    knowledge_chunk_size: int = Field(default=1500, ge=200)  # characters
    knowledge_chunk_overlap: int = Field(default=200, ge=0)
    knowledge_max_file_bytes: int = Field(default=524_288, gt=0)
    # Seconds of work per index_project call. A call may run one embedding batch past it (plus the scan),
    # so it stays well below TOOL_TIMEOUT.
    knowledge_index_budget: float = Field(default=40.0, gt=0)
    knowledge_top_k: int = Field(default=8, gt=0)
    knowledge_max_top_k: int = Field(default=50, gt=0)
    knowledge_context_chars: int = Field(default=6000, gt=0)
    knowledge_min_score: float = Field(default=0.0, ge=0.0)

    # Memory engine. Memories live outside the project; secrets are redacted before storage.
    memory_enabled: bool = True
    memory_dir: Path = Path("~/.local/share/ai-software-engineer/memory")
    memory_backend: str = "sqlite"  # sqlite | memory (in-process, lost at exit)
    # Lifetimes in seconds per memory type; 0 = never expires.
    memory_ttl_working: int = Field(default=3600, ge=0)
    memory_ttl_conversation: int = Field(default=30 * 86400, ge=0)
    memory_ttl_session: int = Field(default=7 * 86400, ge=0)
    memory_ttl_project: int = Field(default=0, ge=0)
    memory_ttl_long_term: int = Field(default=0, ge=0)
    memory_conversation_max_messages: int = Field(default=60, ge=2)  # compress above this
    memory_conversation_keep_recent: int = Field(default=20, ge=1)  # messages kept after compression
    memory_summary_timeout: float = Field(
        default=40.0, gt=0
    )  # LLM summary; beyond, extractive. < TOOL_TIMEOUT
    memory_semantic: bool = True  # embed memories for semantic recall (knowledge embedding provider)
    memory_max_content_chars: int = Field(default=8000, gt=0)
    memory_context_chars: int = Field(default=4000, gt=0)
    memory_top_k: int = Field(default=8, gt=0)
    memory_max_top_k: int = Field(default=50, gt=0)
    memory_purge_interval: int = Field(default=600, ge=0)  # seconds between lazy purges of expired memories
    # Recall score weights (semantic, keyword, recency, importance).
    memory_weights: dict[str, float] = {
        "semantic": 0.45,
        "keyword": 0.25,
        "recency": 0.15,
        "importance": 0.15,
    }

    # Agent runtime: runs requests end to end (plan, approvals, tool loop, response).
    # Its history lives outside the project.
    runtime_dir: Path = Path("~/.local/share/ai-software-engineer/runtime")
    runtime_store: str = "sqlite"  # sqlite | memory (in-process, lost at exit)
    runtime_llm_model: str | None = None  # model of the tool loop; must support tool calls (e.g. llama3.1:8b)
    runtime_max_tool_calls: int = Field(default=8, ge=1)  # per task
    runtime_task_timeout: float = Field(default=300.0, gt=0)  # seconds per task (LLM and tools)
    runtime_response_timeout: float = Field(default=60.0, gt=0)  # LLM response; beyond, a template summary
    runtime_max_parallel: int = Field(default=1, ge=1)  # tasks run at once when their dependencies allow it
    runtime_tool_output_chars: int = Field(default=4000, ge=200)  # tool output given back to the model
    runtime_max_request_chars: int = Field(default=4000, gt=0)
    runtime_memory_chars: int = Field(default=2000, ge=200)  # memory context given to planning and tasks
    runtime_knowledge_chars: int = Field(default=3000, ge=200)
    runtime_requests_per_minute: int = Field(default=30, ge=0)  # per session; 0 = unlimited
    runtime_tool_calls_per_minute: int = Field(default=120, ge=0)  # per execution; 0 = unlimited
    runtime_denied_tools: list[str] = Field(default_factory=list)  # never callable by the runtime
    runtime_record_conversation: bool = True  # request and response into conversation memory

    # Supervisor: chooses an agent per task, delegates, retries temporary failures, reports.
    supervisor_enabled: bool = True
    supervisor_max_attempts: int = Field(default=2, ge=1)  # never applied to tasks that change the project
    supervisor_llm_selection: bool = True  # the LLM decides only when the rules give a tie or nobody
    supervisor_llm_timeout: float = Field(default=20.0, gt=0)
    supervisor_task_timeout: float | None = Field(default=None, gt=0)  # unset: RUNTIME_TASK_TIMEOUT
    supervisor_report_llm: bool = True  # an LLM narrative above the factual table
    # Specialized agents (app/agents/<name>): model per agent, tasks at once per agent.
    agent_models: dict[str, str] = Field(default_factory=dict)  # e.g. {"coder": "llama3.1:8b"}
    agent_max_concurrency: int = Field(default=1, ge=1)

    # Architect agent: deterministic analysis thresholds; the LLM only writes the design proposal.
    architect_llm_timeout: float = Field(default=90.0, gt=0)
    architect_max_modules: int = Field(default=2000, ge=10)
    architect_god_module_lines: int = Field(default=800, ge=50)
    architect_god_module_symbols: int = Field(default=40, ge=5)
    architect_hub_fan: int = Field(default=10, ge=2)
    architect_remember: bool = True  # key decisions and high risks into project memory
    # Documents the platform writes outside the project (reports, designs); owner-only.
    documents_dir: Path = Path("~/.local/share/ai-software-engineer/reports")
    documents_max_bytes: int = Field(default=1_048_576, ge=1024)

    # MCP: external servers discovered from the project file and a personal folder (one file per server).
    mcp_enabled: bool = True
    mcp_config_path: Path = Path("mcp_servers.json")
    mcp_config_dir: Path = Path("~/.config/ai-software-engineer/mcp.d")
    mcp_connect_timeout: float = Field(default=20.0, gt=0)  # connect + initialize + list tools
    mcp_request_timeout: float = Field(default=25.0, gt=0)  # per request, overridable per server
    mcp_max_attempts: int = Field(default=2, ge=1)  # 1 = no retry; tool calls are retried only when safe
    mcp_retry_backoff: float = Field(default=0.5, ge=0)  # seconds, doubled at each attempt
    mcp_heartbeat_interval: float = Field(default=30.0, ge=0)  # seconds between pings; 0 = off
    mcp_max_failures: int = Field(default=3, ge=1)  # consecutive failures before "unavailable"
    mcp_degraded_latency_ms: int = Field(default=2000, gt=0)
    mcp_max_result_chars: int = Field(default=20000, ge=200)
    mcp_max_tools: int = Field(default=128, ge=1)  # per server

    @model_validator(mode="after")
    def _check_timeouts(self) -> "Settings":
        if self.terminal_default_timeout > self.terminal_max_timeout:
            raise ValueError("TERMINAL_DEFAULT_TIMEOUT must not exceed TERMINAL_MAX_TIMEOUT")
        if self.tool_timeout is not None and self.terminal_max_timeout >= self.tool_timeout:
            # Otherwise the tool manager would cancel the call before the command's own timeout,
            # and the agent would lose the partial output.
            raise ValueError("TERMINAL_MAX_TIMEOUT must be lower than TOOL_TIMEOUT")
        if (
            self.tool_timeout is not None
            and max(self.git_timeout, self.git_network_timeout) >= self.tool_timeout
        ):
            raise ValueError("GIT_TIMEOUT and GIT_NETWORK_TIMEOUT must be lower than TOOL_TIMEOUT")
        if self.tool_timeout is not None and self.planning_llm_timeout >= self.tool_timeout:
            # Otherwise the tool would be cancelled before the planner can fall back to its rules.
            raise ValueError("PLANNING_LLM_TIMEOUT must be lower than TOOL_TIMEOUT")
        if (
            self.tool_timeout is not None
            and max(self.knowledge_embedding_timeout, self.knowledge_index_budget) >= self.tool_timeout
        ):
            raise ValueError(
                "KNOWLEDGE_EMBEDDING_TIMEOUT and KNOWLEDGE_INDEX_BUDGET must be lower than TOOL_TIMEOUT"
            )
        if self.tool_timeout is not None and self.memory_summary_timeout >= self.tool_timeout:
            raise ValueError("MEMORY_SUMMARY_TIMEOUT must be lower than TOOL_TIMEOUT")
        if self.memory_conversation_keep_recent >= self.memory_conversation_max_messages:
            raise ValueError(
                "MEMORY_CONVERSATION_KEEP_RECENT must be lower than MEMORY_CONVERSATION_MAX_MESSAGES"
            )
        if self.tool_timeout is not None and self.runtime_task_timeout < self.tool_timeout:
            # A task makes tool calls: it must be able to wait for at least one of them.
            raise ValueError("RUNTIME_TASK_TIMEOUT must not be lower than TOOL_TIMEOUT")
        if self.tool_timeout is not None:
            backoff = sum(self.mcp_retry_backoff * 2**i for i in range(self.mcp_max_attempts - 1))
            if self.mcp_request_timeout * self.mcp_max_attempts + backoff >= self.tool_timeout:
                # Otherwise the tool manager would cancel an MCP call before its last attempt.
                raise ValueError(
                    "MCP_REQUEST_TIMEOUT * MCP_MAX_ATTEMPTS (+ backoff) must be lower than TOOL_TIMEOUT"
                )
        if self.knowledge_chunk_overlap >= self.knowledge_chunk_size:
            raise ValueError("KNOWLEDGE_CHUNK_OVERLAP must be lower than KNOWLEDGE_CHUNK_SIZE")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings instance."""
    return Settings()
