"""Base agent abstractions: the chat agent and its shared prompt.

The specialized-agent contract (``base/specialist.py``) and agent discovery (``base/discovery.py``) are
imported from their modules: this package stays free of the Runtime, so the chat graph that uses
``BaseAgent`` does not depend on it.
"""

from app.agents.base.agent import BaseAgent
from app.agents.base.prompt import BASE_SYSTEM_PROMPT

__all__ = ["BASE_SYSTEM_PROMPT", "BaseAgent"]
