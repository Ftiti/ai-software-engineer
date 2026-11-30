"""Scanner and file reader: root detection, walk rules, secrets, budget, parsing warnings (FR-001/002)."""

from pathlib import Path

import pytest

from app.capabilities.filesystem import FilesystemService
from app.capabilities.project.exceptions import InvalidProject
from app.capabilities.project.paths import join, parent
from app.capabilities.project.scanner import ProjectScanner, ScanPolicy
from tests.unit.project.conftest import write

MARKERS = frozenset({"package.json", "composer.json", ".git"})


@pytest.fixture
def scanner(files: FilesystemService) -> ProjectScanner:
    return ProjectScanner(files, ScanPolicy(max_files=100, ignored_patterns=("vendor", "dist", "*.egg-info")))


def test_path_helpers() -> None:
    assert join(".", "a/b") == "a/b" and join("a", "b") == "a/b" and join("a", ".") == "a"
    assert (parent("a/b"), parent("a"), parent(".")) == ("a", ".", None)


def test_find_root_climbs_to_the_nearest_marker(scanner: ProjectScanner, workspace: Path) -> None:
    write(workspace, {"api/composer.json": "{}", "api/src/Http/Kernel.php": "", "notes/todo.txt": ""})
    assert scanner.find_root("api/src/Http", MARKERS) == "api"
    assert scanner.find_root("notes", MARKERS) == "notes"  # no marker up to the workspace: itself


def test_find_root_never_leaves_the_workspace(scanner: ProjectScanner, workspace: Path) -> None:
    (workspace.parent / "package.json").write_text("{}")  # marker above the workspace
    write(workspace, {"src/a.py": ""})
    assert scanner.find_root("src", MARKERS) == "src"


@pytest.mark.parametrize("path", ["missing", "../", "../../etc"])
def test_invalid_folders_are_refused(scanner: ProjectScanner, path: str) -> None:
    with pytest.raises(InvalidProject, match="is not a project folder"):
        scanner.directory(path)


def test_scan_skips_ignored_vendored_and_secret_files(scanner: ProjectScanner, workspace: Path) -> None:
    write(
        workspace,
        {
            "src/app.js": "x",
            "vendor/lib/a.php": "x",
            "dist/bundle.js": "x",
            "node_modules/x/index.js": "x",
            "pkg.egg-info/PKG-INFO": "x",
            ".env": "SECRET=1",
            "id_rsa": "key",
        },
    )
    scan = scanner.scan(".")
    assert [f.path for f in scan.files] == ["src/app.js"]
    assert set(scan.skipped) == {"vendor", "dist", "node_modules", "pkg.egg-info"}
    assert not scan.truncated


def test_scan_does_not_follow_symlinks(scanner: ProjectScanner, workspace: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "stolen.py").write_text("x")
    write(workspace, {"src/a.py": ""})
    (workspace / "link").symlink_to(outside)
    assert [f.path for f in scanner.scan(".").files] == ["src/a.py"]


def test_scan_stops_at_the_file_budget(files: FilesystemService, workspace: Path) -> None:
    write(workspace, {f"f{i:02}.txt": "" for i in range(20)} | {"deep/a.txt": ""})
    scan = ProjectScanner(files, ScanPolicy(max_files=5)).scan(".")
    assert len(scan.files) == 5 and scan.truncated
    assert "PROJECT_MAX_FILES=5" in scan.warnings[-1]


def test_reader_parses_and_warns_without_failing(scanner: ProjectScanner, workspace: Path) -> None:
    write(
        workspace,
        {
            "a.json": '{"x": 1}',
            "b.toml": "[tool.x]\ny = 2\n",
            "c.yaml": "k: [1, 2]\n",
            "setup.cfg": "[flake8]\nmax-line-length = 99\n",
            ".editorconfig": "root = true\n[*]\nindent_size = 2\n",
            "bad.json": "{",
            "bad.yml": "a: [",
            "big.json": "[" + "1," * 200 + "1]",
            "binary.json": "\x00\x01",
        },
    )
    scan = scanner.scan(".")
    reader = ProjectScanner(scanner._files, ScanPolicy(max_key_file_bytes=100)).reader(scan)
    assert reader.data("a.json") == {"x": 1}
    assert reader.data("b.toml") == {"tool": {"x": {"y": 2}}}
    assert reader.data("c.yaml") == {"k": [1, 2]}
    assert reader.data("setup.cfg")["flake8"] == {"max-line-length": "99"}
    assert reader.data(".editorconfig") == {"": {"root": "true"}, "*": {"indent_size": "2"}}
    for broken in ("bad.json", "bad.yml", "big.json", "binary.json", "missing.json"):
        assert reader.data(broken) is None
    joined = "\n".join(reader.warnings)
    assert "'bad.json' is malformed" in joined and "'bad.yml' is malformed" in joined
    assert "'big.json' skipped" in joined and "binary" in joined
    assert "missing.json" not in joined  # absent files are simply absent
    assert set(reader.digests) == {
        "a.json",
        "b.toml",
        "c.yaml",
        "setup.cfg",
        ".editorconfig",
        "bad.json",
        "bad.yml",
    }


def test_reader_never_reads_secret_files(scanner: ProjectScanner, workspace: Path) -> None:
    write(workspace, {".env": "SECRET=1", "x.pem": "key"})
    reader = scanner.reader(scanner.scan("."))
    assert reader.text(".env") is None and reader.text("x.pem") is None
    assert reader.digests == {}


def test_files_ignored_by_the_project_are_not_scanned(scanner: ProjectScanner, workspace: Path) -> None:
    """Generated and local files listed in the root .gitignore are not part of the project."""
    write(
        workspace,
        {
            ".gitignore": "# generated\ngraphify-out/\n*.log\n/local.json\n.env.*\n!.env.example\nsrc/gen/\n",
            "graphify-out/graph.json": "{}",
            "app.log": "x",
            "local.json": "{}",
            "nested/local.json": "{}",  # anchored pattern: only the root one is ignored
            ".env.example": "A=1",
            ".env.production": "A=2",
            "src/gen/x.py": "",
            "src/main.py": "",
        },
    )
    scan = scanner.scan(".")
    assert [f.path for f in scan.files] == [".env.example", ".gitignore", "nested/local.json", "src/main.py"]
    assert set(scan.skipped) == {"graphify-out", "src/gen"}


def test_ignore_rules_follow_git_semantics() -> None:
    from app.capabilities.project.paths import IgnoreRules

    rules = IgnoreRules("build/\n*.py[cod]\n!keep.pyc\ndocs/*.tmp\n")
    assert rules.ignores("build", is_dir=True) and not rules.ignores("build", is_dir=False)
    assert rules.ignores("pkg/a.pyc", is_dir=False) and not rules.ignores("keep.pyc", is_dir=False)
    assert rules.ignores("docs/x.tmp", is_dir=False) and not rules.ignores("other/docs/x.tmp", is_dir=False)
    assert not IgnoreRules("# only a comment\n\n")
