"""The Architect: understands the structure of the project and designs; never edits."""

from app.agents.architect.prompts import PROMPT
from app.agents.base.specialist import AgentProfile

PROFILE = AgentProfile(
    name="architect",
    role="Software architect",
    description="Analyses the project's structure and code, inspects components, designs. Read-only.",
    handles=["analyze", "inspect", "design"],
    capabilities=["project", "knowledge", "code_intelligence", "filesystem"],
    may_modify=False,
)

__all__ = ["PROFILE", "PROMPT"]
