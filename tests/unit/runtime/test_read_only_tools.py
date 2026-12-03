"""Every local tool is classified: read-only tools never change the project (R4, FR-006)."""

from pathlib import Path

from app.container import build_local_tools
from tests.conftest import make_settings

READ_ONLY = {
    # filesystem, code intelligence
    "list_files", "read_file", "analyze_code", "analyze_file", "find_symbol", "find_class", "find_function",
    "search_import", "find_definition", "find_references", "class_hierarchy", "module_dependencies",
    # terminal: running the project's tests checks it, it does not change it (not a sandbox, see README)
    "run_tests", "run_pytest",
    # git: inspection only
    "git_status", "git_diff", "git_log", "git_show", "git_remote",
    # project understanding, planning, knowledge (its index lives outside the project), memory
    "analyze_project", "detect_language", "detect_framework", "detect_architecture", "detect_dependencies",
    "detect_entrypoints", "summarize_project", "create_plan", "analyze_request", "estimate_complexity",
    "validate_plan", "explain_plan", "index_project", "search_knowledge", "retrieve_context", "rebuild_index",
    "remember", "recall", "summarize_memory",
    # documents live outside the project; the module graph is read from the code index
    "save_document", "list_documents", "dependency_graph",
}  # fmt: skip


def test_read_only_classification(tmp_path: Path) -> None:
    tools = build_local_tools(make_settings(fs_workspace_root=tmp_path, git_allow_push=True))
    assert {t.name for t in tools if t.read_only} == READ_ONLY
    modifying = {t.name for t in tools if not t.read_only}
    assert {"write_file", "delete_file", "execute_command", "git_commit", "git_push", "forget"} <= modifying
    assert all(t.spec.read_only == t.read_only for t in tools)
