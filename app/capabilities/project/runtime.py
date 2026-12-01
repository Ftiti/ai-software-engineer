"""Adapter: the project identity for the agent runtime (the same identity memory and knowledge use)."""

from app.capabilities.filesystem import FilesystemService
from app.capabilities.project.exceptions import ProjectError
from app.capabilities.project.identity import identify_project
from app.capabilities.project.service import ProjectService
from app.runtime import InvalidRequest


class WorkspaceProjectIdentifier:
    """Implements :class:`app.runtime.ProjectIdentifier`."""

    def __init__(self, project: ProjectService, files: FilesystemService) -> None:
        self._project = project
        self._files = files
        self._cache: dict[str, str] = {}

    async def identify(self, path: str) -> str:
        if path not in self._cache:
            try:
                self._cache[path] = await identify_project(self._project, self._files, path)
            except ProjectError as exc:
                raise InvalidRequest(str(exc)) from exc
        return self._cache[path]
