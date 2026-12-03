"""The implementation strategy, deterministic: sequence (dependencies first), migration when needed,
rollback, risks and acceptance criteria. The LLM never changes these; it only writes the proposal."""

from collections import defaultdict

from app.agents.architect.dependency_analyzer import strongly_connected
from app.agents.architect.schemas import (
    ArchitectureFacts,
    DependencyAnalysis,
    Impact,
    Risk,
    Smell,
    Step,
    Strategy,
)
from app.runtime import WorkTask


def dependency_order(components: list[str], analysis: DependencyAnalysis) -> list[list[str]]:
    """Groups of impacted components, dependencies first (members of a cycle stay together)."""
    wanted = set(components)
    edges: dict[str, set[str]] = defaultdict(set)
    for edge in analysis.component_edges:
        if edge.source in wanted and edge.target in wanted:
            edges[edge.source].add(edge.target)
    groups = {c: frozenset(cycle) for cycle in strongly_connected(wanted, edges) for c in cycle}
    nodes = sorted({groups.get(c, frozenset({c})) for c in wanted}, key=lambda g: sorted(g))
    depends: dict[frozenset[str], set[frozenset[str]]] = defaultdict(set)
    for a, targets in edges.items():
        for b in targets:
            ga, gb = groups.get(a, frozenset({a})), groups.get(b, frozenset({b}))
            if ga != gb:
                depends[ga].add(gb)
    ordered: list[list[str]] = []
    done: set[frozenset[str]] = set()
    while len(done) < len(nodes):
        ready = [n for n in nodes if n not in done and depends[n] <= done]
        if not ready:  # cannot happen once cycles are grouped; keep a total order anyway
            ready = [n for n in nodes if n not in done][:1]
        for node in ready:
            ordered.append(sorted(node))
            done.add(node)
    return ordered


class Strategist:
    def plan(
        self,
        task: WorkTask,
        facts: ArchitectureFacts,
        analysis: DependencyAnalysis,
        impact: Impact | None,
        smells: list[Smell],
    ) -> Strategy:
        project = facts.project
        test_command = project.test_commands[0] if project and project.test_commands else None
        no_tests = any(s.kind == "missing_tests" and s.severity == "high" for s in smells)
        components = impact.components if impact else []
        api = [a.module for a in analysis.public_api if impact and a.module in impact.seeds]
        steps: list[Step] = []

        def step(title: str, components_: list[str] | None = None, details: str = "") -> None:
            steps.append(
                Step(order=len(steps) + 1, title=title, components=components_ or [], details=details)
            )

        if no_tests and components:
            step(
                "Add tests around the impacted area first",
                components,
                "They protect the change and the rollback.",
            )
        for group in dependency_order(components, analysis):
            label = " + ".join(group)
            together = " (they depend on each other: change them together)" if len(group) > 1 else ""
            step(f"Change {label}{together}", group, _modules_of(group, impact, analysis))
        step(
            "Verify",
            [],
            f"Run {test_command}"
            if test_command
            else "Run the project's checks and test the changed behaviour",
        )
        if api or task.kind in ("implement", "migrate"):
            step("Update the documentation of what changed", [], ", ".join(api) if api else "")
        migration_needed = task.kind == "migrate" or bool(api)
        migration: list[Step] = []
        if migration_needed:
            callers = sorted({u for m in api for u in (impact.dependents.get(m, []) if impact else [])})
            migration = [
                Step(order=1, title="Expand: add the new form next to the old one", components=api),
                Step(
                    order=2,
                    title="Migrate the callers",
                    components=sorted({_component(c, analysis) for c in callers}),
                    details=", ".join(callers[:12]) or "no caller found in the project",
                ),
                Step(order=3, title="Contract: remove the old form once no caller uses it", components=api),
            ]
        rollback = [
            "Make each step a separate commit so it can be reverted alone (git revert).",
            "Keep configuration changes reversible (no deleted keys until the change is validated).",
        ]
        if migration_needed:
            rollback.append(
                "Keep the old path working until the contract step: rolling back is switching callers back."
            )
        if task.kind in ("migrate", "configure") or any(
            "migration" in m for m in (impact.modules if impact else [])
        ):
            rollback.append("Back up data and configuration before a data or schema change.")
        return Strategy(
            sequence=steps,
            migration_needed=migration_needed,
            migration=migration,
            rollback=rollback,
            risks=list(
                {r.description: r for r in self._risks(facts, analysis, impact, smells, api)}.values()
            ),
            acceptance_criteria=self._criteria(task, test_command, api),
        )

    @staticmethod
    def _risks(
        facts: ArchitectureFacts,
        analysis: DependencyAnalysis,
        impact: Impact | None,
        smells: list[Smell],
        api: list[str],
    ) -> list[Risk]:
        risks: list[Risk] = []
        impacted = set(impact.modules) if impact else set()
        paths = {m.path for m in analysis.modules if m.module in impacted}
        for cycle in analysis.cycles:
            if impacted & set(cycle.members):
                risks.append(
                    Risk(
                        description="Changing code inside a dependency cycle "
                        f"({', '.join(cycle.members[:4])})",
                        likelihood="medium",
                        impact="high",
                        mitigation="Change the cycle's members together, or break the cycle first.",
                    )
                )
        for smell in smells:
            if smell.location in paths and smell.kind in ("god_module", "hub_module"):
                risks.append(
                    Risk(
                        description=f"{smell.kind.replace('_', ' ')} in the impacted area: {smell.location}",
                        likelihood="medium",
                        impact="medium",
                        mitigation=smell.suggestion,
                    )
                )
        if api:
            risks.append(
                Risk(
                    description=f"Public API changed ({', '.join(api[:3])}): callers may break",
                    likelihood="high",
                    impact="high",
                    mitigation="Expand / migrate / contract; list and update every caller.",
                )
            )
        if any(s.kind == "missing_tests" and s.severity == "high" for s in smells):
            risks.append(
                Risk(
                    description="No automated tests: regressions may go unnoticed",
                    likelihood="high",
                    impact="high",
                    mitigation="Write tests for the impacted behaviour before changing it.",
                )
            )
        missing = [c.area for c in facts.coverage if not c.available]
        if missing:
            risks.append(
                Risk(
                    description=f"Partial analysis ({', '.join(missing)}): some impact may be unseen",
                    likelihood="medium",
                    impact="medium",
                    mitigation="Review the change with the Reviewer and run the full test suite.",
                )
            )
        return risks

    @staticmethod
    def _criteria(task: WorkTask, test_command: str | None, api: list[str]) -> list[str]:
        criteria = list(task.validation)
        criteria.append(f"`{test_command}` passes" if test_command else "The project's tests and checks pass")
        criteria.append("No new dependency cycle between modules or components")
        criteria.append(
            "Every caller of the changed public API is migrated" if api else "The public API is unchanged"
        )
        if task.kind in ("implement", "migrate"):
            criteria.append("The documentation describes the new behaviour")
        return list(dict.fromkeys(criteria))


def _component(module: str, analysis: DependencyAnalysis) -> str:
    return next((m.component for m in analysis.modules if m.module == module), module)


def _modules_of(group: list[str], impact: Impact | None, analysis: DependencyAnalysis) -> str:
    if impact is None:
        return ""
    members = [m for m in impact.modules if _component(m, analysis) in group]
    return ", ".join(members[:10]) + (" …" if len(members) > 10 else "")
