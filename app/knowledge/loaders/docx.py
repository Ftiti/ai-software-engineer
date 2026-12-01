"""Word documents: interface prepared, reported as unsupported until a DOCX text extractor is added."""

from app.knowledge.loaders.base import DocumentLoader


class DocxLoader(DocumentLoader):
    name = "docx"
    extensions = (".docx",)
    available = False
    unavailable_reason = "Word documents are not supported yet (a DOCX text extractor is planned)"
