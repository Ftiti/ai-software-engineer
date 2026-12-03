"""Dependency rules: vendor SDKs only in their provider package (constitution II, amendments 1.1.0-1.4.0)."""

import ast
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[2] / "app"
PROVIDERS = APP / "providers"
LLM_SDKS = ("langchain_groq", "ollama", "openai", "groq", "google")
EMBEDDING_CAPABLE_SDKS = ("langchain_ollama", "langchain_openai", "langchain_google_genai")
VECTOR_SDKS = ("chromadb", "qdrant_client")
DATABASE_MODULES = ("sqlite3",)
MCP_SDKS = ("mcp", "websockets", "uvicorn", "starlette", "httpx")
# vendor package -> provider folders allowed to import it
VENDOR_HOMES: dict[str, tuple[Path, ...]] = {
    **dict.fromkeys(LLM_SDKS, (PROVIDERS / "llm",)),
    **dict.fromkeys(EMBEDDING_CAPABLE_SDKS, (PROVIDERS / "llm", PROVIDERS / "embeddings")),
    **dict.fromkeys(VECTOR_SDKS, (PROVIDERS / "vectorstore",)),
    **dict.fromkeys(DATABASE_MODULES, (PROVIDERS / "memorystore", PROVIDERS / "runtimestore")),
    **dict.fromkeys(MCP_SDKS, (PROVIDERS / "mcp",)),
}


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text())
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
    return names


SOURCES = sorted(APP.rglob("*.py"))


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: str(p.relative_to(APP)))
def test_vendor_sdks_only_in_their_provider_package(path: Path) -> None:
    misplaced = {
        m
        for m in imported_modules(path)
        if (homes := VENDOR_HOMES.get(m.split(".")[0])) is not None
        and not any(h in path.parents for h in homes)
    }
    assert not misplaced, f"{path.relative_to(APP)} imports {misplaced}; go through app.providers"


OS_MODULES = ("os", "shutil", "tempfile", "io", "glob")
FILESYSTEM_PROVIDERS = APP / "providers" / "filesystem"
TERMINAL_PROVIDERS = APP / "providers" / "terminal"
# providers/mcp reads its server files and the environment (${VAR} references, API keys): 1.4.0
OS_PROVIDERS = (FILESYSTEM_PROVIDERS, TERMINAL_PROVIDERS, APP / "providers" / "mcp")
NON_PROVIDER_SOURCES = sorted(
    p for p in APP.rglob("*.py") if not any(provider in p.parents for provider in OS_PROVIDERS)
)


@pytest.mark.parametrize("path", NON_PROVIDER_SOURCES, ids=lambda p: str(p.relative_to(APP)))
def test_no_os_access_outside_os_providers(path: Path) -> None:
    used = {m for m in imported_modules(path) if m.split(".")[0] in OS_MODULES}
    assert not used, f"{path.relative_to(APP)} imports {used}; go through app.providers"


PROCESS_SOURCES = sorted(p for p in APP.rglob("*.py") if TERMINAL_PROVIDERS not in p.parents)


@pytest.mark.parametrize("path", PROCESS_SOURCES, ids=lambda p: str(p.relative_to(APP)))
def test_processes_are_started_only_by_the_terminal_provider(path: Path) -> None:
    """The agent and the services never reach subprocess: only app.providers.terminal does."""
    used = {m for m in imported_modules(path) if "subprocess" in m.split(".")}
    assert not used, f"{path.relative_to(APP)} imports {used}"
    assert "create_subprocess" not in path.read_text(), f"{path.relative_to(APP)} starts a process"


def test_filesystem_service_does_not_manipulate_paths() -> None:
    service = APP / "capabilities" / "filesystem" / "service.py"
    assert "pathlib" not in imported_modules(service)


CODE_INTELLIGENCE = APP / "capabilities" / "code_intelligence"
LANGUAGE_PARSERS = CODE_INTELLIGENCE / "parsers"


@pytest.mark.parametrize(
    "path", sorted(CODE_INTELLIGENCE.rglob("*.py")), ids=lambda p: str(p.relative_to(CODE_INTELLIGENCE))
)
def test_code_intelligence_is_language_independent_outside_parsers(path: Path) -> None:
    """Language-specific libraries (``ast`` for Python...) stay inside their parser module."""
    if LANGUAGE_PARSERS in path.parents:
        return
    assert "ast" not in imported_modules(path), f"{path.relative_to(APP)} parses code; move it to a parser"


@pytest.mark.parametrize(
    "path", sorted(CODE_INTELLIGENCE.rglob("*.py")), ids=lambda p: str(p.relative_to(CODE_INTELLIGENCE))
)
def test_code_intelligence_reads_files_through_the_filesystem_capability(path: Path) -> None:
    """Never the provider directly: the filesystem safety rules must apply to code analysis too."""
    used = {m for m in imported_modules(path) if m.startswith("app.providers.filesystem") or m == "pathlib"}
    assert not used, f"{path.relative_to(APP)} imports {used}; use FilesystemService"


GIT_CAPABILITY = APP / "capabilities" / "git"
GIT_PROVIDERS = APP / "providers" / "git"


@pytest.mark.parametrize("name", ["service.py", "tool.py", "validator.py", "repository.py", "schemas.py"])
def test_git_capability_reaches_processes_only_through_the_git_provider(name: str) -> None:
    """Only the assembly (capability.py) knows the terminal provider; the rest talks to GitProvider."""
    used = {m for m in imported_modules(GIT_CAPABILITY / name) if m.startswith("app.providers.terminal")}
    assert not used, f"capabilities/git/{name} imports {used}"


@pytest.mark.parametrize("path", sorted(APP.rglob("*.py")), ids=lambda p: str(p.relative_to(APP)))
def test_only_the_git_capability_uses_the_git_provider(path: Path) -> None:
    allowed = (GIT_CAPABILITY, GIT_PROVIDERS)
    if any(folder in path.parents for folder in allowed):
        return
    used = {m for m in imported_modules(path) if m.startswith("app.providers.git")}
    assert not used, f"{path.relative_to(APP)} imports {used}; go through the Git capability"


def test_git_provider_does_not_start_processes_itself() -> None:
    for path in GIT_PROVIDERS.rglob("*.py"):
        modules = imported_modules(path)
        assert not {m for m in modules if m.split(".")[0] in ("os", "subprocess", "asyncio")}, path.name


PROJECT = APP / "capabilities" / "project"
PROJECT_SOURCES = sorted(PROJECT.rglob("*.py"))


@pytest.mark.parametrize("path", PROJECT_SOURCES, ids=lambda p: str(p.relative_to(PROJECT)))
def test_project_engine_reads_files_only_through_the_filesystem_capability(path: Path) -> None:
    """No provider, no pathlib: the workspace and secret rules apply to project analysis too."""
    used = {m for m in imported_modules(path) if m.startswith("app.providers") or m == "pathlib"}
    assert not used, f"{path.relative_to(APP)} imports {used}; use FilesystemService"


# Only the ports module and the assembly know the other capabilities' services.
PROJECT_INTEGRATION_MODULES = {PROJECT / "integrations.py", PROJECT / "capability.py"}


@pytest.mark.parametrize("path", PROJECT_SOURCES, ids=lambda p: str(p.relative_to(PROJECT)))
def test_project_pipeline_depends_on_ports_not_on_other_capabilities(path: Path) -> None:
    if path in PROJECT_INTEGRATION_MODULES:
        return
    others = ("app.capabilities.git", "app.capabilities.code_intelligence", "app.capabilities.terminal")
    used = {m for m in imported_modules(path) if m.startswith(others)}
    assert not used, f"{path.relative_to(APP)} imports {used}; go through integrations.py"


@pytest.mark.parametrize(
    "path", sorted((PROJECT / "frameworks").rglob("*.py")), ids=lambda p: str(p.relative_to(PROJECT))
)
def test_framework_detectors_never_read_files_themselves(path: Path) -> None:
    """Detectors only look at the UnitContext (files, manifests, code facts), never at the disk."""
    used = {m for m in imported_modules(path) if m.startswith("app.capabilities.filesystem")}
    assert not used, f"{path.relative_to(APP)} imports {used}"
    assert "reader" not in path.read_text(), f"{path.relative_to(APP)} reads files; use the UnitContext"


# The pipeline is language-independent: framework and ecosystem knowledge lives in frameworks/,
# ecosystems/ and rules.py (NFR-003).
PROJECT_PIPELINE = [
    "scanner.py",
    "indexer.py",
    "detector.py",
    "resolver.py",
    "analyzer.py",
    "cache.py",
    "service.py",
]
ECOSYSTEM_WORDS = (
    "laravel",
    "symfony",
    "django",
    "flask",
    "fastapi",
    "react",
    "angular",
    "vue",
    "express",
    "nestjs",
    "composer",
    "package.json",
    "pyproject",
    "npm",
    "pipfile",
    "pytest",
    "phpunit",
    "cargo",
    "pnpm",
)


@pytest.mark.parametrize("name", PROJECT_PIPELINE)
def test_project_pipeline_has_no_framework_or_ecosystem_knowledge(name: str) -> None:
    tree = ast.parse((PROJECT / name).read_text())
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    literals = [
        node.value.lower()
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings
    ]
    leaks = {word for word in ECOSYSTEM_WORDS for text in literals if word in text}
    assert not leaks, f"{name} knows about {leaks}; move it to frameworks/, ecosystems/ or rules.py"


PLANNING = APP / "planning"
PLANNING_SOURCES = sorted(PLANNING.rglob("*.py"))


@pytest.mark.parametrize("path", PLANNING_SOURCES, ids=lambda p: str(p.relative_to(PLANNING)))
def test_the_planner_cannot_execute_anything(path: Path) -> None:
    """No tool system, capability, graph, agent or OS provider: the planner only plans (FR-019)."""
    forbidden = ("app.tools", "app.capabilities", "app.orchestration", "app.agents", "app.memory")
    used = {
        m
        for m in imported_modules(path)
        if m.startswith(forbidden)
        or (m.startswith("app.providers") and not m.startswith("app.providers.llm"))
    }
    assert not used, f"{path.relative_to(APP)} imports {used}; the planner never executes"


PURE_PLANNING = [
    *sorted((PLANNING / "strategy").glob("*.py")),
    *(
        PLANNING / name
        for name in (
            "task.py",
            "task_graph.py",
            "dependency_resolver.py",
            "scheduler.py",
            "estimator.py",
            "validator.py",
            "schemas.py",
        )
    ),
]


@pytest.mark.parametrize("path", PURE_PLANNING, ids=lambda p: str(p.relative_to(PLANNING)))
def test_planning_logic_is_pure(path: Path) -> None:
    """Strategies, graph, scheduling, estimation and validation use no provider at all (deterministic)."""
    used = {m for m in imported_modules(path) if m.startswith("app.providers")}
    assert not used, f"{path.relative_to(APP)} imports {used}"


def test_the_planning_core_knows_capabilities_only_through_the_planning_capability() -> None:
    users = sorted(
        str(p.relative_to(APP))
        for p in APP.rglob("*.py")
        if PLANNING not in p.parents and any(m.startswith("app.planning") for m in imported_modules(p))
    )
    assert users == [
        "capabilities/planning/capability.py",
        "capabilities/planning/context.py",
        "capabilities/planning/runtime.py",
        "capabilities/planning/tool.py",
        "container.py",  # the composition root hands the planner to the runtime adapter
    ]


KNOWLEDGE = APP / "knowledge"
KNOWLEDGE_SOURCES = sorted(KNOWLEDGE.rglob("*.py"))


@pytest.mark.parametrize("path", KNOWLEDGE_SOURCES, ids=lambda p: str(p.relative_to(KNOWLEDGE)))
def test_knowledge_core_depends_on_abstractions_only(path: Path) -> None:
    """No capability, tool, graph, agent or planner; providers only through their public packages
    (never a concrete store or embedding module); no file access (pathlib)."""
    forbidden = ("app.capabilities", "app.tools", "app.orchestration", "app.agents", "app.planning")
    allowed_providers = ("app.providers.embeddings", "app.providers.vectorstore")
    used = {
        m
        for m in imported_modules(path)
        if m.startswith(forbidden)
        or m == "pathlib"
        or (m.startswith("app.providers") and m not in allowed_providers)
    }
    assert not used, f"{path.relative_to(APP)} imports {used}"


@pytest.mark.parametrize(
    "path",
    [KNOWLEDGE / "chunker.py", *sorted((KNOWLEDGE / "loaders").glob("*.py"))],
    ids=lambda p: str(p.relative_to(KNOWLEDGE)),
)
def test_chunking_and_loading_are_pure(path: Path) -> None:
    """Loaders and the chunker transform text they are given: no provider, no I/O."""
    assert not {m for m in imported_modules(path) if m.startswith("app.providers")}


def test_only_the_knowledge_capability_uses_the_engine() -> None:
    users = sorted(
        str(p.relative_to(APP))
        for p in APP.rglob("*.py")
        if KNOWLEDGE not in p.parents and any(m.startswith("app.knowledge") for m in imported_modules(p))
    )
    assert users == [
        "capabilities/knowledge/capability.py",
        "capabilities/knowledge/runtime.py",
        "capabilities/knowledge/source.py",
        "capabilities/knowledge/tool.py",
        "container.py",  # the composition root hands the engine to the runtime adapter
    ]


MEMORY = APP / "memory"
MEMORY_SOURCES = sorted(MEMORY.rglob("*.py"))


@pytest.mark.parametrize("path", MEMORY_SOURCES, ids=lambda p: str(p.relative_to(MEMORY)))
def test_memory_core_depends_on_abstractions_only(path: Path) -> None:
    """No capability, tool, graph, agent, planner or other engine; providers only through their public
    packages (never the SQLite module or a concrete store); no file access."""
    forbidden = (
        "app.capabilities",
        "app.tools",
        "app.orchestration",
        "app.agents",
        "app.planning",
        "app.knowledge",
    )
    allowed_providers = (
        "app.providers.embeddings",
        "app.providers.vectorstore",
        "app.providers.memorystore",
        "app.providers.llm",
    )
    used = {
        m
        for m in imported_modules(path)
        if m.startswith(forbidden)
        or m in ("pathlib", "sqlite3")
        or (m.startswith("app.providers") and m not in allowed_providers)
    }
    assert not used, f"{path.relative_to(APP)} imports {used}"


def test_only_the_memory_capability_uses_the_engine() -> None:
    users = sorted(
        str(p.relative_to(APP))
        for p in APP.rglob("*.py")
        if MEMORY not in p.parents and any(m.startswith("app.memory") for m in imported_modules(p))
    )
    assert users == [
        "capabilities/documents/service.py",  # reuses the memory engine's secret redaction
        "capabilities/memory/capability.py",
        "capabilities/memory/runtime.py",
        "capabilities/memory/scope.py",
        "capabilities/memory/tool.py",
        "container.py",  # the composition root hands the engine to the runtime adapters
    ]


RUNTIME = APP / "runtime"
RUNTIME_SOURCES = sorted(RUNTIME.rglob("*.py"))


@pytest.mark.parametrize("path", RUNTIME_SOURCES, ids=lambda p: str(p.relative_to(RUNTIME)))
def test_runtime_core_only_orchestrates(path: Path) -> None:
    """No capability, engine, agent or graph: they are reached through ports. Providers only through
    the LLM and execution-store packages; the tool system is the only gateway to the project."""
    forbidden = (
        "app.capabilities",
        "app.planning",
        "app.knowledge",
        "app.memory",
        "app.agents",
        "app.orchestration",
        "app.container",
    )
    allowed_providers = ("app.providers.llm", "app.providers.runtimestore")
    used = {
        m
        for m in imported_modules(path)
        if m.startswith(forbidden)
        or m in ("pathlib", "sqlite3")
        or (m.startswith("app.providers") and m not in allowed_providers)
    }
    assert not used, f"{path.relative_to(APP)} imports {used}"


@pytest.mark.parametrize(
    "name", ["state.py", "context.py", "events.py", "scheduler.py", "hooks.py", "schemas.py"]
)
def test_runtime_model_is_pure(name: str) -> None:
    """State machine, context, events, scheduling and hooks: no provider, no tool system."""
    used = {m for m in imported_modules(RUNTIME / name) if m.startswith(("app.providers", "app.tools"))}
    assert not used, f"runtime/{name} imports {used}"


def test_only_adapters_agents_and_the_composition_root_use_the_runtime() -> None:
    """The runtime's ports are implemented by the capability adapters and by agents; nothing else uses it."""
    users = sorted(
        str(p.relative_to(APP))
        for p in APP.rglob("*.py")
        if RUNTIME not in p.parents
        and (APP / "agents") not in p.parents
        and any(m.startswith("app.runtime") for m in imported_modules(p))
    )
    assert users == [
        "capabilities/knowledge/runtime.py",
        "capabilities/memory/runtime.py",
        "capabilities/planning/runtime.py",
        "capabilities/project/runtime.py",
        "container.py",
    ]


MCP_LAYER = APP / "mcp"
MCP_SERVERS = MCP_LAYER / "servers"
MCP_CORE_SOURCES = sorted(p for p in MCP_LAYER.rglob("*.py") if MCP_SERVERS not in p.parents)


@pytest.mark.parametrize("path", MCP_CORE_SOURCES, ids=lambda p: str(p.relative_to(MCP_LAYER)))
def test_mcp_core_knows_no_capability_engine_or_sdk(path: Path) -> None:
    """The MCP layer uses the tool system, the shared event bus and its provider's contracts only; the
    platform servers (servers/) are entry points built by the composition root."""
    forbidden = (
        "app.capabilities",
        "app.runtime",
        "app.planning",
        "app.knowledge",
        "app.memory",
        "app.agents",
        "app.orchestration",
        "app.container",
    )
    used = {
        m
        for m in imported_modules(path)
        if m.startswith(forbidden)
        or m in ("os", "pathlib.Path")
        or (m.startswith("app.providers") and m != "app.providers.mcp")
    }
    assert not used, f"{path.relative_to(APP)} imports {used}"


@pytest.mark.parametrize("path", sorted((APP / "tools").rglob("*.py")), ids=lambda p: str(p.relative_to(APP)))
def test_tool_system_knows_no_protocol(path: Path) -> None:
    """MCP tools are adapted by the MCP layer: the tool system imports neither MCP nor any provider."""
    used = {m for m in imported_modules(path) if m.startswith(("app.mcp", "app.providers"))}
    assert not used, f"{path.relative_to(APP)} imports {used}"


def test_only_the_composition_root_and_platform_servers_use_the_mcp_layer() -> None:
    users = sorted(
        str(p.relative_to(APP))
        for p in APP.rglob("*.py")
        if MCP_LAYER not in p.parents and any(m.startswith("app.mcp") for m in imported_modules(p))
    )
    assert users == ["container.py"]
    assert {
        m for p in MCP_SERVERS.rglob("*.py") for m in imported_modules(p) if m.startswith("app.runtime")
    } == set()


AGENTS = APP / "agents"
SUPERVISOR = AGENTS / "supervisor"
SPECIALIST_PACKAGES = ("architect", "coder", "tester", "reviewer")


@pytest.mark.parametrize("path", sorted(SUPERVISOR.rglob("*.py")), ids=lambda p: str(p.relative_to(AGENTS)))
def test_the_supervisor_orchestrates_and_never_writes(path: Path) -> None:
    """No specific agent, capability, engine, MCP, tool implementation or OS access: the Supervisor knows
    agents through the shared contract and the registry only, and calls no tool itself."""
    forbidden = (
        *(f"app.agents.{name}" for name in SPECIALIST_PACKAGES),
        "app.capabilities",
        "app.mcp",
        "app.planning",
        "app.knowledge",
        "app.memory",
        "app.tools",
        "app.container",
    )
    used = {
        m
        for m in imported_modules(path)
        if m.startswith(forbidden)
        or m.split(".")[0] in ("os", "pathlib", "subprocess", "shutil")
        or (m.startswith("app.providers") and m != "app.providers.llm")
    }
    assert not used, f"{path.relative_to(APP)} imports {used}"


@pytest.mark.parametrize(
    "path",
    sorted(p for name in (*SPECIALIST_PACKAGES, "base") for p in (AGENTS / name).rglob("*.py")),
    ids=lambda p: str(p.relative_to(AGENTS)),
)
def test_agents_do_not_know_the_supervisor_and_act_through_tools(path: Path) -> None:
    forbidden = ("app.agents.supervisor", "app.capabilities", "app.mcp", "app.container")
    used = {
        m
        for m in imported_modules(path)
        if m.startswith(forbidden) or (m.startswith("app.providers") and m != "app.providers.llm")
    }
    assert not used, f"{path.relative_to(APP)} imports {used}"


def test_the_runtime_knows_no_agent() -> None:
    users = sorted(
        str(p.relative_to(APP))
        for p in (APP / "runtime").rglob("*.py")
        if any(m.startswith("app.agents") for m in imported_modules(p))
    )
    assert users == []


def test_the_chat_agent_package_stays_free_of_the_runtime() -> None:
    """``app.agents.base`` is imported by the LangGraph chat graph, which must not depend on the Runtime:
    the specialist contract is imported from its own module, not re-exported by the package."""
    assert not {m for m in imported_modules(AGENTS / "base" / "__init__.py") if m.startswith("app.runtime")}
    assert not {m for m in imported_modules(AGENTS / "base" / "agent.py") if m.startswith("app.runtime")}


ARCHITECT = AGENTS / "architect"


@pytest.mark.parametrize("path", sorted(ARCHITECT.rglob("*.py")), ids=lambda p: str(p.relative_to(AGENTS)))
def test_the_architect_reaches_facts_through_tools_only(path: Path) -> None:
    """No capability, engine, MCP, Supervisor or provider but the LLM: every fact comes from a tool."""
    forbidden = (
        "app.capabilities",
        "app.planning",
        "app.knowledge",
        "app.memory",
        "app.mcp",
        "app.agents.supervisor",
        "app.container",
    )
    used = {
        m
        for m in imported_modules(path)
        if m.startswith(forbidden)
        or m.split(".")[0] in ("os", "pathlib", "subprocess", "shutil")
        or (m.startswith("app.providers") and m != "app.providers.llm")
    }
    assert not used, f"{path.relative_to(APP)} imports {used}"


@pytest.mark.parametrize(
    "name", ["dependency_analyzer.py", "smell_detector.py", "estimator.py", "strategist.py"]
)
def test_the_architect_analysis_is_pure(name: str) -> None:
    used = {m for m in imported_modules(ARCHITECT / name) if m.startswith(("app.providers", "app.tools"))}
    assert not used, f"architect/{name} imports {used}"


def test_only_the_documents_capability_uses_the_documents_provider() -> None:
    users = sorted(
        str(p.relative_to(APP))
        for p in APP.rglob("*.py")
        if (PROVIDERS / "documents") not in p.parents
        and any(m.startswith("app.providers.documents") for m in imported_modules(p))
    )
    assert users == [
        "capabilities/documents/__init__.py",
        "capabilities/documents/service.py",
        "capabilities/documents/tool.py",
    ]
