"""A temporary workspace, sample projects written into it, and the engine around them.

The real filesystem and code intelligence services are used (constitution V); version control is a
fake port unless a test builds a real repository.
"""

from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from app.capabilities.code_intelligence import build_code_intelligence_service
from app.capabilities.filesystem import FilesystemService, build_filesystem_service
from app.capabilities.project import ProjectModel, ProjectService, build_project_service
from app.capabilities.project.schemas import VersionControlInfo
from app.config import Settings
from tests.conftest import make_settings
from tests.unit.project.samples import Files


class FakeVersionControl:
    def __init__(self, info: VersionControlInfo | None = None) -> None:
        self.info = info
        self.calls: list[str] = []

    async def probe(self, path: str) -> VersionControlInfo | None:
        self.calls.append(path)
        return self.info


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    root = tmp_path / "workspace"
    root.mkdir()
    return root


def write(root: Path, files: Files) -> None:
    for relative, content in files.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)


@pytest.fixture
def settings(workspace: Path) -> Settings:
    return make_settings(fs_workspace_root=workspace)


@pytest.fixture
def files(settings: Settings) -> FilesystemService:
    return build_filesystem_service(settings)


MakeService = Callable[..., ProjectService]


@pytest.fixture
def make_service(settings: Settings, files: FilesystemService) -> MakeService:
    def make(**overrides: object) -> ProjectService:
        options: dict[str, object] = {"code": build_code_intelligence_service(settings, files)}
        options.update(overrides)
        return build_project_service(settings, files, **options)  # type: ignore[arg-type]

    return make


@pytest.fixture
def service(make_service: MakeService) -> ProjectService:
    return make_service()


Analyze = Callable[..., Awaitable[ProjectModel]]


@pytest.fixture
def analyze(workspace: Path, service: ProjectService) -> Analyze:
    """Write ``files`` into the workspace and return the model of ``path``."""

    async def run(files: Files, path: str = ".") -> ProjectModel:
        write(workspace, files)
        return await service.model(path)

    return run
