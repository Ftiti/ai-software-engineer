"""The Reviewer: reviews changes and code, reports problems by severity; never edits."""

from app.agents.base.specialist import AgentProfile
from app.agents.reviewer.prompts import PROMPT

PROFILE = AgentProfile(
    name="reviewer",
    role="Code reviewer",
    description="Reviews diffs and code for bugs, risks and conventions; writes reports. Read-only.",
    handles=["review", "report"],
    capabilities=["git", "code_intelligence", "filesystem"],
    may_modify=False,
)

__all__ = ["PROFILE", "PROMPT"]
