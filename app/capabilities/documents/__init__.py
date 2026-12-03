"""Documents capability: reports and designs saved outside the project (never in it)."""

from app.capabilities.base import Capability
from app.capabilities.documents.schemas import DocumentInfo, DocumentList, SavedDocument
from app.capabilities.documents.service import DocumentsService
from app.capabilities.documents.tool import ListDocumentsTool, SaveDocumentTool, documents_tools
from app.capabilities.filesystem import FilesystemService
from app.capabilities.project import ProjectService
from app.config import Settings
from app.providers.documents import DocumentStore

DOCUMENTS_PROMPT = """Documents (save_document, list_documents) are written OUTSIDE the project, in the
platform's documents folder: use them for reports and designs; they never change the project."""


def build_documents_service(
    settings: Settings, project: ProjectService, files: FilesystemService
) -> DocumentsService:
    return DocumentsService(
        DocumentStore(settings.documents_dir, max_bytes=settings.documents_max_bytes), project, files
    )


def build_documents_capability(service: DocumentsService) -> Capability:
    return Capability(name="documents", tools=documents_tools(service), prompt=DOCUMENTS_PROMPT)


__all__ = [
    "DOCUMENTS_PROMPT",
    "DocumentInfo",
    "DocumentList",
    "DocumentsService",
    "ListDocumentsTool",
    "SaveDocumentTool",
    "SavedDocument",
    "build_documents_capability",
    "build_documents_service",
    "documents_tools",
]
