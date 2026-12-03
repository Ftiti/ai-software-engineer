"""Documents tools. They never change the project (documents live outside it), so they are read-only."""

from typing import Any

from pydantic import BaseModel

from app.capabilities.base import AsyncCapabilityTool
from app.capabilities.documents.schemas import ListDocumentsRequest, SaveDocumentRequest
from app.capabilities.documents.service import DocumentsService
from app.capabilities.project.exceptions import ProjectError
from app.providers.documents import DocumentStoreError
from app.tools import BaseTool


class _DocumentsTool(AsyncCapabilityTool[Any]):
    errors = (DocumentStoreError, ProjectError)
    read_only = True  # writes outside the project only

    def __init__(self, service: DocumentsService) -> None:
        self._service = service


class SaveDocumentTool(_DocumentsTool):
    name = "save_document"
    description = (
        "Save a Markdown document (architecture report, technical design, note) OUTSIDE the project, in the "
        "platform's documents folder for this project. Secrets are redacted. Returns its location."
    )
    input_model = SaveDocumentRequest

    async def _arun(self, params: SaveDocumentRequest) -> BaseModel:
        return await self._service.save(params.kind, params.title, params.content, params.path)


class ListDocumentsTool(_DocumentsTool):
    name = "list_documents"
    description = "List the documents saved for this project (newest first): reports, designs, notes."
    input_model = ListDocumentsRequest

    async def _arun(self, params: ListDocumentsRequest) -> BaseModel:
        return await self._service.recent(params.kind, params.path, params.limit)


def documents_tools(service: DocumentsService) -> list[BaseTool[Any]]:
    return [SaveDocumentTool(service), ListDocumentsTool(service)]
