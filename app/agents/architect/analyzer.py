"""Fact gathering: everything the Architect knows comes from read-only tools, never from capabilities.

At most four calls: the Project Model (``analyze_project``), the module graph (``dependency_graph``), the
knowledge relevant to the task (``retrieve_context``) and earlier decisions (``recall``). A tool that is
not offered or fails becomes a coverage note: the report says what could not be analysed.
"""

import json
from typing import Any

from pydantic import ValidationError

from app.agents.architect.schemas import (
    ArchitectureFacts,
    CoverageNote,
    GraphFacts,
    Passage,
    ProjectFacts,
)
from app.runtime import ExecutionContext, ToolInvoker, WorkTask
from app.tools import ToolRequest

AREAS = {
    "analyze_project": "structure",
    "dependency_graph": "dependencies",
    "retrieve_context": "knowledge",
    "recall": "previous decisions",
}


class FactGatherer:
    def __init__(self, *, max_modules: int = 2000, knowledge_chars: int = 3000) -> None:
        self._max_modules = max_modules
        self._knowledge_chars = knowledge_chars

    async def gather(
        self, task: WorkTask, context: ExecutionContext, tools: ToolInvoker
    ) -> ArchitectureFacts:
        offered = {spec.name for spec in tools.specs()}
        coverage: list[CoverageNote] = []
        calls = 0
        path = context.project_path

        async def call(name: str, arguments: dict[str, Any]) -> Any:
            nonlocal calls
            if name not in offered:
                coverage.append(
                    CoverageNote(area=AREAS[name], available=False, reason=f"{name} is not available")
                )
                return None
            calls += 1
            result = await tools.call(
                ToolRequest(tool_name=name, arguments=arguments, call_id=f"architect-{name}")
            )
            if not result.ok:
                coverage.append(
                    CoverageNote(area=AREAS[name], available=False, reason=result.error or "failed")
                )
                return None
            coverage.append(CoverageNote(area=AREAS[name], available=True))
            return json.loads(result.output) if isinstance(result.output, str) else result.output

        query = f"{task.title}. {task.description}".strip()[:500] or context.request[:500]
        project = await call("analyze_project", {"path": path})
        graph = await call("dependency_graph", {"path": path, "max_modules": self._max_modules})
        knowledge = await call(
            "retrieve_context", {"query": query, "max_chars": self._knowledge_chars, "path": path}
        )
        decisions = await call(
            "recall", {"query": query, "types": ["project"], "kinds": ["decision"], "k": 5, "path": path}
        )
        graph_facts = _graph(graph)
        if graph_facts is not None and not graph_facts.nodes:
            coverage.append(
                CoverageNote(
                    area="dependencies",
                    available=False,
                    reason="no source file in a language Code Intelligence understands: "
                    "detailed analysis skipped",
                )
            )
            graph_facts = None
        return ArchitectureFacts(
            project=_project(project),
            graph=graph_facts,
            knowledge=_passages(knowledge),
            previous_decisions=_decisions(decisions),
            coverage=coverage,
            tool_calls=calls,
        )


def _project(data: Any) -> ProjectFacts | None:
    if not isinstance(data, dict):
        return None
    info = data.get("project", {})
    architecture = data.get("architecture", {})
    configuration = data.get("configuration", {})
    tests = data.get("tests", {})
    build = data.get("build", {})
    conventions = data.get("conventions", {})
    styles = [m.get("style", "") for m in architecture.get("styles", [])]
    convention_notes = [f"{k}: {v}" for k, v in (conventions.get("naming") or {}).items()]
    for key in ("linters", "formatters", "type_checkers"):
        if conventions.get(key):
            convention_notes.append(f"{key.replace('_', ' ')}: {', '.join(conventions[key])}")
    if conventions.get("line_length"):
        convention_notes.append(f"line length: {conventions['line_length']}")
    return ProjectFacts(
        name=info.get("name", ""),
        type=str(info.get("type", "unknown")),
        description=info.get("description", ""),
        styles=[s for s in styles if s],
        layers=list(architecture.get("layers", [])),
        units=[u.get("path", "") for u in data.get("units", [])],
        languages={
            lang["name"]: round(float(lang.get("share", 0)), 3)
            for lang in data.get("languages", [])
            if lang.get("kind") == "programming"
        },
        frameworks=[
            f"{f['name']}{' ' + f['version'] if f.get('version') else ''}" for f in data.get("frameworks", [])
        ],
        modules=[f"{m.get('path')} ({m.get('kind')})" for m in data.get("modules", [])][:60],
        entry_points=[f"{e.get('path')} ({e.get('kind')})" for e in data.get("entry_points", [])][:30],
        config_files=[c.get("path", "") for c in configuration.get("files", [])],
        ci=[f"{c.get('system')}: {c.get('path')}" for c in configuration.get("ci", [])],
        docker=bool((configuration.get("docker") or {}).get("dockerfiles")),
        test_frameworks=[t.get("name", "") for t in tests.get("frameworks", [])],
        test_directories=list(tests.get("directories", [])),
        test_files=int(tests.get("files", 0)),
        test_commands=[c.get("command", "") for c in tests.get("commands", [])],
        build_tools=[
            t.get("name", "") for t in [*build.get("package_managers", []), *build.get("build_tools", [])]
        ],
        build_commands=[c.get("command", "") for c in build.get("commands", [])][:10],
        conventions=convention_notes,
        external_dependencies=len((data.get("dependencies") or {}).get("external", [])),
        services=[s.get("name", "") for s in architecture.get("services", [])],
    )


def _graph(data: Any) -> GraphFacts | None:
    if not isinstance(data, dict):
        return None
    try:
        return GraphFacts.model_validate(
            {
                "nodes": data.get("nodes", []),
                "edges": data.get("edges", []),
                "external": data.get("external", {}),
                "truncated": data.get("truncated", False),
            },
            strict=False,
        )
    except ValidationError:
        return None


def _passages(data: Any) -> list[Passage]:
    if not isinstance(data, dict):
        return []
    results = data.get("results") or []
    passages = [Passage(citation=r.get("citation", "?"), text=str(r.get("text", ""))[:600]) for r in results]
    if not passages and data.get("context"):
        passages = [
            Passage(citation=", ".join(data.get("citations", [])) or "knowledge", text=data["context"][:1500])
        ]
    return passages


def _decisions(data: Any) -> list[str]:
    if not isinstance(data, dict):
        return []
    return [h["item"]["content"] for h in data.get("hits", []) if isinstance(h, dict) and "item" in h][:5]
