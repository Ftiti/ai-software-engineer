"""The Tester: writes and runs tests, reports the results faithfully."""

from app.agents.base.specialist import AgentProfile
from app.agents.tester.prompts import PROMPT

PROFILE = AgentProfile(
    name="tester",
    role="Test engineer",
    description="Writes tests and runs the project's checks (tests, reproduction); reports results.",
    handles=["test", "verify"],
    capabilities=["terminal", "filesystem", "code_intelligence"],
    may_modify=True,
)

__all__ = ["PROFILE", "PROMPT"]
