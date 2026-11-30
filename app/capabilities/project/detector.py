"""Detection: what a project *is* — languages, frameworks, tools, CI, containers, environment files,
monorepo, services and architecture.

The detector is language-independent: it evaluates the tables of :mod:`rules`, the framework
plug-ins of :mod:`frameworks` and the manifests of :mod:`ecosystems` against a
:class:`ProjectContext`. Every result carries a confidence and its evidence. A failing framework
detector is reported as a warning and never stops the analysis.
"""

import re
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from fnmatch import fnmatchcase

from app.capabilities.project.frameworks import FrameworkRegistry
from app.capabilities.project.indexer import ProjectContext, UnitContext
from app.capabilities.project.paths import basename, join, normalize, parent, relative_to
from app.capabilities.project.rules import (
    ARCHITECTURE_RULES,
    COMPONENT_FOLDER_NAMES,
    CONFIG_CATEGORY_OF_TOOL,
    EDITOR_CONFIG_FILES,
    ENV_FILE_PATTERNS,
    ENV_TEMPLATE_PATTERNS,
    LANGUAGES,
    MODULE_CONTAINER_NAMES,
    NON_CONFIG_PATTERNS,
    TEST_DIRECTORY_NAMES,
    TOOL_RULES,
    LanguageRule,
    ToolRule,
)
from app.capabilities.project.scanner import ScannedFile
from app.capabilities.project.schemas import (
    Architecture,
    ArchitectureMatch,
    ArchitectureStyle,
    CiPipeline,
    ConfigCategory,
    ConfigFile,
    DockerSetup,
    EntryPoint,
    EntryPointKind,
    EnvironmentFile,
    Framework,
    FrameworkCategory,
    LanguageKind,
    LanguageUsage,
    Monorepo,
    ProjectType,
    Service,
    ToolCategory,
    ToolDetection,
)

_ENV_VARIABLE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")
_BY_EXTENSION = sorted(
    ((ext, rule) for rule in LANGUAGES for ext in rule.extensions), key=lambda item: -len(item[0])
)
_BY_FILENAME = {name: rule for rule in LANGUAGES for name in rule.filenames}
STYLE_THRESHOLD = 0.5


def language_of(path: str) -> LanguageRule | None:
    name = basename(path)
    if name in _BY_FILENAME:
        return _BY_FILENAME[name]
    lowered = name.lower()
    return next((rule for ext, rule in _BY_EXTENSION if lowered.endswith(ext) and lowered != ext), None)


@dataclass
class ToolScan:
    """Tools found, plus the files that revealed them (they are configuration files)."""

    detections: list[ToolDetection] = field(default_factory=list)
    files: list[tuple[str, ToolCategory, str]] = field(default_factory=list)  # (path, category, tool)

    def named(self, category: ToolCategory) -> list[ToolDetection]:
        return [d for d in self.detections if d.category is category]

    def rule_files(self, category: ToolCategory) -> list[tuple[str, str]]:
        return [(path, tool) for path, cat, tool in self.files if cat is category]


class ProjectDetector:
    def __init__(self, frameworks: FrameworkRegistry, tool_rules: Sequence[ToolRule] = TOOL_RULES) -> None:
        self._frameworks = frameworks
        self._tool_rules = tuple(tool_rules)

    @property
    def frameworks_registry(self) -> FrameworkRegistry:
        return self._frameworks

    # -- Languages -------------------------------------------------------------------------------

    def languages(self, files: Iterable[ScannedFile]) -> list[LanguageUsage]:
        counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        kinds: dict[str, LanguageKind] = {}
        for file in files:
            rule = language_of(file.path)
            if rule is None:
                continue
            counts[rule.name][0] += 1
            counts[rule.name][1] += file.size
            kinds[rule.name] = rule.kind
        code_bytes = sum(b for name, (_, b) in counts.items() if kinds[name] is LanguageKind.PROGRAMMING)
        usages = [
            LanguageUsage(
                name=name,
                kind=kinds[name],
                files=n,
                bytes=b,
                share=round(b / code_bytes, 3)
                if kinds[name] is LanguageKind.PROGRAMMING and code_bytes
                else 0.0,
            )
            for name, (n, b) in counts.items()
        ]
        return sorted(
            usages, key=lambda u: (u.kind is not LanguageKind.PROGRAMMING, -u.bytes, -u.files, u.name)
        )

    # -- Frameworks ------------------------------------------------------------------------------

    def frameworks(self, ctx: ProjectContext) -> list[Framework]:
        found: list[Framework] = []
        for unit in ctx.units:
            for detector in self._frameworks.detectors:
                try:
                    framework = detector.detect(unit)
                except Exception as exc:  # a plug-in bug must not break the analysis
                    ctx.warnings.append(
                        f"Framework detector {detector.name!r} failed on {unit.path!r}: {exc}"
                    )
                    continue
                if framework is not None:
                    found.append(framework)
        return sorted(found, key=lambda f: (f.unit != ctx.root.path, f.unit, -f.confidence, f.name))

    # -- Tools -----------------------------------------------------------------------------------

    def tools(self, ctx: ProjectContext) -> ToolScan:
        result = ToolScan()
        merged: dict[tuple[str, ToolCategory], tuple[set[str], set[str], float]] = {}

        def record(
            rule_name: str, category: ToolCategory, unit: str, evidence: list[str], confidence: float
        ) -> None:
            units, proofs, best = merged.get((rule_name, category), (set(), set(), 0.0))
            merged[(rule_name, category)] = (units | {unit}, proofs | set(evidence), max(best, confidence))

        for manifest in ctx.manifests:
            if manifest.package_manager:
                record(
                    manifest.package_manager, ToolCategory.PACKAGE_MANAGER, manifest.unit, manifest.files, 0.9
                )
        for rule in self._tool_rules:
            scopes = [ctx.root] if rule.project_wide else ctx.units
            for unit in scopes:
                files, evidence = self._evaluate(rule, unit, ctx)
                if evidence:
                    confidence = 1.0 if len(evidence) > 1 else 0.9 if files or rule.config else 0.8
                    record(rule.name, rule.category, unit.path, evidence, confidence)
                    result.files += [(path, rule.category, rule.name) for path in files]
        result.detections = sorted(
            (
                ToolDetection(
                    name=name,
                    category=category,
                    units=sorted(units),
                    evidence=sorted(proofs)[:10],
                    confidence=round(confidence, 2),
                )
                for (name, category), (units, proofs, confidence) in merged.items()
            ),
            key=lambda d: (d.category, d.name),
        )
        return result

    def _evaluate(
        self, rule: ToolRule, unit: UnitContext, ctx: ProjectContext
    ) -> tuple[list[str], list[str]]:
        files = ctx.index.files if rule.project_wide else unit.files
        matched = sorted(
            {path for pattern in rule.files for path in ctx.index.glob(pattern, unit.path, files)}
        )
        evidence = [f"{path} exists" for path in matched[:5]]
        for name in rule.dependencies:
            dependency = unit.dependency(name)
            if dependency is not None:
                evidence.append(f"dependency {dependency.name} in {dependency.manifest}")
        for file, key in rule.config:
            if unit.config(file, key) is not None:
                evidence.append(f"{unit.file(file)} configures {key.split('=')[0]}")
        return matched, evidence

    # -- Configuration ---------------------------------------------------------------------------

    def docker(self, ctx: ProjectContext, tools: ToolScan) -> DockerSetup:
        container_files = [p for p, tool in tools.rule_files(ToolCategory.CONTAINER)]
        dockerfiles = sorted(
            {p for p in container_files if not basename(p).startswith(".") and "compose" not in p}
        )
        compose_files = sorted({p for p in container_files if "compose" in basename(p)})
        services: list[Service] = []
        for compose in compose_files:
            data = ctx.reader.data(compose)
            declared = data.get("services") if isinstance(data, dict) else None
            for name, spec in (declared if isinstance(declared, dict) else {}).items():
                spec = spec if isinstance(spec, dict) else {}
                build = spec.get("build")
                context = (
                    build
                    if isinstance(build, str)
                    else build.get("context", ".")
                    if isinstance(build, dict)
                    else None
                )
                services.append(
                    Service(
                        name=str(name),
                        path=normalize(join(parent(compose) or ".", str(context)))
                        if context is not None
                        else None,
                        image=str(spec["image"]) if spec.get("image") else None,
                        source=compose,
                    )
                )
        return DockerSetup(dockerfiles=dockerfiles, compose_files=compose_files, services=services)

    def ci(self, ctx: ProjectContext, tools: ToolScan) -> list[CiPipeline]:
        pipelines = []
        for path, system in tools.rule_files(ToolCategory.CI):
            data = ctx.reader.data(path) if path.endswith((".yml", ".yaml")) else None
            name = data.get("name") if isinstance(data, dict) and isinstance(data.get("name"), str) else None
            pipelines.append(CiPipeline(system=system, path=path, name=name))
        return sorted(pipelines, key=lambda p: (p.system, p.path))

    def environment(self, ctx: ProjectContext) -> list[EnvironmentFile]:
        found = []
        for path in ctx.index.files:
            name = basename(path)
            if any(fnmatchcase(name, p) for p in ENV_TEMPLATE_PATTERNS):
                text = ctx.reader.text(path) or ""
                variables = sorted(
                    {m.group(1) for line in text.splitlines() if (m := _ENV_VARIABLE.match(line))}
                )
                found.append(EnvironmentFile(path=path, template=True, variables=variables))
            elif any(fnmatchcase(name, p) for p in ENV_FILE_PATTERNS):
                found.append(EnvironmentFile(path=path, template=False))  # never read: may hold secrets
        return found

    def configuration_files(
        self, ctx: ProjectContext, frameworks: Iterable[Framework], tools: ToolScan
    ) -> list[ConfigFile]:
        files: dict[str, ConfigFile] = {}

        def add(path: str, category: ConfigCategory, tool: str | None) -> None:
            files.setdefault(path, ConfigFile(path=path, category=category, tool=tool))

        for framework in frameworks:
            detector = self._frameworks.get(framework.name)
            unit = next(u for u in ctx.units if u.path == framework.unit)
            for pattern in detector.config_files if detector else ():
                for path in unit.find(pattern):
                    add(path, ConfigCategory.FRAMEWORK, framework.name)
        for manifest in ctx.manifests:
            for path in manifest.files:
                add(path, ConfigCategory.PACKAGE, manifest.ecosystem)
        for path, category, tool in tools.files:
            if not any(
                fnmatchcase(basename(path), p) or fnmatchcase(path, f"*{p}") for p in NON_CONFIG_PATTERNS
            ):
                add(path, CONFIG_CATEGORY_OF_TOOL[category], tool)
        for pattern in EDITOR_CONFIG_FILES:
            for path in ctx.index.glob(pattern):
                add(path, ConfigCategory.EDITOR, None)
        for env in self.environment(ctx):
            add(env.path, ConfigCategory.ENVIRONMENT, None)
        return sorted(files.values(), key=lambda f: f.path)

    # -- Monorepo and services -------------------------------------------------------------------

    def monorepo(self, ctx: ProjectContext, tools: ToolScan) -> Monorepo | None:
        tool_names = [d.name for d in tools.named(ToolCategory.MONOREPO_TOOL)]
        evidence = [e for d in tools.named(ToolCategory.MONOREPO_TOOL) for e in d.evidence]
        globs: list[str] = []
        for manifest in ctx.root.manifests:
            if manifest.workspaces:
                globs += manifest.workspaces
                if manifest.workspace_tool:
                    tool_names.append(manifest.workspace_tool)
                evidence.append(f"workspaces {manifest.workspaces} in {manifest.path}")
        members = [u for u in ctx.units[1:] if _in_workspaces(u.path, ctx.root.path, globs)] if globs else []
        independent = [u for u in ctx.units[1:] if u.manifests]
        if not tool_names and len(independent) < 2:
            return None
        if not tool_names:
            evidence.append(f"{len(independent)} independent project units")
        packages = members or independent
        return Monorepo(
            tools=sorted(set(tool_names)),
            packages=sorted(u.path for u in packages),
            evidence=sorted(set(evidence)),
        )

    def services(
        self, ctx: ProjectContext, docker: DockerSetup, tools: ToolScan, frameworks: Sequence[Framework]
    ) -> tuple[list[Service], list[str]]:
        """Separately deployable *back-end* services built from the project, and the evidence.

        A front-end unit served next to its API (backend + frontend) is a full-stack application,
        not a microservice: units whose frameworks are all front-end are not counted.
        """
        frontend_only = {
            unit.path
            for unit in ctx.units
            if (kinds := {f.category for f in frameworks if f.unit == unit.path})
            and kinds <= {FrameworkCategory.FRONTEND}
        }

        def counted(path: str | None) -> bool:
            return path is not None and path != ctx.root.path and ctx.unit_of(path).path not in frontend_only

        built = {s.path: s for s in docker.services if counted(s.path)}
        evidence = [f"{s.source} builds service {s.name!r} from {s.path}" for s in built.values()]
        services = list(built.values())
        if len(services) < 2:
            units_with_dockerfile = {
                ctx.unit_of(p).path for p in docker.dockerfiles if counted(ctx.unit_of(p).path)
            }
            if len(units_with_dockerfile) >= 2:
                services = [
                    Service(name=basename(u), path=u, source=join(u, "Dockerfile"))
                    for u in sorted(units_with_dockerfile)
                ]
                evidence = [f"{u} has its own Dockerfile" for u in sorted(units_with_dockerfile)]
        if len(services) < 2:
            deployments = []
            for path, _ in tools.rule_files(ToolCategory.ORCHESTRATION):
                for doc in ctx.reader.yaml_documents(path):
                    if isinstance(doc, dict) and doc.get("kind") == "Deployment":
                        name = (doc.get("metadata") or {}).get("name", "deployment")
                        deployments.append(Service(name=str(name), source=path))
            if len(deployments) >= 2:
                services, evidence = deployments, [f"{s.source} deploys {s.name!r}" for s in deployments]
        return (sorted(services, key=lambda s: s.name), evidence) if len(services) >= 2 else ([], [])

    # -- Architecture ----------------------------------------------------------------------------

    def architecture(
        self,
        ctx: ProjectContext,
        frameworks: Sequence[Framework],
        entry_points: Sequence[EntryPoint],
        monorepo: Monorepo | None,
        services: tuple[list[Service], list[str]],
    ) -> Architecture:
        styles: dict[ArchitectureStyle, tuple[float, set[str]]] = {}
        layers: set[str] = set()

        def add(style: ArchitectureStyle, confidence: float, evidence: Iterable[str]) -> None:
            best, proofs = styles.get(style, (0.0, set()))
            styles[style] = (max(best, confidence), proofs | set(evidence))

        for unit in ctx.units:
            folders = _folders_by_name(unit)
            for rule in ARCHITECTURE_RULES:
                hits = [
                    next((f for n in group for f in folders.get(_norm(n), [])), None) for group in rule.groups
                ]
                matched = [h for h in hits if h is not None]
                if len(matched) >= rule.required:
                    add(
                        rule.style,
                        round(len(matched) / len(rule.groups), 2),
                        [f"folders {', '.join(matched)}"],
                    )
                    if rule.style is not ArchitectureStyle.MVC:
                        layers.update(matched)
            for name in MODULE_CONTAINER_NAMES:
                for folder in folders.get(_norm(name), []):
                    children = [d for d in ctx.index.directories if parent(d) == folder]
                    if len(children) >= 2:
                        add(ArchitectureStyle.MODULAR, 0.7, [f"{folder} holds {len(children)} modules"])
            unit_frameworks = [f for f in frameworks if f.unit == unit.path]
            if any(f.category is not FrameworkCategory.BACKEND for f in unit_frameworks):
                for name in COMPONENT_FOLDER_NAMES:
                    for folder in folders.get(name, [])[:1]:
                        add(ArchitectureStyle.COMPONENT_BASED, 0.8, [f"{folder} holds UI components"])

        for framework in frameworks:
            detector = self._frameworks.get(framework.name)
            if detector is not None and detector.architecture is not None:
                add(
                    detector.architecture,
                    0.7,
                    [f"{framework.name} follows the {detector.architecture.value} style"],
                )

        service_list, service_evidence = services
        if service_list:
            add(ArchitectureStyle.MICROSERVICES, 0.9, service_evidence)
        if monorepo is not None:
            add(ArchitectureStyle.MONOREPO, 1.0 if monorepo.tools else 0.6, monorepo.evidence)
        app_units = {f.unit for f in frameworks if f.category is not FrameworkCategory.FRONTEND}
        if not service_list and len(app_units) == 1 and not (monorepo and monorepo.tools):
            add(ArchitectureStyle.MONOLITH, 0.6, [f"one deployable application in {next(iter(app_units))}"])

        kinds = {e.kind for e in entry_points}
        ecosystems = {m.ecosystem for m in ctx.manifests}
        declared_cli = [e for e in entry_points if e.kind is EntryPointKind.CLI and e.source in ecosystems]
        if declared_cli and not frameworks:
            add(
                ArchitectureStyle.CLI,
                0.7,
                [f"command-line entry point {e.command or e.path}" for e in declared_cli],
            )
        libraries = [m for m in ctx.manifests if m.library]
        if libraries and not frameworks and not kinds & {EntryPointKind.WEB, EntryPointKind.FRONTEND}:
            add(
                ArchitectureStyle.LIBRARY,
                0.7 if not declared_cli else 0.5,
                [f"{m.path} declares a package" for m in libraries],
            )

        matches = sorted(
            (
                ArchitectureMatch(name=style.value, style=style, confidence=conf, evidence=sorted(proofs))
                for style, (conf, proofs) in styles.items()
                if conf >= STYLE_THRESHOLD
            ),
            key=lambda m: (-m.confidence, m.name),
        )
        return Architecture(
            type=project_type(frameworks, {m.style for m in matches}, monorepo, service_list),
            styles=matches,
            monorepo=monorepo,
            services=service_list,
            layers=sorted(layers),
        )


def project_type(
    frameworks: Sequence[Framework],
    styles: set[ArchitectureStyle],
    monorepo: Monorepo | None,
    services: Sequence[Service],
) -> ProjectType:
    categories = {f.category for f in frameworks}
    if len(services) >= 2:
        return ProjectType.MICROSERVICES
    if monorepo is not None and monorepo.tools:
        return ProjectType.MONOREPO
    if (
        FrameworkCategory.FULLSTACK in categories
        or {FrameworkCategory.BACKEND, FrameworkCategory.FRONTEND} <= categories
    ):
        return ProjectType.FULLSTACK
    if FrameworkCategory.BACKEND in categories:
        return ProjectType.BACKEND
    if FrameworkCategory.FRONTEND in categories:
        return ProjectType.FRONTEND
    if ArchitectureStyle.CLI in styles:
        return ProjectType.CLI
    if ArchitectureStyle.LIBRARY in styles:
        return ProjectType.LIBRARY
    if monorepo is not None:
        return ProjectType.MONOREPO
    return ProjectType.UNKNOWN


def _norm(name: str) -> str:
    return name.lower().replace("-", "").replace("_", "")


def _folders_by_name(unit: UnitContext) -> dict[str, list[str]]:
    """Folders of the unit by normalised name, test folders (and their content) excluded."""
    folders: dict[str, list[str]] = defaultdict(list)
    for folder in sorted(unit.directories, key=lambda d: (d.count("/"), d)):
        parts = relative_to(folder, unit.path).split("/")
        if any(p.lower() in TEST_DIRECTORY_NAMES for p in parts):
            continue
        folders[_norm(basename(folder))].append(folder)
    return folders


def _in_workspaces(path: str, root: str, globs: Sequence[str]) -> bool:
    relative = relative_to(path, root)
    return any(fnmatchcase(relative, g.rstrip("/").removeprefix("./")) for g in globs)
