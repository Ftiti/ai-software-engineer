"""Metadata: what kind of document a file is, how chunks are tagged, and how search filters become
store filters. Classification rules are data, evaluated in order (first match wins)."""

from fnmatch import fnmatchcase

from app.knowledge.schemas import Chunk, Document, DocumentKind, SearchFilters
from app.providers.vectorstore import Metadata, MetadataFilter

PATH, KIND, LANGUAGE, UNIT, SECTION = "path", "kind", "language", "unit", "section"
START, END, DOCUMENT_HASH = "start_line", "end_line", "document_hash"

# (patterns on the lowercased path or file name, kind), first match wins.
KIND_RULES: tuple[tuple[tuple[str, ...], DocumentKind], ...] = (
    (("readme", "readme.*"), DocumentKind.README),
    (
        ("changelog*", "changes*", "history.md", "history.rst", "release-notes*", "releases.md"),
        DocumentKind.CHANGELOG,
    ),
    (("*architecture*", "*/adr/*", "adr-*", "*/decisions/*", "*diagram*"), DocumentKind.ARCHITECTURE),
    (("*design*", "*/rfc*/*", "rfc-*", "*spec.md", "*/specs/*"), DocumentKind.DESIGN),
    (("*openapi*", "*swagger*", "*/api/*.md", "api.md", "api-*.md", "*api-reference*"), DocumentKind.API),
    (
        (
            "test_*",
            "*_test.*",
            "*.test.*",
            "*.spec.*",
            "*test.php",
            "*/tests/*",
            "*/test/*",
            "*/__tests__/*",
            "tests/*",
            "test/*",
        ),
        DocumentKind.TEST,
    ),
)
DOCUMENTATION_EXTENSIONS = (".md", ".mdx", ".markdown", ".rst", ".adoc", ".txt")
CONFIG_EXTENSIONS = (".yaml", ".yml", ".toml", ".json", ".ini", ".cfg")
SOURCE_LANGUAGES_EXCLUDED = frozenset({"Markdown", "reStructuredText", "JSON", "YAML", "TOML", "XML", "INI"})


def classify(path: str, language: str | None) -> DocumentKind:
    lowered = path.lower()
    name = lowered.rsplit("/", 1)[-1]
    for patterns, kind in KIND_RULES:
        if any(fnmatchcase(name, p) or fnmatchcase(lowered, p) for p in patterns):
            if kind is DocumentKind.TEST and name.endswith(DOCUMENTATION_EXTENSIONS):
                continue  # a document about tests is documentation
            return kind
    if name.endswith(DOCUMENTATION_EXTENSIONS[:-1]):
        return DocumentKind.DOCUMENTATION
    if name.endswith(CONFIG_EXTENSIONS):
        return DocumentKind.CONFIG
    if language and language not in SOURCE_LANGUAGES_EXCLUDED:
        return DocumentKind.SOURCE
    return DocumentKind.TEXT


def chunk_metadata(document: Document, chunk: Chunk, *, pending: bool = False) -> Metadata:
    """Flat metadata stored with every chunk (stores accept scalars only). A *pending* chunk belongs to a
    document still being indexed: its document hash is empty until the whole document is written."""
    return {
        PATH: document.path,
        KIND: str(document.kind),
        LANGUAGE: document.language or "",
        UNIT: document.unit,
        SECTION: chunk.section,
        START: chunk.start_line,
        END: chunk.end_line,
        DOCUMENT_HASH: "" if pending else document.hash,
    }


def to_filter(filters: SearchFilters | None) -> MetadataFilter | None:
    if filters is None:
        return None
    any_of: dict[str, list[str | int | float | bool]] = {}
    if filters.kinds:
        any_of[KIND] = [str(k) for k in filters.kinds]
    if filters.languages:
        any_of[LANGUAGE] = list(filters.languages)
    if filters.units:
        any_of[UNIT] = list(filters.units)
    prefix = (PATH, filters.path_prefix.strip("/") + "/") if filters.path_prefix else None
    built = MetadataFilter(any_of=any_of, prefix=prefix)
    return built if built else None
