"""Project understanding engine: turn a repository into a structured, versioned Project Model.

tool.py ─► service.py ─► cache.py
                     └─► analyzer.py ─► scanner.py   (walk + key files, through the filesystem capability)
                                     ─► indexer.py   (files, units, manifests ◄─ ecosystems/)
                                     ─► detector.py  (languages, frameworks ◄─ frameworks/, tools ◄─ rules.py,
                                                      monorepo, services, architecture)
                                     ─► resolver.py  (dependencies, modules, entry points, commands)
integrations.py: ports towards code intelligence and git (optional).
"""

from app.capabilities.project.analyzer import ProjectAnalyzer, Snapshot
from app.capabilities.project.cache import InMemoryProjectCache, ProjectCache
from app.capabilities.project.capability import build_project_capability, build_project_service
from app.capabilities.project.detector import ProjectDetector
from app.capabilities.project.ecosystems import Ecosystem, EcosystemRegistry, Manifest, default_ecosystems
from app.capabilities.project.frameworks import (
    ConventionalEntry,
    FrameworkDetector,
    FrameworkRegistry,
    default_frameworks,
)
from app.capabilities.project.indexer import ProjectContext, ProjectIndex, ProjectIndexer, UnitContext
from app.capabilities.project.integrations import (
    CodeFacts,
    CodeInsight,
    CodeIntelligenceInsight,
    GitVersionControl,
    SourceFile,
    VersionControl,
)
from app.capabilities.project.resolver import ProjectResolver
from app.capabilities.project.scanner import FileReader, ProjectScan, ProjectScanner, ScanPolicy
from app.capabilities.project.schemas import ProjectModel
from app.capabilities.project.service import ProjectService

__all__ = [
    "CodeFacts",
    "CodeInsight",
    "CodeIntelligenceInsight",
    "ConventionalEntry",
    "Ecosystem",
    "EcosystemRegistry",
    "FileReader",
    "FrameworkDetector",
    "FrameworkRegistry",
    "GitVersionControl",
    "InMemoryProjectCache",
    "Manifest",
    "ProjectAnalyzer",
    "ProjectCache",
    "ProjectContext",
    "ProjectDetector",
    "ProjectIndex",
    "ProjectIndexer",
    "ProjectModel",
    "ProjectResolver",
    "ProjectScan",
    "ProjectScanner",
    "ProjectService",
    "ScanPolicy",
    "Snapshot",
    "SourceFile",
    "UnitContext",
    "VersionControl",
    "build_project_capability",
    "build_project_service",
    "default_ecosystems",
    "default_frameworks",
]
