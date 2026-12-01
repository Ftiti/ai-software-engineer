"""Document loaders. To support a format, subclass :class:`DocumentLoader` and register it here."""

from app.knowledge.loaders.base import DocumentLoader, LoaderRegistry, content_hash
from app.knowledge.loaders.docx import DocxLoader
from app.knowledge.loaders.html import HtmlLoader
from app.knowledge.loaders.markdown import MarkdownLoader
from app.knowledge.loaders.pdf import PdfLoader
from app.knowledge.loaders.source_code import SourceCodeLoader
from app.knowledge.loaders.text import TextLoader


def default_loaders() -> LoaderRegistry:
    return LoaderRegistry(
        [TextLoader(), SourceCodeLoader(), MarkdownLoader(), PdfLoader(), HtmlLoader(), DocxLoader()]
    )


__all__ = [
    "DocumentLoader",
    "DocxLoader",
    "HtmlLoader",
    "LoaderRegistry",
    "MarkdownLoader",
    "PdfLoader",
    "SourceCodeLoader",
    "TextLoader",
    "content_hash",
    "default_loaders",
]
