"""Errors of the planner engine. Messages are written for the LLM and the developer."""


class PlanningError(Exception):
    """Base class: an expected failure reported to the caller, never a crash."""


class InvalidRequest(PlanningError):
    """The request cannot be planned: empty, meaningless, off-topic, or its project path is invalid."""


class InterpretationError(PlanningError):
    """No valid analysis of the request could be produced."""


class DependencyError(PlanningError):
    """A task depends on an unknown task, or dependencies form a cycle."""


class PlanNotFound(PlanningError):
    """No stored plan has this identifier."""
