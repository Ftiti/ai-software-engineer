"""Documents the platform writes outside the project (constitution 1.5.0): reports, designs."""

from app.providers.documents.store import DocumentStore, DocumentStoreError, StoredDocument, slug

__all__ = ["DocumentStore", "DocumentStoreError", "StoredDocument", "slug"]
