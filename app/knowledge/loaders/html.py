"""HTML documentation pages (exported docs sites): interface prepared, reported as unsupported until an
HTML-to-text converter is added. Source templates (``.html`` in a code base) are handled as source code."""

from app.knowledge.loaders.base import DocumentLoader


class HtmlLoader(DocumentLoader):
    name = "html"
    extensions = (".htm", ".xhtml")
    available = False
    unavailable_reason = (
        "HTML documentation pages are not supported yet (an HTML-to-text converter is planned)"
    )
