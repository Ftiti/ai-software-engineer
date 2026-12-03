"""The Coder: implements, fixes, migrates, configures and documents, with minimal changes."""

from app.agents.base.specialist import AgentProfile
from app.agents.coder.prompts import PROMPT

PROFILE = AgentProfile(
    name="coder",
    role="Software engineer",
    description="Implements features, fixes bugs, migrates and configures code, writes documentation.",
    handles=["implement", "fix", "migrate", "configure", "document"],
    capabilities=["filesystem", "code_intelligence", "terminal"],
    may_modify=True,
)

__all__ = ["PROFILE", "PROMPT"]
