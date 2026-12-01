"""Composition root: the one place where the application's objects are created and wired.

    Settings -> create_llm_provider -> LLMProvider -> BaseAgent -> build_graph -> graph
    Settings -> capabilities (filesystem, code intelligence, terminal, git, project, knowledge, memory,
             planning)
             + MCP tools
             -> ToolRegistry
             -> ToolManager

Every other module receives its collaborators instead of building them, so swapping a
provider or adding a capability (tools, MCP servers, agents) only changes this module.
"""

from typing import Any

from app.agents.base import BaseAgent
from app.capabilities import Capability
from app.capabilities.code_intelligence import (
    build_code_intelligence_capability,
    build_code_intelligence_service,
)
from app.capabilities.filesystem import build_filesystem_capability, build_filesystem_service
from app.capabilities.git import GitService, build_git_capability, build_git_service
from app.capabilities.knowledge import build_knowledge_capability, build_knowledge_engine
from app.capabilities.memory import build_memory_capability, build_memory_engine
from app.capabilities.planning import build_planner, build_planning_capability
from app.capabilities.project import build_project_capability, build_project_service
from app.capabilities.terminal import build_terminal_capability, build_terminal_service
from app.config import Settings, get_settings
from app.orchestration import AgentGraph, build_graph
from app.providers.llm import LLMProvider, create_llm_provider
from app.providers.mcp import MCPClient, MCPServerRegistry, SessionMCPClient
from app.providers.terminal import LocalTerminalProvider
from app.tools import BaseTool, ToolManager, ToolRegistry
from app.tools.adapters import LocalToolAdapter, load_mcp_tools


def build_agent(settings: Settings | None = None, provider: LLMProvider | None = None) -> BaseAgent:
    """Create the default agent. ``provider`` overrides the one selected by the settings."""
    return BaseAgent(provider or create_llm_provider(settings or get_settings()))


def build_application(settings: Settings | None = None) -> AgentGraph:
    """Create the compiled agent graph for the configured provider."""
    return build_graph(build_agent(settings))


def build_capabilities(settings: Settings, *, llm: LLMProvider | None = None) -> list[Capability]:
    """Capabilities offered to agents. Each new capability is added to this list.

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
    capabilities = [
        build_filesystem_capability(files),
        build_code_intelligence_capability(code),
    ]
    git: GitService | None = None
    if settings.terminal_enabled:
        terminal = build_terminal_service(settings, files.validator, processes)
        capabilities.append(build_terminal_capability(terminal))
    if settings.git_enabled:
        git = build_git_service(settings, files.validator, terminal=processes)
        capabilities.append(build_git_capability(git, allow_push=settings.git_allow_push))
    project = build_project_service(settings, files, code=code, git=git)
    capabilities.append(build_project_capability(project))
    if settings.knowledge_enabled:  # the index is opened on first use, never at start-up
        knowledge = build_knowledge_engine(settings, project=project, files=files, code=code)
        capabilities.append(build_knowledge_capability(knowledge))
    if (settings.planning_use_llm or settings.memory_enabled) and llm is None:
        llm = create_llm_provider(settings)  # no connection until a request is planned or summarized
    if settings.memory_enabled:  # the memory database is opened on first use, never at start-up
        memory = build_memory_engine(settings, llm=llm)
        capabilities.append(build_memory_capability(memory, project, files))
    names = [c.name for c in capabilities]
    planner = build_planner(settings, llm=llm, project=project, capabilities=names)
    capabilities.append(build_planning_capability(planner, store_size=settings.planning_plan_store_size))
    return capabilities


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
