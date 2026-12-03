"""Finds the specialized agents: every sub-package of ``app.agents`` that declares a ``PROFILE`` (an
:class:`AgentProfile`) and a ``PROMPT``. No list of agents exists in the code; a new agent is a package."""

import importlib
import pkgutil
from collections.abc import Callable

from app.agents.base.specialist import AgentProfile, SpecialistAgent


def discover_profiles(package: str = "app.agents") -> list[tuple[AgentProfile, str]]:
    root = importlib.import_module(package)
    found: list[tuple[AgentProfile, str]] = []
    for module in pkgutil.iter_modules(root.__path__):
        if not module.ispkg:
            continue
        loaded = importlib.import_module(f"{package}.{module.name}")
        profile, prompt = getattr(loaded, "PROFILE", None), getattr(loaded, "PROMPT", None)
        if isinstance(profile, AgentProfile) and isinstance(prompt, str):
            found.append((profile, prompt))
    return sorted(found, key=lambda item: item[0].name)


def discover_agents(
    build: Callable[[AgentProfile, str], SpecialistAgent], package: str = "app.agents"
) -> list[SpecialistAgent]:
    """Build every discovered agent with ``build`` (the composition root's factory)."""
    return [build(profile, prompt) for profile, prompt in discover_profiles(package)]
