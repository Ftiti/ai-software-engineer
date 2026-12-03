"""The Architecture Report and the Technical Design, in Markdown: saved outside the project with the
``save_document`` tool, key decisions and high risks remembered with the ``remember`` tool."""

from app.agents.architect.schemas import ArchitectureReport, ProjectFacts
from app.runtime import ExecutionContext, ToolInvoker
from app.tools import ToolRequest

MAX_ROWS = 15


class ArchitectureReporter:
    def __init__(self, *, remember: bool = True) -> None:
        self._remember = remember

    def render(self, report: ArchitectureReport) -> str:
        r = report
        facts, analysis = r.facts, r.analysis
        out = [f"# {r.title}", "", f"**Objective**: {r.objective}", ""]
        project = facts.project
        out += ["## Architecture report", ""]
        if project:
            out += [f"- **{label}**: {value}" for label, value in _project_lines(project)]
            out.append("")
        out += ["## Dependency analysis", ""]
        if analysis.components:
            out += [
                "| Component | Modules | Lines | Fan-in | Fan-out | Instability |",
                "|---|---|---|---|---|---|",
            ]
            for c in sorted(analysis.components, key=lambda c: -c.lines)[:MAX_ROWS]:
                out.append(
                    f"| {c.name} | {c.modules} | {c.lines} | {c.fan_in} | {c.fan_out} | {c.instability} |"
                )
            out.append("")
            cycles = [f"{c.level}s: {' → '.join(c.members[:6])}" for c in analysis.cycles]
            out.append(f"- **Cycles**: {'; '.join(cycles) if cycles else 'none'}")
            out.append(f"- **Hubs**: {', '.join(analysis.hubs) or 'none'}")
            api = [f"{a.module} (used by {a.used_by_components} components)" for a in analysis.public_api[:6]]
            out.append(f"- **Public API (most used)**: {'; '.join(api) or 'none'}")
            ext = [f"{name} ({n})" for name, n in list(analysis.external.items())[:12]]
            out.append(f"- **External libraries**: {', '.join(ext) or 'none'}")
        else:
            out.append("Not available (see coverage).")
        out += ["", "## Patterns and smells", ""]
        out += [f"- **{p.name}**: {', '.join(p.where[:4])}" for p in r.patterns[:10]] or [
            "- no pattern recognised"
        ]
        out.append("")
        for s in r.smells[:MAX_ROWS]:
            out.append(
                f"- **{s.kind}** ({s.severity}) — {s.location}: {'; '.join(s.evidence)}. *{s.suggestion}*"
            )
        if not r.smells:
            out.append("- no architectural smell found")
        if r.impact:
            out += ["", "## Impacted components", ""]
            out.append(f"- **Components**: {', '.join(r.impact.components)}")
            out.append(f"- **Starting points**: {'; '.join(r.impact.sources[:8])}")
            for module, users in list(r.impact.dependents.items())[:8]:
                out.append(f"- `{module}` is used by: {', '.join(users[:8])}")
        if r.design and r.strategy:
            out += ["", "## Technical design", "", "### Architecture proposal", "", r.design.proposal, ""]
            if r.design.decisions:
                out += ["### Decisions", "", *[f"- {d}" for d in r.design.decisions], ""]
            if r.design.alternatives:
                out += ["### Alternatives considered", "", *[f"- {a}" for a in r.design.alternatives], ""]
            out += ["### Implementation sequence", ""]
            out += [
                f"{s.order}. **{s.title}**{' — ' + s.details if s.details else ''}"
                for s in r.strategy.sequence
            ]
            if r.strategy.migration_needed:
                out += ["", "### Migration strategy", ""]
                out += [
                    f"{s.order}. {s.title}{' — ' + s.details if s.details else ''}"
                    for s in r.strategy.migration
                ]
            out += ["", "### Rollback strategy", "", *[f"- {x}" for x in r.strategy.rollback]]
            out += [
                "",
                "### Risk analysis",
                "",
                "| Risk | Likelihood | Impact | Mitigation |",
                "|---|---|---|---|",
            ]
            out += [
                f"| {k.description} | {k.likelihood} | {k.impact} | {k.mitigation} |"
                for k in r.strategy.risks
            ]
            out += [
                "",
                "### Acceptance criteria",
                "",
                *[f"- [ ] {c}" for c in r.strategy.acceptance_criteria],
            ]
        if r.estimate:
            e = r.estimate
            out += [
                "",
                "## Complexity",
                "",
                f"**{e.level}** — {e.min_hours:g} to {e.max_hours:g} hours (confidence {e.confidence:.0%})",
                *[f"- {reason}" for reason in e.reasons],
            ]
        if facts.previous_decisions:
            out += ["", "## Previous decisions (memory)", "", *[f"- {d}" for d in facts.previous_decisions]]
        if facts.knowledge:
            out += ["", "## Sources", "", *[f"- {p.citation}" for p in facts.knowledge[:10]]]
        out += ["", "## Coverage", ""]
        out += [
            f"- {c.area}: {'analysed' if c.available else 'not analysed — ' + c.reason}"
            for c in facts.coverage
        ]
        if r.design and r.design.warnings:
            out += [f"- design: {w}" for w in r.design.warnings]
        return "\n".join(out) + "\n"

    async def publish(
        self, report: ArchitectureReport, context: ExecutionContext, tools: ToolInvoker
    ) -> tuple[ArchitectureReport, int]:
        """Save the Markdown and remember the key points; returns the report and the tool calls made."""
        markdown = self.render(report)
        offered = {spec.name for spec in tools.specs()}
        calls = 0
        document = None
        if "save_document" in offered:
            kind = "design" if report.design else "architecture"
            arguments = {
                "kind": kind,
                "title": report.title,
                "content": markdown,
                "path": context.project_path,
            }
            result = await tools.call(
                ToolRequest(tool_name="save_document", arguments=arguments, call_id="arch-save")
            )
            calls += 1
            if result.ok and isinstance(result.output, dict):
                document = str(result.output.get("location"))
        remembered = 0
        if self._remember and "remember" in offered:
            for content, kind, subject, tags in self._memories(report):
                memory: dict[str, object] = {
                    "content": content,
                    "kind": kind,
                    "subject": subject,
                    "tags": tags,
                    "path": context.project_path,
                    "session": context.session_id,
                }
                result = await tools.call(ToolRequest(tool_name="remember", arguments=memory))
                calls += 1
                remembered += result.ok
        final = report.model_copy(
            update={"document": document, "remembered": remembered, "markdown": markdown}
        )
        return final, calls

    @staticmethod
    def _memories(report: ArchitectureReport) -> list[tuple[str, str, str | None, list[str]]]:
        memories: list[tuple[str, str, str | None, list[str]]] = []
        subject = report.impact.components[0] if report.impact and report.impact.components else None
        if report.design:
            for decision in report.design.decisions[:5]:
                memories.append(
                    (
                        f"Architecture decision ({report.task_id}): {decision}",
                        "decision",
                        None,
                        ["architecture"],
                    )
                )
        if report.strategy:
            for risk in report.strategy.risks:
                if risk.impact == "high":
                    memories.append(
                        (
                            f"Architecture risk: {risk.description}. Mitigation: {risk.mitigation}",
                            "fact",
                            None,
                            ["architecture", "risk"],
                        )
                    )
        if subject and memories and report.design:
            content, kind, _, tags = memories[0]
            memories[0] = (content, kind, subject, tags)
        return memories[:8]

    @staticmethod
    def summary(report: ArchitectureReport, limit: int = 2500) -> str:
        """The executive summary returned to the Supervisor (the full report is in the document)."""
        lines = [f"{report.title}."]
        a = report.analysis
        if a.components:
            lines.append(
                f"{len(a.components)} components, {len(a.modules)} modules, {len(a.cycles)} cycle(s), "
                f"{len(a.hubs)} hub(s)."
            )
        if report.smells:
            top = "; ".join(f"{s.kind} at {s.location}" for s in report.smells[:4])
            lines.append(f"Smells: {top}.")
        if report.impact:
            lines.append(f"Impacted components: {', '.join(report.impact.components[:8])}.")
        if report.design:
            lines.append(report.design.proposal[:900])
        if report.strategy:
            lines.append("Sequence: " + " → ".join(s.title for s in report.strategy.sequence[:6]) + ".")
            high = [r.description for r in report.strategy.risks if r.impact == "high"]
            if high:
                lines.append(f"High risks: {'; '.join(high[:3])}.")
        if report.estimate:
            e = report.estimate
            lines.append(
                f"Complexity: {e.level} ({e.min_hours:g}-{e.max_hours:g} h, confidence {e.confidence:.0%})."
            )
        missing = [c.area for c in report.facts.coverage if not c.available]
        if missing:
            lines.append(f"Not analysed: {', '.join(missing)}.")
        if report.document:
            lines.append(f"Full report: {report.document}")
        text = "\n".join(lines)
        return text if len(text) <= limit else text[: limit - 1] + "…"


def _project_lines(project: ProjectFacts) -> list[tuple[str, str]]:
    def joined(values: list[str], empty: str, limit: int = 12) -> str:
        return ", ".join(values[:limit]) or empty

    layers = f"; layers: {', '.join(project.layers)}" if project.layers else ""
    description = f" — {project.description}" if project.description else ""
    tests = joined(project.test_frameworks, "no framework")
    return [
        ("Project", f"{project.name or '?'} ({project.type}){description}"),
        ("Languages", _shares(project.languages)),
        ("Frameworks", joined(project.frameworks, "none detected")),
        ("Architecture style", joined(project.styles, "not detected") + layers),
        ("Units", f"{joined(project.units, '.')}; services: {joined(project.services, 'none')}"),
        ("Entry points", joined(project.entry_points, "none detected", 8)),
        (
            "Build",
            f"{joined(project.build_tools, '?')}; commands: {joined(project.build_commands, 'none', 4)}",
        ),
        (
            "Tests",
            f"{tests}; {project.test_files} test files; command: {joined(project.test_commands, 'none', 2)}",
        ),
        (
            "Configuration",
            f"{len(project.config_files)} files; CI: {joined(project.ci, 'none')}; "
            f"Docker: {'yes' if project.docker else 'no'}",
        ),
        ("Conventions", "; ".join(project.conventions) or "none detected"),
        ("Module boundaries", joined(project.modules, "none detected")),
    ]


def _shares(languages: dict[str, float]) -> str:
    return ", ".join(f"{name} {share:.0%}" for name, share in languages.items()) or "?"
