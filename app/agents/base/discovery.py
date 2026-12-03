"""Finds the specialized agents: every sub-package of ``app.agents`` that declares a ``PROFILE`` (an
:class:`AgentProfile`) and a ``PROMPT``. No list of agents exists in the code; a new agent is a package.

A package may also declare ``build_agent(ctx: AgentBuildContext) -> SpecialistAgent`` when it is more than
the generic tool-loop agent (the Architect runs its own analysis pipeline).
"""

import importlib
import pkgutil
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.agents.base.specialist import AgentProfile, SpecialistAgent
from app.providers.llm import LLMProvider


@dataclass(frozen=True)
class AgentBuildContext:
    """What a package's ``build_agent`` receives from the composition root."""

    profile: AgentProfile
    prompt: str
    llm: LLMProvider
    settings: Any  # app.config.Settings (agents read their own options from it)


AgentFactory = Callable[[AgentBuildContext], SpecialistAgent]


@dataclass(frozen=True)
class AgentDefinition:
    profile: AgentProfile
    prompt: str
    factory: AgentFactory | None = None


def discover_definitions(package: str = "app.agents") -> list[AgentDefinition]:
    root = importlib.import_module(package)
    found: list[AgentDefinition] = []
    for module in pkgutil.iter_modules(root.__path__):
        if not module.ispkg:
            continue
        loaded = importlib.import_module(f"{package}.{module.name}")
        profile, prompt = getattr(loaded, "PROFILE", None), getattr(loaded, "PROMPT", None)
        if isinstance(profile, AgentProfile) and isinstance(prompt, str):
            factory = getattr(loaded, "build_agent", None)
            found.append(AgentDefinition(profile, prompt, factory if callable(factory) else None))
    return sorted(found, key=lambda d: d.profile.name)


def discover_profiles(package: str = "app.agents") -> list[tuple[AgentProfile, str]]:
    return [(d.profile, d.prompt) for d in discover_definitions(package)]


def discover_agents(
    build: Callable[[AgentDefinition], SpecialistAgent], package: str = "app.agents"
) -> list[SpecialistAgent]:
    """Build every discovered agent with ``build`` (the composition root's factory)."""
    return [build(definition) for definition in discover_definitions(package)]
