"""The identity of a project, shared by every capability that keeps data per project (knowledge index,
memory): the hash of its absolute folder, so two checkouts are two projects."""

import hashlib

from app.capabilities.filesystem import FilesystemService


def project_identity(files: FilesystemService, root: str) -> str:
    absolute = files.validator.workspace_root / root
    return hashlib.sha256(str(absolute).encode()).hexdigest()
