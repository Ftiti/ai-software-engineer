"""Errors of the Architect agent."""


class ArchitectError(Exception):
    """Base class: an expected failure, reported to the Supervisor."""


class AnalysisUnavailable(ArchitectError):
    """No fact at all could be gathered (no tool available)."""
