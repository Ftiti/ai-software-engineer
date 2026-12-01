"""A sample project in a temporary workspace, and a knowledge engine around it (fake embeddings)."""

from collections.abc import Callable
from pathlib import Path

import pytest

from app.capabilities.code_intelligence import build_code_intelligence_service
from app.capabilities.filesystem import build_filesystem_service
from app.capabilities.knowledge import build_knowledge_engine
from app.capabilities.project import build_project_service
from app.config import Settings
from app.knowledge import KnowledgeEngine
from app.providers.vectorstore import MemoryVectorStore, VectorStore
from tests.conftest import make_settings
from tests.unit.knowledge.fakes import CORPUS, FakeEmbeddings
from tests.unit.project.conftest import write


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    root = tmp_path / "workspace"
    write(root, CORPUS)
    return root


@pytest.fixture
def settings(workspace: Path, tmp_path: Path) -> Settings:
    return make_settings(fs_workspace_root=workspace, knowledge_index_dir=tmp_path / "index")


@pytest.fixture
def embeddings() -> FakeEmbeddings:
    return FakeEmbeddings()


MakeEngine = Callable[..., KnowledgeEngine]


@pytest.fixture
def make_engine(settings: Settings, embeddings: FakeEmbeddings) -> MakeEngine:
    def make(
        store: VectorStore | None = None, *, settings_: Settings | None = None, **options: object
    ) -> KnowledgeEngine:
        active = settings_ or settings
        files = build_filesystem_service(active)
        code = build_code_intelligence_service(active, files)
        project = build_project_service(active, files, code=code)
        return build_knowledge_engine(
            active,
            project=project,
            files=files,
            code=code,
            embeddings=options.pop("embeddings", embeddings),  # type: ignore[arg-type]
            store=store or MemoryVectorStore(),
            **options,  # type: ignore[arg-type]
        )

    return make


@pytest.fixture
def engine(make_engine: MakeEngine) -> KnowledgeEngine:
    return make_engine()
