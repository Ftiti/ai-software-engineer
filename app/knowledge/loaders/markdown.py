"""Markdown and other lightweight markup documentation (README, docs, ADRs, changelogs)."""

from app.knowledge.loaders.base import DocumentLoader


class MarkdownLoader(DocumentLoader):
    name = "markdown"
    extensions = (".md", ".mdx", ".markdown")
