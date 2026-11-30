"""Errors of the project understanding engine. Messages are written for the LLM.

Only *invalid requests* are errors. Problems found inside a project (malformed manifest, unreadable
file, failing detector) never stop an analysis: they become ``warnings`` of the Project Model.
"""


class ProjectError(Exception):
    """Base class: an expected failure reported to the caller, never a crash."""


class InvalidProject(ProjectError):
    """The requested path is not an existing folder of the workspace."""


class IntegrationUnavailable(ProjectError):
    """Another capability (code intelligence, git) could not answer; the analysis continues
    without it and reports a warning."""
