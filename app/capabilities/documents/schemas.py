"""Models of the documents capability."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DocumentKind = Literal["architecture", "design", "report", "note"]


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SaveDocumentRequest(_Request):
    kind: DocumentKind = "report"
    title: str = Field(min_length=1, max_length=120)
    content: str = Field(min_length=1, description="Markdown")
    path: str = Field(default=".", description="Project folder, relative to the workspace.")


class ListDocumentsRequest(_Request):
    kind: DocumentKind | None = None
    path: str = Field(default=".", description="Project folder, relative to the workspace.")
    limit: int = Field(default=20, ge=1, le=200)


class SavedDocument(BaseModel):
    location: str
    kind: str
    title: str
    bytes: int
    redacted: int = Field(description="Secrets replaced by [REDACTED]")


class DocumentInfo(BaseModel):
    location: str
    kind: str
    title: str
    created_at: datetime
    bytes: int


class DocumentList(BaseModel):
    documents: list[DocumentInfo]
