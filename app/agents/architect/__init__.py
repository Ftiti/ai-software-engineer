"""The Architect: analyses the project and designs changes (architecture report, dependency analysis,
technical design, risks, implementation plan, complexity). Read-only: it never modifies the project."""

from app.agents.architect.agent import ArchitectAgent
from app.agents.architect.prompts import PROMPT
from app.agents.architect.smell_detector import Thresholds
from app.agents.base.discovery import AgentBuildContext
from app.agents.base.specialist import AgentProfile, SpecialistAgent

PROFILE = AgentProfile(
    name="architect",
    role="Software architect",
    description="Analyses the project's architecture and dependencies, detects smells, designs changes "
    "(strategy, risks, rollback, criteria, complexity). Read-only.",
    handles=["analyze", "inspect", "design"],
    capabilities=["project", "code_intelligence", "knowledge", "memory", "documents", "filesystem"],
    may_modify=False,
)


def build_agent(ctx: AgentBuildContext) -> SpecialistAgent:
    settings = ctx.settings
    return ArchitectAgent(
        ctx.profile,
        ctx.llm,
        thresholds=Thresholds(
            god_lines=settings.architect_god_module_lines,
            god_symbols=settings.architect_god_module_symbols,
            hub_fan=settings.architect_hub_fan,
        ),
        max_modules=settings.architect_max_modules,
        llm_timeout=settings.architect_llm_timeout,
        remember=settings.architect_remember,
    )


__all__ = ["PROFILE", "PROMPT", "ArchitectAgent", "build_agent"]
