"""The analysis pipeline: from a path to a :class:`ProjectModel`.

    path ─► root ─► scan ─► key files + fingerprint      (snapshot: cheap, done on every request)
         ─► index ─► code facts ─► detect ─► resolve ─► understand ─► ProjectModel   (analyze)

:meth:`ProjectAnalyzer.snapshot` is everything needed to decide whether a cached model is still
valid; :meth:`ProjectAnalyzer.analyze` is the expensive part. The analyzer also builds the
"semantic" parts no single detector owns: conventions, test setup, project description, summary.
"""

import hashlib
import json
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from app.capabilities.project.detector import ProjectDetector, ToolScan, language_of
from app.capabilities.project.exceptions import IntegrationUnavailable
from app.capabilities.project.indexer import ProjectContext, ProjectIndexer, UnitContext
from app.capabilities.project.integrations import NO_CODE_FACTS, CodeFacts, CodeInsight
from app.capabilities.project.paths import basename, matches, parent, relative_to
from app.capabilities.project.resolver import ProjectResolver
from app.capabilities.project.rules import (
    DOCKERFILE_PATTERNS,
    EDITOR_CONFIG_FILES,
    ENV_TEMPLATE_PATTERNS,
    INDENT_SIZE_SOURCES,
    LINE_LENGTH_SOURCES,
    MAKEFILE_NAMES,
    TEST_DIRECTORY_NAMES,
    TEST_FILE_PATTERNS,
    TOOL_RULES,
)
from app.capabilities.project.scanner import FileReader, ProjectScan, ProjectScanner
from app.capabilities.project.schemas import (
    SCHEMA_VERSION,
    BuildSystem,
    Command,
    CommandPurpose,
    Configuration,
    Conventions,
    Framework,
    LanguageKind,
    ProjectInfo,
    ProjectModel,
    ProjectType,
    ProjectUnit,
    ScanStats,
    TestSetup,
    ToolCategory,
)

MAX_SUMMARY_WORDS = 400
_SKIPPED_SHOWN = 50
_STYLE_MAJORITY = 0.7
_TYPE_PHRASES = {
    ProjectType.BACKEND: "backend",
    ProjectType.FRONTEND: "front-end",
    ProjectType.FULLSTACK: "full-stack",
    ProjectType.LIBRARY: "library",
    ProjectType.CLI: "command-line",
    ProjectType.MONOREPO: "monorepo",
    ProjectType.MICROSERVICES: "microservices",
    ProjectType.UNKNOWN: "",
}


@dataclass(frozen=True)
class Snapshot:
    """A scanned project with its key files read: enough to check the cache."""

    root: str
    scan: ProjectScan
    reader: FileReader
    fingerprint: str


class ProjectAnalyzer:
    def __init__(
        self,
        scanner: ProjectScanner,
        indexer: ProjectIndexer,
        detector: ProjectDetector,
        resolver: ProjectResolver,
        code: CodeInsight | None = None,
    ) -> None:
        self._scanner = scanner
        self._indexer = indexer
        self._detector = detector
        self._resolver = resolver
        self._code = code
        self._markers = self._root_markers()
        self._key_patterns = self._key_file_patterns()

    # -- Snapshot --------------------------------------------------------------------------------

    def snapshot(self, path: str = ".") -> Snapshot:
        """Find the root, scan it and read its key files. Raises ``InvalidProject``."""
        root = self._scanner.find_root(path, self._markers)
        scan = self._scanner.scan(root)
        reader = self._scanner.reader(scan)
        for file in scan.files:
            if any(matches(relative_to(file.path, root), p) for p in self._key_patterns):
                reader.text(file.path)
        digest = hashlib.sha256()
        digest.update(SCHEMA_VERSION.encode())
        digest.update(json.dumps([(f.path, f.size) for f in scan.files]).encode())
        digest.update(json.dumps(sorted(reader.digests.items())).encode())
        return Snapshot(root=root, scan=scan, reader=reader, fingerprint=digest.hexdigest())

    # -- Analysis --------------------------------------------------------------------------------

    def analyze(self, snapshot: Snapshot) -> ProjectModel:
        scan, reader = snapshot.scan, snapshot.reader
        warnings = list(scan.warnings)
        ctx = self._indexer.build(scan, reader, self._code_facts(scan, warnings))
        detector, resolver = self._detector, self._resolver

        frameworks = detector.frameworks(ctx)
        tools = detector.tools(ctx)
        entry_points = resolver.entry_points(ctx, frameworks)
        docker = detector.docker(ctx, tools)
        services = detector.services(ctx, docker, tools, frameworks)
        monorepo = detector.monorepo(ctx, tools)
        architecture = detector.architecture(ctx, frameworks, entry_points, monorepo, services)
        workspace_packages = monorepo.packages if monorepo is not None and monorepo.tools else []
        commands = resolver.commands(ctx, frameworks, entry_points, tools)
        languages = detector.languages(scan.files)
        primary = next((lang.name for lang in languages if lang.kind is LanguageKind.PROGRAMMING), None)

        warnings += ctx.warnings + reader.warnings
        if not ctx.manifests and not frameworks and primary is None:
            warnings.append("No recognizable project found: no manifest, framework or source code")
        info = ProjectInfo(
            name=next((m.name for m in ctx.root.manifests if m.name), None)
            or self._scanner.folder_name(scan.root),
            root=scan.root,
            type=architecture.type,
            primary_language=primary,
            description=_description(architecture.type, primary, frameworks, tools),
        )
        return ProjectModel(
            project=info,
            languages=languages,
            frameworks=frameworks,
            architecture=architecture,
            units=[self._unit(unit, frameworks) for unit in ctx.units],
            modules=resolver.modules(ctx, frameworks, workspace_packages),
            dependencies=resolver.dependencies(ctx),
            entry_points=entry_points,
            configuration=Configuration(
                files=detector.configuration_files(ctx, frameworks, tools),
                environment=detector.environment(ctx),
                ci=detector.ci(ctx, tools),
                docker=docker,
            ),
            tests=self._tests(ctx, tools, commands),
            build=BuildSystem(
                package_managers=tools.named(ToolCategory.PACKAGE_MANAGER),
                build_tools=tools.named(ToolCategory.BUILD_TOOL),
                commands=commands,
            ),
            conventions=self._conventions(ctx, tools),
            scan=ScanStats(
                files=len(scan.files),
                directories=len(scan.directories),
                bytes=sum(f.size for f in scan.files),
                truncated=scan.truncated,
                skipped_directories=_distinct_names(scan.skipped)[:_SKIPPED_SHOWN],
            ),
            warnings=list(dict.fromkeys(warnings)),
            fingerprint=snapshot.fingerprint,
        )

    def summarize(self, model: ProjectModel) -> str:
        """A short, deterministic description of the project (at most 400 words)."""
        return summarize(model)

    # -- Internals -------------------------------------------------------------------------------

    def _code_facts(self, scan: ProjectScan, warnings: list[str]) -> CodeFacts:
        if self._code is None:
            return NO_CODE_FACTS
        try:
            facts = self._code.facts(scan.root)
        except IntegrationUnavailable as exc:
            warnings.append(str(exc))
            return NO_CODE_FACTS
        return facts.restricted_to(frozenset(f.path for f in scan.files))

    def _root_markers(self) -> frozenset[str]:
        exact = {
            p
            for rule in TOOL_RULES
            if rule.project_wide
            for p in rule.files
            if not any(c in p for c in "*?[/")
        }
        return self._indexer.ecosystems.manifest_names() | exact | {".git"}

    def _key_file_patterns(self) -> tuple[str, ...]:
        patterns = [p for e in self._indexer.ecosystems.ecosystems for p in e.manifest_files]
        patterns += [p for rule in TOOL_RULES for p in rule.files]
        patterns += [p for d in self._detector.frameworks_registry.detectors for p in d.config_files]
        patterns += [*EDITOR_CONFIG_FILES, *ENV_TEMPLATE_PATTERNS, *DOCKERFILE_PATTERNS, *MAKEFILE_NAMES]
        return tuple(dict.fromkeys(patterns))

    def _unit(self, unit: UnitContext, frameworks: Sequence[Framework]) -> ProjectUnit:
        sizes: Counter[str] = Counter()
        for path in unit.files:
            rule = language_of(path)
            if rule is not None and rule.kind is LanguageKind.PROGRAMMING:
                sizes[rule.name] += unit.index.sizes[path] or 1
        languages = [name for name, _ in sorted(sizes.items(), key=lambda item: (-item[1], item[0]))]
        return ProjectUnit(
            path=unit.path,
            name=unit.name,
            ecosystems=unit.ecosystems,
            manifests=[f for m in unit.manifests for f in m.files],
            package_managers=sorted({m.package_manager for m in unit.manifests if m.package_manager}),
            languages=languages,
            frameworks=[f.name for f in frameworks if f.unit == unit.path],
            primary_language=languages[0] if languages else None,
        )

    def _tests(self, ctx: ProjectContext, tools: ToolScan, commands: Sequence[Command]) -> TestSetup:
        directories = sorted(
            d
            for d in ctx.index.directories
            if basename(d).lower() in TEST_DIRECTORY_NAMES and not _inside_test_dir(parent(d) or ".")
        )
        counts: Counter[str] = Counter()
        test_files = 0
        for path in ctx.index.files:
            pattern = next((p for p in TEST_FILE_PATTERNS if matches(path, p)), None)
            if pattern is not None:
                counts[pattern] += 1
                test_files += 1
        return TestSetup(
            frameworks=tools.named(ToolCategory.TEST_FRAMEWORK),
            directories=directories,
            file_patterns=[p for p, _ in counts.most_common()],
            files=test_files,
            commands=[c for c in commands if c.purpose is CommandPurpose.TEST],
        )

    def _conventions(self, ctx: ProjectContext, tools: ToolScan) -> Conventions:
        evidence: list[str] = []
        indent_style = indent_size = line_length = None
        editorconfig = next((p for p in ctx.index.named(".editorconfig") if parent(p) == ctx.root.path), None)
        if editorconfig is not None:
            sections = ctx.reader.data(editorconfig)
            section = _editorconfig_section(sections if isinstance(sections, dict) else {}, ctx.code)
            indent_style = section.get("indent_style")
            indent_size = _int(section.get("indent_size"))
            line_length = _int(section.get("max_line_length"))
            if section:
                evidence.append(f"{editorconfig} sets {', '.join(sorted(section))}")
        for unit in ctx.units:
            for file, key in LINE_LENGTH_SOURCES:
                value = _int(unit.config(file, key))
                if line_length is None and value is not None:
                    line_length = value
                    evidence.append(f"{unit.file(file)}: {key} = {value}")
            for file, key in INDENT_SIZE_SOURCES:
                value = _int(unit.config(file, key))
                if indent_size is None and value is not None:
                    indent_size, indent_style = value, indent_style or "space"
                    evidence.append(f"{unit.file(file)}: {key} = {value}")
        naming: dict[str, str] = {}
        for kind, names in (
            ("class", [n for f in ctx.code.files for n in f.classes]),
            ("function", [n for f in ctx.code.files for n in f.functions]),
        ):
            style, count, total = _dominant_style(names)
            if style is not None:
                naming[kind] = style
                evidence.append(f"{count} of {total} {kind} names are {style}")
        return Conventions(
            indent_style=indent_style,
            indent_size=indent_size,
            line_length=line_length,
            naming=naming,
            linters=[d.name for d in tools.named(ToolCategory.LINTER)],
            formatters=[d.name for d in tools.named(ToolCategory.FORMATTER)],
            type_checkers=[d.name for d in tools.named(ToolCategory.TYPE_CHECKER)],
            evidence=evidence,
        )


# -- Description and summary ------------------------------------------------------------------------


def _description(
    kind: ProjectType, primary: str | None, frameworks: Sequence[Framework], tools: ToolScan
) -> str:
    if kind in (ProjectType.LIBRARY, ProjectType.CLI):
        noun = "library" if kind is ProjectType.LIBRARY else "command-line tool"
        adjective, text = primary or "", f"A {primary + ' ' if primary else ''}{noun}"
    else:
        adjective = " ".join(p for p in (_TYPE_PHRASES[kind], primary) if p)
        text = f"A {adjective} project" if adjective else "A project"
    if adjective[:1].lower() in "aeiou":
        text = "An" + text[1:]
    names = list(dict.fromkeys(f.name for f in frameworks))
    if names:
        text += f" using {_join(names)}"
    managers = [d.name for d in tools.named(ToolCategory.PACKAGE_MANAGER)]
    if managers:
        text += f", managed with {_join(managers)}"
    return text + "."


def summarize(model: ProjectModel) -> str:
    lines = [model.project.description]
    code = [lang for lang in model.languages if lang.kind is LanguageKind.PROGRAMMING][:4]
    if code:
        lines.append("Languages: " + ", ".join(f"{lang.name} ({lang.share:.0%})" for lang in code) + ".")
    if model.frameworks:
        lines.append(
            "Frameworks: "
            + ", ".join(
                f"{f.name}{' ' + f.version if f.version else ''} in {f.unit}" for f in model.frameworks
            )
            + "."
        )
    if model.architecture.styles:
        lines.append(
            "Architecture: "
            + ", ".join(s.name for s in model.architecture.styles[:4])
            + f" ({model.project.type})."
        )
    if len(model.units) > 1:
        lines.append(
            "Units: "
            + ", ".join(
                f"{u.path} ({', '.join(u.frameworks) or u.primary_language or 'files'})"
                for u in model.units[1:8]
            )
            + "."
        )
    if model.architecture.services:
        lines.append("Services: " + ", ".join(s.name for s in model.architecture.services[:8]) + ".")
    entries = [e for e in model.entry_points if e.kind is not None][:5]
    if entries:
        lines.append("Entry points: " + ", ".join(f"{e.path} ({e.kind})" for e in entries) + ".")
    first: dict[CommandPurpose, Command] = {}
    for command in model.build.commands:
        first.setdefault(command.purpose, command)
    if first:
        lines.append(
            "Commands: "
            + "; ".join(
                f"{purpose}: `{c.command}`" + (f" in {c.unit}" if c.unit != model.project.root else "")
                for purpose, c in first.items()
            )
            + "."
        )
    builders = [d.name for d in model.build.build_tools]
    if builders:
        lines.append("Build tools: " + ", ".join(dict.fromkeys(builders)) + ".")
    conventions = model.conventions
    tooling = [d.name for d in model.tests.frameworks]
    tooling += conventions.linters + conventions.formatters + conventions.type_checkers
    if tooling:
        lines.append("Quality tools: " + ", ".join(dict.fromkeys(tooling)) + ".")
    deployment = [p.system for p in model.configuration.ci] + (
        ["Docker"] if model.configuration.docker.dockerfiles else []
    )
    if deployment:
        lines.append("CI/containers: " + ", ".join(dict.fromkeys(deployment)) + ".")
    if model.scan.truncated or model.warnings:
        lines.append(
            f"Note: {len(model.warnings)} warning(s); "
            f"the scan was {'partial' if model.scan.truncated else 'complete'}."
        )
    words = " ".join(lines).split()
    text = "\n".join(lines)
    if len(words) > MAX_SUMMARY_WORDS:
        text = " ".join(words[: MAX_SUMMARY_WORDS - 1]) + " …"
    return text


# -- Helpers ----------------------------------------------------------------------------------------


def _join(items: Sequence[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def _distinct_names(folders: Sequence[str]) -> list[str]:
    """First folder of each name: ``__pycache__`` is reported once, not once per package."""
    seen: set[str] = set()
    distinct = []
    for folder in folders:
        if basename(folder) not in seen:
            seen.add(basename(folder))
            distinct.append(folder)
    return distinct


def _int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value)
    return None


def _inside_test_dir(folder: str) -> bool:
    return any(part.lower() in TEST_DIRECTORY_NAMES for part in folder.split("/"))


def _editorconfig_section(sections: dict[str, dict[str, str]], code: CodeFacts) -> dict[str, str]:
    """``[*]`` merged with the section of the dominant source extension (``[*.py]``)."""
    merged = dict(sections.get("*", {}))
    extensions = Counter(f.path.rsplit(".", 1)[-1] for f in code.files if "." in basename(f.path))
    for extension, _ in extensions.most_common(1):
        for name, values in sections.items():
            if name in (f"*.{extension}",) or (name.startswith("*.{") and extension in name):
                merged.update(values)
    return {k: v for k, v in merged.items() if k in ("indent_style", "indent_size", "max_line_length")}


_SNAKE = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)+$")
_CAMEL = re.compile(r"^[a-z][a-z0-9]*([A-Z][a-z0-9]*)+$")
_PASCAL = re.compile(r"^[A-Z][a-z0-9]+([A-Z][a-z0-9]*)*$")
_UPPER = re.compile(r"^[A-Z][A-Z0-9]*(_[A-Z0-9]+)+$")


def _style(name: str) -> str | None:
    name = name.strip("_")
    for style, pattern in (
        ("snake_case", _SNAKE),
        ("camelCase", _CAMEL),
        ("PascalCase", _PASCAL),
        ("UPPER_CASE", _UPPER),
    ):
        if pattern.match(name):
            return style
    return None  # one lowercase word fits several styles: no information


def _dominant_style(names: Sequence[str]) -> tuple[str | None, int, int]:
    styles = Counter(
        s for name in names if not (name.startswith("__") and name.endswith("__")) and (s := _style(name))
    )
    total = sum(styles.values())
    if not total:
        return None, 0, 0
    style, count = styles.most_common(1)[0]
    return (style, count, total) if count / total >= _STYLE_MAJORITY else (None, count, total)


__all__ = ["MAX_SUMMARY_WORDS", "ProjectAnalyzer", "Snapshot", "summarize"]
