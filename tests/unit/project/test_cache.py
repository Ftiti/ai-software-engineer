"""Caching (FR-023, R9) and scalability (NFR-004, SC-003)."""

import time
from pathlib import Path

import pytest

from app.capabilities.project import InMemoryProjectCache, ProjectService
from app.capabilities.project.analyzer import ProjectAnalyzer, Snapshot
from app.capabilities.project.schemas import ProjectModel, VersionControlInfo
from tests.unit.project.conftest import FakeVersionControl, MakeService, write
from tests.unit.project.samples import REACT


@pytest.fixture
def counted(make_service: MakeService, monkeypatch: pytest.MonkeyPatch) -> tuple[ProjectService, list[str]]:
    """A service and the list of roots it actually analyzed (cache misses)."""
    calls: list[str] = []
    original = ProjectAnalyzer.analyze

    def spy(self: ProjectAnalyzer, snapshot: Snapshot) -> ProjectModel:
        calls.append(snapshot.root)
        return original(self, snapshot)

    monkeypatch.setattr(ProjectAnalyzer, "analyze", spy)
    return make_service(), calls


async def test_unchanged_project_is_served_from_the_cache(counted, workspace: Path) -> None:  # type: ignore[no-untyped-def]
    service, calls = counted
    write(workspace, REACT)
    first = await service.model()
    await service.frameworks()
    await service.summary("src")  # inside the project: same root, same cache entry
    assert calls == ["."]
    assert (await service.model()).fingerprint == first.fingerprint


@pytest.mark.parametrize(
    "change",
    [
        lambda root: (root / "src/new.ts").write_text("x"),  # file added
        lambda root: (root / "src/App.tsx").write_text("longer content than before ......"),  # resized
        lambda root: (root / "package.json").write_text(  # key file edited, same size
            (root / "package.json").read_text().replace("dashboard", "dashb0ard")
        ),
        lambda root: (root / "src/App.test.tsx").unlink(),  # file removed
    ],
    ids=["added", "resized", "key-file-edited", "removed"],
)
async def test_changes_invalidate_the_cache(counted, workspace: Path, change) -> None:  # type: ignore[no-untyped-def]
    service, calls = counted
    write(workspace, REACT)
    before = await service.model()
    change(workspace)
    after = await service.model()
    assert calls == [".", "."] and after.fingerprint != before.fingerprint


async def test_refresh_bypasses_the_cache(counted, workspace: Path) -> None:  # type: ignore[no-untyped-def]
    service, calls = counted
    write(workspace, REACT)
    await service.model()
    await service.model(refresh=True)
    assert calls == [".", "."]


async def test_version_control_is_fresh_and_not_cached(make_service: MakeService, workspace: Path) -> None:
    vcs = FakeVersionControl(VersionControlInfo(root=".", branch="main", head="abc1234"))
    service = make_service(git=None)
    service._version_control = vcs
    write(workspace, REACT)
    assert (await service.model()).vcs == vcs.info
    vcs.info = VersionControlInfo(root=".", branch="feature", head="def5678")
    assert (await service.model()).vcs is not None and (await service.model()).vcs.branch == "feature"
    assert vcs.calls == [".", ".", "."]


def test_lru_eviction_and_fingerprint_check() -> None:
    cache = InMemoryProjectCache(max_entries=2)
    models = {name: ProjectModel.model_construct(fingerprint=name) for name in ("a", "b", "c")}
    cache.put("a", "fa", models["a"])
    cache.put("b", "fb", models["b"])
    assert cache.get("a", "fa") is models["a"]  # "a" is now the most recent
    cache.put("c", "fc", models["c"])
    assert cache.get("b", "fb") is None and len(cache) == 2  # least recently used evicted
    assert cache.get("a", "other-fingerprint") is None
    cache.clear()
    assert len(cache) == 0
    with pytest.raises(ValueError):
        InMemoryProjectCache(0)


async def test_ten_thousand_files(make_service: MakeService, workspace: Path) -> None:
    """NFR-004 / SC-003: cold analysis < 10 s, cached answer < 2 s on a 10,000-file project."""
    write(workspace, REACT)
    for package in range(100):
        folder = workspace / "src" / "features" / f"feature{package}"
        folder.mkdir(parents=True)
        for index in range(100):
            (folder / f"component{index}.tsx").write_text("export const C = () => null;\n")
    service = make_service()
    start = time.perf_counter()
    model = await service.model()
    cold = time.perf_counter() - start
    start = time.perf_counter()
    await service.model()
    warm = time.perf_counter() - start
    assert model.scan.files >= 10_000 and not model.scan.truncated
    assert [f.name for f in model.frameworks] == ["React"]
    assert cold < 10, f"cold analysis took {cold:.1f}s"
    assert warm < 2, f"cached answer took {warm:.1f}s"
