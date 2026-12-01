"""Knowledge capability: exposes the knowledge engine (``app/knowledge``) as tools.

tool.py ─► KnowledgeEngine        capability.py builds it
source.py: project scanner + filesystem + code intelligence ─► engine ports (read-only)
"""

from app.capabilities.knowledge.capability import build_knowledge_capability, build_knowledge_engine
from app.capabilities.knowledge.source import CodeIntelligenceStructure, ProjectDocumentSource

__all__ = [
    "CodeIntelligenceStructure",
    "ProjectDocumentSource",
    "build_knowledge_capability",
    "build_knowledge_engine",
]
