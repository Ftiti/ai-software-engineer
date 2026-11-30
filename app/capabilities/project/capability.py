"""Assembles the project understanding capability:

filesystem service ─► scanner ─┐
ecosystems ─► indexer ─────────┤
frameworks + rules ─► detector ├─► analyzer ─► service (+ cache, + VCS port) ─► tools
frameworks ─► resolver ────────┤
code intelligence ─► port ─────┘
"""

from app.capabilities.base import Capability
from app.capabilities.code_intelligence import CodeIntelligenceService
from app.capabilities.filesystem import FilesystemService
from app.capabilities.git import GitService
from app.capabilities.project.analyzer import ProjectAnalyzer
from app.capabilities.project.cache import InMemoryProjectCache, ProjectCache
from app.capabilities.project.detector import ProjectDetector
from app.capabilities.project.ecosystems import EcosystemRegistry, default_ecosystems
from app.capabilities.project.frameworks import FrameworkRegistry, default_frameworks
from app.capabilities.project.indexer import ProjectIndexer
from app.capabilities.project.integrations import CodeIntelligenceInsight, GitVersionControl
from app.capabilities.project.prompts import PROJECT_PROMPT
from app.capabilities.project.resolver import ProjectResolver
from app.capabilities.project.scanner import ProjectScanner, ScanPolicy
from app.capabilities.project.service import ProjectService
from app.capabilities.project.tool import project_tools
from app.config import Settings


def build_project_service(
    settings: Settings,
    files: FilesystemService,
    *,
    code: CodeIntelligenceService | None = None,
    git: GitService | None = None,
    frameworks: FrameworkRegistry | None = None,
    ecosystems: EcosystemRegistry | None = None,
    cache: ProjectCache | None = None,
) -> ProjectService:
    """``files`` gives safe read access to the workspace. ``code`` and ``git`` are optional: without
    them the model has no code facts (naming, application modules) or no version-control part.
    ``frameworks`` and ``ecosystems`` default to every built-in plug-in."""
    frameworks = frameworks or default_frameworks()
    scanner = ProjectScanner(
        files,
        ScanPolicy(
            max_files=settings.project_max_files,
            ignored_patterns=tuple(settings.project_ignored_patterns),
            max_key_file_bytes=settings.project_max_key_file_bytes,
        ),
    )
    analyzer = ProjectAnalyzer(
        scanner,
        ProjectIndexer(ecosystems or default_ecosystems()),
        ProjectDetector(frameworks),
        ProjectResolver(frameworks),
        code=CodeIntelligenceInsight(code) if code is not None and settings.project_code_insight else None,
    )
    return ProjectService(
        analyzer,
        cache or InMemoryProjectCache(settings.project_cache_size),
        GitVersionControl(git) if git is not None else None,
    )


def build_project_capability(service: ProjectService) -> Capability:
    return Capability(name="project", tools=project_tools(service), prompt=PROJECT_PROMPT)
