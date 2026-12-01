"""The identity of a project, shared by every capability that keeps data per project (knowledge index,
memory): the hash of its absolute folder, so two checkouts are two projects."""

import hashlib
from typing import TYPE_CHECKING

from app.capabilities.filesystem import FilesystemService

if TYPE_CHECKING:
    from app.capabilities.project.service import ProjectService


def project_identity(files: FilesystemService, root: str) -> str:
    absolute = files.validator.workspace_root / root
    return hashlib.sha256(str(absolute).encode()).hexdigest()


async def identify_project(project: "ProjectService", files: FilesystemService, path: str = ".") -> str:
    """The identity of the project at ``path`` (raises ``ProjectError`` for an invalid path)."""
    return project_identity(files, (await project.files(path)).root)
