"""Composition root: the one place where the application's objects are created and wired.

    Settings -> create_llm_provider -> LLMProvider -> BaseAgent -> build_graph -> graph
    Settings -> capabilities (filesystem, code intelligence, terminal, git, project, knowledge, memory,
             planning)
             + MCP tools
             -> ToolRegistry
             -> ToolManager
    Settings -> components + ToolManager -> adapters (plan source, context sources, project identifier)
             + tool loop + response writer + middleware + history -> AgentRuntime   (build_runtime)

Every other module receives its collaborators instead of building them, so swapping a
provider or adding a capability (tools, MCP servers, agents) only changes this module.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.agents.base import BaseAgent
from app.capabilities import Capability
from app.capabilities.code_intelligence import (
    build_code_intelligence_capability,
    build_code_intelligence_service,
)
from app.capabilities.filesystem import (
    FilesystemService,
    build_filesystem_capability,
    build_filesystem_service,
)
from app.capabilities.git import GitService, build_git_capability, build_git_service
from app.capabilities.knowledge import build_knowledge_capability, build_knowledge_engine
from app.capabilities.knowledge.runtime import KnowledgeContextSource
from app.capabilities.memory import build_memory_capability, build_memory_engine
from app.capabilities.memory.runtime import MemoryContextSource, MemoryRecorder
from app.capabilities.planning import build_planner, build_planning_capability
from app.capabilities.planning.runtime import PlannerPlanSource
from app.capabilities.project import ProjectService, build_project_capability, build_project_service
from app.capabilities.project.runtime import WorkspaceProjectIdentifier
from app.capabilities.terminal import build_terminal_capability, build_terminal_service
from app.config import Settings, get_settings
from app.knowledge import KnowledgeEngine
from app.memory import MemoryEngine
from app.orchestration import AgentGraph, build_graph
from app.planning import Planner
from app.providers.llm import LLMProvider, create_llm_provider
from app.providers.mcp import MCPClient, MCPServerRegistry, SessionMCPClient
from app.providers.runtimestore import lazy_execution_store
from app.providers.terminal import LocalTerminalProvider
from app.runtime import (
    AgentRuntime,
    AuthorizationMiddleware,
    AuthorizationPolicy,
    ContextSource,
    Dispatcher,
    ExecutionHistory,
    FallbackResponseWriter,
    LLMResponseWriter,
    LoggingMiddleware,
    MetricsMiddleware,
    MiddlewareChain,
    RateLimitMiddleware,
    Scheduler,
    TemplateResponseWriter,
    ToolLoopHandler,
    TracingMiddleware,
)
from app.tools import BaseTool, ToolManager, ToolRegistry, ToolSpec
from app.tools.adapters import LocalToolAdapter, load_mcp_tools


def build_agent(settings: Settings | None = None, provider: LLMProvider | None = None) -> BaseAgent:
    """Create the default agent. ``provider`` overrides the one selected by the settings."""
    return BaseAgent(provider or create_llm_provider(settings or get_settings()))


def build_application(settings: Settings | None = None) -> AgentGraph:
    """Create the compiled agent graph for the configured provider."""
    return build_graph(build_agent(settings))


@dataclass
class Components:
    """What the composition root built: the capabilities, and the services the runtime adapts."""

    capabilities: list[Capability] = field(default_factory=list)
    files: FilesystemService | None = None
    project: ProjectService | None = None
    planner: Planner | None = None
    knowledge: KnowledgeEngine | None = None
    memory: MemoryEngine | None = None
    llm: LLMProvider | None = None


def build_components(settings: Settings, *, llm: LLMProvider | None = None) -> Components:
    """Capabilities offered to agents, and their services. Each new capability is added here.

    The filesystem service is shared: code intelligence reads the project through it, and the
    terminal and git capabilities use its validator, so every capability has the same workspace
    and the same secrets. Terminal commands and git run through one process provider. The project
    understanding engine reuses the filesystem, code intelligence and git services; the planner
    reads its Project Model and understands requests with ``llm`` (default: the configured provider).
    The knowledge engine reuses the project scanner, the filesystem and code intelligence; the memory
    engine reuses the embedding and vector store providers and summarizes with ``llm``.
    """
    files = build_filesystem_service(settings)
    processes = LocalTerminalProvider()
    code = build_code_intelligence_service(settings, files)
    built = Components(files=files)
    built.capabilities += [build_filesystem_capability(files), build_code_intelligence_capability(code)]
    git: GitService | None = None
    if settings.terminal_enabled:
        terminal = build_terminal_service(settings, files.validator, processes)
        built.capabilities.append(build_terminal_capability(terminal))
    if settings.git_enabled:
        git = build_git_service(settings, files.validator, terminal=processes)
        built.capabilities.append(build_git_capability(git, allow_push=settings.git_allow_push))
    built.project = build_project_service(settings, files, code=code, git=git)
    built.capabilities.append(build_project_capability(built.project))
    if settings.knowledge_enabled:  # the index is opened on first use, never at start-up
        built.knowledge = build_knowledge_engine(settings, project=built.project, files=files, code=code)
        built.capabilities.append(build_knowledge_capability(built.knowledge))
    if (settings.planning_use_llm or settings.memory_enabled) and llm is None:
        llm = create_llm_provider(settings)  # no connection until a request is planned or summarized
    built.llm = llm
    if settings.memory_enabled:  # the memory database is opened on first use, never at start-up
        built.memory = build_memory_engine(settings, llm=llm)
        built.capabilities.append(build_memory_capability(built.memory, built.project, files))
    names = [c.name for c in built.capabilities]
    built.planner = build_planner(settings, llm=llm, project=built.project, capabilities=names)
    built.capabilities.append(
        build_planning_capability(built.planner, store_size=settings.planning_plan_store_size)
    )
    return built


def build_capabilities(settings: Settings, *, llm: LLMProvider | None = None) -> list[Capability]:
    """Capabilities offered to agents (see :func:`build_components`)."""
    return build_components(settings, llm=llm).capabilities


def build_local_tools(settings: Settings) -> list[BaseTool[Any]]:
    """Tools of every capability."""
    return [tool for capability in build_capabilities(settings) for tool in capability.tools]


async def build_tool_manager(
    settings: Settings | None = None,
    *,
    local_tools: list[BaseTool[Any]] | None = None,
    mcp_client: MCPClient | None = None,
) -> ToolManager:
    """Create the tool manager with local tools and the tools of every reachable MCP server.

    ``local_tools`` and ``mcp_client`` override the defaults (used by tests and scripts).
    """
    settings = settings or get_settings()
    tools = build_local_tools(settings) if local_tools is None else local_tools
    registry = ToolRegistry(LocalToolAdapter(tool) for tool in tools)

    client = mcp_client or SessionMCPClient(MCPServerRegistry.from_settings(settings))
    for adapter in await load_mcp_tools(client):
        registry.register(adapter)

    return ToolManager(registry, timeout=settings.tool_timeout)


async def build_runtime(
    settings: Settings | None = None,
    *,
    llm: LLMProvider | None = None,
    tool_manager: ToolManager | None = None,
    mcp_client: MCPClient | None = None,
) -> AgentRuntime:
    """The agent runtime wired to the platform: the planner as plan source, memory and knowledge as
    context sources, the tool loop over the tool manager, the LLM response writer, the middleware chain
    and the execution history (opened on first use).

    ``tool_manager`` and ``mcp_client`` override the defaults (tests and scripts).
    """
    settings = settings or get_settings()
    llm = llm or create_llm_provider(settings)
    built = build_components(settings, llm=llm)
    assert built.planner is not None and built.project is not None and built.files is not None
    tools = tool_manager or await build_tool_manager(
        settings, local_tools=[t for c in built.capabilities for t in c.tools], mcp_client=mcp_client
    )
    catalog = {c.name: [t.name for t in c.tools] for c in built.capabilities}
    local = {name for names in catalog.values() for name in names}
    if mcp_tools := [spec.name for spec in tools.list_tools() if spec.name not in local]:
        catalog["mcp"] = mcp_tools
    policy = AuthorizationPolicy(denied_tools=frozenset(settings.runtime_denied_tools))
    dispatcher = Dispatcher(
        PlannerPlanSource(built.planner),
        tools,
        handlers=[
            ToolLoopHandler(
                llm,
                model=settings.runtime_llm_model,
                max_tool_calls=settings.runtime_max_tool_calls,
                timeout=settings.runtime_task_timeout,
                output_chars=settings.runtime_tool_output_chars,
                context_chars=settings.runtime_knowledge_chars,
            )
        ],
        middleware=MiddlewareChain(
            [
                TracingMiddleware(),
                LoggingMiddleware(),
                MetricsMiddleware(),
                RateLimitMiddleware(
                    settings.runtime_requests_per_minute, settings.runtime_tool_calls_per_minute
                ),
                AuthorizationMiddleware(dispatcher_specs(tools), policy),
            ]
        ),
        catalog=catalog,
        policy=policy,
    )
    sources: list[ContextSource] = []
    if built.memory is not None:
        sources.append(MemoryContextSource(built.memory, max_chars=settings.runtime_memory_chars))
    if built.knowledge is not None:
        sources.append(KnowledgeContextSource(built.knowledge, max_chars=settings.runtime_knowledge_chars))
    runtime = AgentRuntime(
        dispatcher,
        sources=sources,
        response_writer=FallbackResponseWriter(
            LLMResponseWriter(llm, timeout=settings.runtime_response_timeout), TemplateResponseWriter()
        ),
        history=ExecutionHistory(lazy_execution_store(settings)),
        scheduler=Scheduler(settings.runtime_max_parallel),
        project=WorkspaceProjectIdentifier(built.project, built.files),
        max_request_chars=settings.runtime_max_request_chars,
        output_chars=settings.runtime_tool_output_chars,
    )
    if built.memory is not None and settings.runtime_record_conversation:
        recorder = MemoryRecorder(built.memory)
        recorder.subscribe(runtime.events)
        runtime.on_close(recorder.flush)
    return runtime


def dispatcher_specs(tools: ToolManager) -> Callable[[], dict[str, ToolSpec]]:
    """The current tool specs by name (tools may be added after start-up)."""
    return lambda: {spec.name: spec for spec in tools.list_tools()}
