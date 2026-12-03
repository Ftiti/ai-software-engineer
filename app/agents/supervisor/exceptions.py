"""Errors of the Supervisor. Messages are readable: they reach the developer through the report."""


class SupervisorError(Exception):
    """Base class: an expected failure, reported, never a crash."""


class NoAgentAvailable(SupervisorError):
    """No registered agent can do the task."""


class AgentNotFound(SupervisorError):
    """No agent has this name."""


class AgentAlreadyRegistered(SupervisorError):
    """An agent with this name is already registered."""
