"""Architectural smells and design patterns, each with its evidence (no data, no smell).

| Smell | Rule |
|---|---|
| cyclic_dependency | a strongly connected component of >= 2 modules or components |
| god_module | lines >= god_lines or classes + functions >= god_symbols |
| hub_module | fan-in >= hub_fan and fan-out >= hub_fan / 2 |
| unstable_dependency | a stable component (I < 0.3) depending on an unstable one (I > 0.7) |
| long_functions | >= 3 functions of 60 lines or more in a module |
| missing_tests | no test framework and no test file; or test files but no test command |
| configuration_sprawl | >= 15 configuration files |
"""

import re
from dataclasses import dataclass

from app.agents.architect.schemas import ArchitectureFacts, DependencyAnalysis, Pattern, Smell

PATTERNS: dict[str, re.Pattern[str]] = {
    "Factory": re.compile(r"Factory$|^create_|^build_"),
    "Registry": re.compile(r"Registry$"),
    "Adapter": re.compile(r"Adapter$"),
    "Strategy": re.compile(r"Strategy$|Selector$|Policy$"),
    "Repository": re.compile(r"Repository$|Store$"),
    "Service layer": re.compile(r"Service$"),
    "Facade": re.compile(r"(Engine|Manager|Facade)$"),
    "Observer / events": re.compile(r"(EventBus|Subscriber|Listener|Observer)$"),
    "Middleware": re.compile(r"Middleware$|Chain$"),
    "Command": re.compile(r"Command$|Handler$"),
    "Builder": re.compile(r"Builder$"),
}
MAX_LISTED = 8


@dataclass(frozen=True)
class Thresholds:
    god_lines: int = 800
    god_symbols: int = 40
    hub_fan: int = 10
    long_functions: int = 3
    config_files: int = 15


class SmellDetector:
    def __init__(self, thresholds: Thresholds | None = None) -> None:
        self._t = thresholds or Thresholds()

    def detect(
        self, facts: ArchitectureFacts, analysis: DependencyAnalysis
    ) -> tuple[list[Smell], list[Pattern]]:
        smells = [*self._graph_smells(analysis), *self._project_smells(facts)]
        order = {"high": 0, "medium": 1, "low": 2}
        smells.sort(key=lambda s: (order[s.severity], s.kind, s.location))
        return smells, self._patterns(facts, analysis)

    def _graph_smells(self, analysis: DependencyAnalysis) -> list[Smell]:
        t = self._t
        smells: list[Smell] = []
        for cycle in analysis.cycles:
            smells.append(
                Smell(
                    kind="cyclic_dependency",
                    severity="high",
                    location=f"{cycle.level}s: {', '.join(cycle.members[:MAX_LISTED])}",
                    evidence=[f"{len(cycle.members)} {cycle.level}s depend on each other in a loop"],
                    suggestion="Extract what they share into a module both can depend on, or invert one "
                    "dependency through an interface.",
                )
            )
        for m in analysis.modules:
            if m.lines >= t.god_lines or m.symbols >= t.god_symbols:
                smells.append(
                    Smell(
                        kind="god_module",
                        severity="medium",
                        location=m.path,
                        evidence=[f"{m.lines} lines", f"{m.symbols} classes and functions"],
                        suggestion="Split it by responsibility into smaller modules.",
                    )
                )
            if m.module in analysis.hubs:
                smells.append(
                    Smell(
                        kind="hub_module",
                        severity="medium",
                        location=m.path,
                        evidence=[f"imported by {m.fan_in} modules", f"imports {m.fan_out} modules"],
                        suggestion="Stabilise its interface and make it depend on abstractions; a change "
                        "here ripples widely.",
                    )
                )
        instability = {c.name: c.instability for c in analysis.components}
        for edge in analysis.component_edges:
            a, b = instability.get(edge.source, 0.5), instability.get(edge.target, 0.5)
            if a < 0.3 and b > 0.7:
                smells.append(
                    Smell(
                        kind="unstable_dependency",
                        severity="low",
                        location=f"{edge.source} -> {edge.target}",
                        evidence=[f"instability {a} depends on instability {b}"],
                        suggestion="Invert the dependency: the stable component defines an interface "
                        "that the unstable one implements.",
                    )
                )
        return smells

    def _project_smells(self, facts: ArchitectureFacts) -> list[Smell]:
        t = self._t
        smells: list[Smell] = []
        if facts.graph is not None:
            for node in facts.graph.nodes:
                if node.long_functions >= t.long_functions:
                    smells.append(
                        Smell(
                            kind="long_functions",
                            severity="low",
                            location=node.path,
                            evidence=[f"{node.long_functions} functions of 60 lines or more"],
                            suggestion="Extract smaller functions with names that say what they do.",
                        )
                    )
        project = facts.project
        if project is None:
            return smells
        if not project.test_frameworks and project.test_files == 0:
            smells.append(
                Smell(
                    kind="missing_tests",
                    severity="high",
                    location=project.name or "project",
                    evidence=["no test framework detected", "no test file found"],
                    suggestion="Add tests around the code you are about to change before changing it.",
                )
            )
        elif project.test_files and not project.test_commands:
            smells.append(
                Smell(
                    kind="missing_tests",
                    severity="medium",
                    location=project.name or "project",
                    evidence=[f"{project.test_files} test files", "no command found to run them"],
                    suggestion="Declare how to run the tests (a script, a Makefile target, CI).",
                )
            )
        if len(project.config_files) >= t.config_files:
            smells.append(
                Smell(
                    kind="configuration_sprawl",
                    severity="low",
                    location=project.name or "project",
                    evidence=[f"{len(project.config_files)} configuration files"],
                    suggestion="Consolidate tool configuration (e.g. one pyproject.toml or package.json).",
                )
            )
        return smells

    @staticmethod
    def _patterns(facts: ArchitectureFacts, analysis: DependencyAnalysis) -> list[Pattern]:
        found: dict[str, list[str]] = {}
        nodes = facts.graph.nodes if facts.graph else []
        for node in nodes:
            for name in node.class_names:
                for pattern, rule in PATTERNS.items():
                    if rule.search(name):
                        found.setdefault(pattern, []).append(f"{name} ({node.path})")
        patterns = [
            Pattern(name=name, where=where[:MAX_LISTED], evidence=f"{len(where)} class(es) named so")
            for name, where in sorted(found.items())
            if where
        ]
        if facts.project is not None:
            patterns += [
                Pattern(
                    name=f"{style} architecture",
                    where=facts.project.layers[:MAX_LISTED],
                    evidence="Project Model",
                )
                for style in facts.project.styles
            ]
        return patterns
