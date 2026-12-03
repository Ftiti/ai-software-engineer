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
from app.agents.base.discovery import AgentBuildContext, AgentDefinition, discover_agents
from app.agents.base.specialist import SpecialistAgent, ToolLoopSpecialist
from app.agents.supervisor import (
    AgentRegistry,
    CompositeSelector,
    Coordinator,
    ExecutionMonitor,
    FallbackSelection,
    LLMSelector,
    RuleSelector,
    SelectionStrategy,
    SupervisorAgent,
    SupervisorReporter,
)
from app.agents.supervisor import RetryPolicy as DelegationRetryPolicy
from app.capabilities import Capability
from app.capabilities.code_intelligence import (
    build_code_intelligence_capability,
    build_code_intelligence_service,
)
from app.capabilities.documents import build_documents_capability, build_documents_service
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
from app.mcp import (
    AuthenticationLayer,
    ConfigFileSource,
    DirectorySource,
    DiscoverySource,
    HealthTracker,
    MCPManager,
    MCPServerClient,
    MCPSession,
    PlatformServersSource,
    RetryPolicy,
    ServerSpec,
    ToolRegistrySync,
)
from app.memory import MemoryEngine
from app.orchestration import AgentGraph, build_graph
from app.planning import Planner
from app.providers.llm import LLMProvider, create_llm_provider
from app.providers.mcp import Connector, Notify, SdkConnector, environment_variable
from app.providers.runtimestore import lazy_execution_store
from app.providers.terminal import LocalTerminalProvider
from app.runtime import (
    AgentRuntime,
    AuthorizationMiddleware,
    AuthorizationPolicy,
    ContextSource,
    Dispatcher,
    EventBus,
    ExecutionHistory,
    FallbackResponseWriter,
    HookPoint,
    LLMResponseWriter,
    LoggingMiddleware,
    MetricsMiddleware,
    MiddlewareChain,
    RateLimitMiddleware,
    ResponseWriter,
    Scheduler,
    TaskHandler,
    TemplateResponseWriter,
    ToolLoopHandler,
    TracingMiddleware,
)
from app.tools import BaseTool, ToolManager, ToolRegistry, ToolSpec
from app.tools.adapters import LocalToolAdapter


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
    # Documents (reports, designs) are written outside the project, never in it.
    built.capabilities.append(
        build_documents_capability(build_documents_service(settings, built.project, files))
    )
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


def build_mcp_manager(
    settings: Settings | None = None,
    *,
    connector: Connector | None = None,
    sources: list[DiscoverySource] | None = None,
    lookup: Callable[[str], str | None] | None = None,
) -> MCPManager:
    """The MCP layer: servers discovered from the platform's packages, the project file and the personal
    folder; one persistent session per server through the SDK connector; secrets from the environment.

    ``connector``, ``sources`` and ``lookup`` override the defaults (tests).
    """
    settings = settings or get_settings()
    auth = AuthenticationLayer(lookup or environment_variable)
    connector = connector or SdkConnector()

    def client(spec: ServerSpec, notify: Notify) -> MCPServerClient:
        session = MCPSession(
            spec,
            connector,
            auth,
            connect_timeout=spec.connect_timeout or settings.mcp_connect_timeout,
            on_notification=notify,
        )
        return MCPServerClient(
            spec,
            session,
            request_timeout=spec.request_timeout or settings.mcp_request_timeout,
            retry=RetryPolicy(
                max_attempts=spec.max_attempts or settings.mcp_max_attempts,
                base_delay=settings.mcp_retry_backoff,
            ),
            tracker=HealthTracker(
                degraded_latency_ms=settings.mcp_degraded_latency_ms, max_failures=settings.mcp_max_failures
            ),
            max_tools=spec.max_tools or settings.mcp_max_tools,
            max_result_chars=settings.mcp_max_result_chars,
        )

    default_sources: list[DiscoverySource] = [
        PlatformServersSource(),
        ConfigFileSource(settings.mcp_config_path),
        DirectorySource(settings.mcp_config_dir),
    ]
    return MCPManager(
        default_sources if sources is None else sources,
        client,
        heartbeat_interval=settings.mcp_heartbeat_interval,
    )


async def build_tool_manager(
    settings: Settings | None = None,
    *,
    local_tools: list[BaseTool[Any]] | None = None,
    mcp_manager: MCPManager | None = None,
) -> ToolManager:
    """Create the tool manager with local tools and the tools of every reachable MCP server.

    MCP tools are kept in sync by events (servers added, removed, reconnected); ``close()`` closes the
    MCP sessions. ``local_tools`` and ``mcp_manager`` override the defaults (tests and scripts).
    """
    settings = settings or get_settings()
    tools = build_local_tools(settings) if local_tools is None else local_tools
    registry = ToolRegistry(LocalToolAdapter(tool) for tool in tools)
    manager = ToolManager(registry, timeout=settings.tool_timeout)
    if mcp_manager is None and settings.mcp_enabled:
        mcp_manager = build_mcp_manager(settings)
    if mcp_manager is not None:
        await mcp_manager.start()
        ToolRegistrySync(mcp_manager, registry).attach()
        manager.on_close(mcp_manager.stop)
    return manager


async def build_runtime(
    settings: Settings | None = None,
    *,
    llm: LLMProvider | None = None,
    tool_manager: ToolManager | None = None,
    mcp_manager: MCPManager | None = None,
) -> AgentRuntime:
    """The agent runtime wired to the platform: the planner as plan source, memory and knowledge as
    context sources, the tool loop over the tool manager, the LLM response writer, the middleware chain
    and the execution history (opened on first use).

    MCP tools join the catalog under the capability their server extends (``"capability"`` in its
    configuration; ``mcp`` by default), and follow servers coming and going.

    ``tool_manager`` and ``mcp_manager`` override the defaults (tests and scripts).
    """
    settings = settings or get_settings()
    llm = llm or create_llm_provider(settings)
    built = build_components(settings, llm=llm)
    assert built.planner is not None and built.project is not None and built.files is not None
    if tool_manager is None and mcp_manager is None and settings.mcp_enabled:
        mcp_manager = build_mcp_manager(settings)
    tools = tool_manager or await build_tool_manager(
        settings,
        local_tools=[t for c in built.capabilities for t in c.tools],
        mcp_manager=mcp_manager,
    )
    local_catalog = {c.name: [t.name for t in c.tools] for c in built.capabilities}

    def catalog() -> dict[str, list[str]]:
        merged = {name: list(names) for name, names in local_catalog.items()}
        for capability, names in (mcp_manager.capabilities() if mcp_manager else {}).items():
            merged.setdefault(capability, []).extend(names)
        return merged

    policy = AuthorizationPolicy(denied_tools=frozenset(settings.runtime_denied_tools))
    bus = EventBus()
    handlers: list[TaskHandler] = [
        ToolLoopHandler(
            llm,
            model=settings.runtime_llm_model,
            max_tool_calls=settings.runtime_max_tool_calls,
            timeout=settings.runtime_task_timeout,
            output_chars=settings.runtime_tool_output_chars,
            context_chars=settings.runtime_knowledge_chars,
        )
    ]
    writer: ResponseWriter = FallbackResponseWriter(
        LLMResponseWriter(llm, timeout=settings.runtime_response_timeout), TemplateResponseWriter()
    )
    supervisor = await build_supervisor(settings, llm, bus) if settings.supervisor_enabled else None
    if supervisor is not None:
        handlers.append(supervisor)
        writer = supervisor.reporter
    dispatcher = Dispatcher(
        PlannerPlanSource(built.planner),
        tools,
        handlers=handlers,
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
        response_writer=writer,
        history=ExecutionHistory(lazy_execution_store(settings)),
        bus=bus,
        scheduler=Scheduler(settings.runtime_max_parallel),
        project=WorkspaceProjectIdentifier(built.project, built.files),
        max_request_chars=settings.runtime_max_request_chars,
        output_chars=settings.runtime_tool_output_chars,
    )
    runtime.on_close(tools.close)
    if supervisor is not None:
        runtime.hooks.register(HookPoint.AFTER_PLANNING, supervisor.review_plan)
    if built.memory is not None and settings.runtime_record_conversation:
        recorder = MemoryRecorder(built.memory)
        recorder.subscribe(runtime.events)
        runtime.on_close(recorder.flush)
    return runtime


def build_agent_registry(settings: Settings, llm: LLMProvider, bus: EventBus | None = None) -> AgentRegistry:
    """The specialized agents, found by scanning ``app.agents`` (no list in the code), each run by the
    Runtime's tool loop with its own instructions, model (``AGENT_MODELS``) and concurrency."""

    def build(definition: AgentDefinition) -> SpecialistAgent:
        profile = definition.profile
        configured = profile.model_copy(
            update={
                "model": (
                    settings.agent_models.get(profile.name) or profile.model or settings.runtime_llm_model
                ),
                "max_concurrency": settings.agent_max_concurrency,
            }
        )
        if definition.factory is not None:  # an agent with its own pipeline (e.g. the Architect)
            return definition.factory(AgentBuildContext(configured, definition.prompt, llm, settings))
        return ToolLoopSpecialist(
            configured,
            definition.prompt,
            llm,
            max_tool_calls=settings.runtime_max_tool_calls,
            output_chars=settings.runtime_tool_output_chars,
            context_chars=settings.runtime_knowledge_chars,
        )

    return AgentRegistry(discover_agents(build), bus=bus)


async def build_supervisor(
    settings: Settings,
    llm: LLMProvider,
    bus: EventBus | None = None,
    *,
    registry: AgentRegistry | None = None,
) -> SupervisorAgent:
    """The Supervisor: rules then the LLM to choose agents, safe retries within the task budget, the
    final report (LLM narrative over a factual table). ``registry`` overrides the discovered agents."""
    monitor = ExecutionMonitor(bus)
    strategies: list[SelectionStrategy] = [RuleSelector()]
    if settings.supervisor_llm_selection:
        strategies.append(
            LLMSelector(llm, timeout=settings.supervisor_llm_timeout, model=settings.runtime_llm_model)
        )
    strategies.append(FallbackSelection())
    registry = registry or build_agent_registry(settings, llm, bus)
    budget = min(
        settings.runtime_task_timeout, settings.supervisor_task_timeout or settings.runtime_task_timeout
    )
    coordinator = Coordinator(
        registry,
        CompositeSelector(strategies),
        monitor,
        retry=DelegationRetryPolicy(settings.supervisor_max_attempts),
        task_timeout=budget,
    )
    reporter = SupervisorReporter(
        monitor,
        llm=llm if settings.supervisor_report_llm else None,
        timeout=settings.runtime_response_timeout,
    )
    return SupervisorAgent(registry, coordinator, monitor, reporter)


def dispatcher_specs(tools: ToolManager) -> Callable[[], dict[str, ToolSpec]]:
    """The current tool specs by name (tools may be added after start-up)."""
    return lambda: {spec.name: spec for spec in tools.list_tools()}
