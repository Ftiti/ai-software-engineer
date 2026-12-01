"""Loaders, document classification and metadata filters (FR-002, FR-003, US5)."""

import pytest

from app.knowledge import DocumentKind, SearchFilters, SourceFile, default_loaders
from app.knowledge.exceptions import UnsupportedDocument
from app.knowledge.loaders import DocumentLoader
from app.knowledge.metadata import classify, to_filter
from app.providers.vectorstore import MetadataFilter


@pytest.mark.parametrize(
    ("path", "language", "kind"),
    [
        ("README.md", "Markdown", DocumentKind.README),
        ("pkg/readme.rst", None, DocumentKind.README),
        ("CHANGELOG.md", "Markdown", DocumentKind.CHANGELOG),
        ("docs/architecture/overview.md", "Markdown", DocumentKind.ARCHITECTURE),
        ("docs/adr/0001-use-chroma.md", "Markdown", DocumentKind.ARCHITECTURE),
        ("specs/003-planner/spec.md", "Markdown", DocumentKind.DESIGN),
        ("docs/design-notes.md", "Markdown", DocumentKind.DESIGN),
        ("openapi.yaml", "YAML", DocumentKind.API),
        ("docs/api/orders.md", "Markdown", DocumentKind.API),
        ("tests/test_cart.py", "Python", DocumentKind.TEST),
        ("src/cart.test.ts", "TypeScript", DocumentKind.TEST),
        ("docs/testing-guide.md", "Markdown", DocumentKind.DOCUMENTATION),
        ("docs/usage.md", "Markdown", DocumentKind.DOCUMENTATION),
        ("app/main.py", "Python", DocumentKind.SOURCE),
        ("pyproject.toml", "TOML", DocumentKind.CONFIG),
        ("LICENSE", None, DocumentKind.TEXT),
    ],
)
def test_classification(path: str, language: str | None, kind: DocumentKind) -> None:
    assert classify(path, language) is kind


@pytest.mark.parametrize(
    ("path", "loader"),
    [
        ("README.md", "markdown"),
        ("app/main.py", "source_code"),
        ("web/App.vue", "source_code"),
        ("Dockerfile", "source_code"),
        ("notes.txt", "text"),
        ("config.yaml", "text"),
        ("manual.pdf", "pdf"),
        ("page.htm", "html"),
        ("spec.docx", "docx"),
        ("package-lock.json", None),
        ("logo.png", None),
    ],
)
def test_loader_selection(path: str, loader: str | None) -> None:
    found = default_loaders().for_path(path)
    assert (found.name if found else None) == loader


@pytest.mark.parametrize("path", ["manual.pdf", "page.htm", "spec.docx"])
def test_prepared_loaders_report_unsupported(path: str) -> None:
    loader = default_loaders().for_path(path)
    assert loader is not None and not loader.available
    with pytest.raises(UnsupportedDocument, match="not supported yet"):
        loader.load(SourceFile(path, 10), "text")


def test_loading_tags_the_document() -> None:
    loader = default_loaders().for_path("backend/app/main.py")
    assert loader is not None
    document = loader.load(SourceFile("backend/app/main.py", 5, "Python", "backend"), "x = 1\r\n")
    assert (document.kind, document.language, document.unit, document.text) == (
        DocumentKind.SOURCE,
        "Python",
        "backend",
        "x = 1\n",
    )
    assert len(document.hash) == 64


class AsciiDocLoader(DocumentLoader):
    name = "asciidoc"
    extensions = (".adoc",)


def test_a_registered_loader_takes_precedence() -> None:
    registry = default_loaders()
    assert registry.for_path("guide.adoc").name == "text"  # type: ignore[union-attr]
    registry.register(AsciiDocLoader())
    assert registry.for_path("guide.adoc").name == "asciidoc"  # type: ignore[union-attr]


def test_search_filters_become_store_filters() -> None:
    assert to_filter(None) is None and to_filter(SearchFilters()) is None
    built = to_filter(
        SearchFilters(
            kinds=[DocumentKind.API], languages=["Python"], units=["backend"], path_prefix="/app/tools/"
        )
    )
    assert built == MetadataFilter(
        any_of={"kind": ["api"], "language": ["Python"], "unit": ["backend"]}, prefix=("path", "app/tools/")
    )
