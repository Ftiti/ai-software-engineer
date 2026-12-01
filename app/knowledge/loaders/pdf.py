"""PDF documents: interface prepared. Reading PDFs needs a PDF text extractor (planned as an optional
extra); until then PDF files are reported as skipped with this reason."""

from app.knowledge.loaders.base import DocumentLoader


class PdfLoader(DocumentLoader):
    name = "pdf"
    extensions = (".pdf",)
    available = False
    unavailable_reason = "PDF documents are not supported yet (a PDF text extractor is planned)"
