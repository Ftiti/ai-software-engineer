"""Scope resolution: which project a tool call is about. The project identity is shared with the
knowledge engine (:func:`project_identity`), so both keep their data under the same project key."""

from app.capabilities.filesystem import FilesystemService
from app.capabilities.project import ProjectService
from app.capabilities.project.exceptions import ProjectError
from app.capabilities.project.identity import identify_project
from app.memory.exceptions import InvalidMemory


class ProjectScopes:
    def __init__(self, project: ProjectService, files: FilesystemService) -> None:
        self._project = project
        self._files = files
        self._cache: dict[str, str] = {}

    async def project_id(self, path: str = ".") -> str:
        if path not in self._cache:
            try:
                self._cache[path] = await identify_project(self._project, self._files, path)
            except ProjectError as exc:
                raise InvalidMemory(str(exc)) from exc
        return self._cache[path]
