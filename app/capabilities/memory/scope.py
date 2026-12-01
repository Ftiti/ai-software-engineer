"""Scope resolution: which project a tool call is about. The project identity is shared with the
knowledge engine (:func:`project_identity`), so both keep their data under the same project key."""

from app.capabilities.filesystem import FilesystemService
from app.capabilities.project import ProjectService
from app.capabilities.project.exceptions import ProjectError
from app.capabilities.project.identity import project_identity
from app.memory.exceptions import InvalidMemory


class ProjectScopes:
    def __init__(self, project: ProjectService, files: FilesystemService) -> None:
        self._project = project
        self._files = files
        self._cache: dict[str, str] = {}

    async def project_id(self, path: str = ".") -> str:
        if path not in self._cache:
            try:
                root = (await self._project.files(path)).root
            except ProjectError as exc:
                raise InvalidMemory(str(exc)) from exc
            self._cache[path] = project_identity(self._files, root)
        return self._cache[path]
