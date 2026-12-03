"""Writes documents outside the project: one owner-only folder per project, one Markdown file per document.

The capability decides *what* to write (redacted content, title, kind); this store only handles files.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

_SLUG = re.compile(r"[^a-z0-9]+")


class DocumentStoreError(Exception):
    """A document cannot be written or read."""


@dataclass(frozen=True)
class StoredDocument:
    location: str
    kind: str
    title: str
    created_at: datetime
    bytes: int


def slug(text: str, limit: int = 60) -> str:
    return _SLUG.sub("-", text.lower()).strip("-")[:limit] or "document"


class DocumentStore:
    def __init__(self, directory: Path, *, max_bytes: int = 1_048_576) -> None:
        self._directory = directory.expanduser()
        self._max_bytes = max_bytes

    def save(self, project: str, kind: str, title: str, content: str) -> StoredDocument:
        data = content.encode("utf-8")
        if len(data) > self._max_bytes:
            raise DocumentStoreError(f"The document is {len(data)} bytes; the limit is {self._max_bytes}")
        folder = self._folder(project)
        now = datetime.now(UTC)
        path = folder / f"{now:%Y%m%d-%H%M%S}-{slug(kind, 20)}-{slug(title)}.md"
        counter = 1
        while path.exists():
            path = path.with_name(f"{path.stem}-{counter}.md")
            counter += 1
        header = f"<!-- kind: {kind} | title: {title} | created: {now.isoformat(timespec='seconds')} -->\n"
        try:
            path.write_text(header + content, encoding="utf-8")
            path.chmod(0o600)
        except OSError as exc:
            raise DocumentStoreError(f"Cannot write {path}: {exc}") from exc
        return StoredDocument(str(path), kind, title, now, len(data))

    def recent(self, project: str, kind: str | None = None, limit: int = 20) -> list[StoredDocument]:
        folder = self._directory / project
        if not folder.is_dir():
            return []
        found = []
        for path in sorted(folder.glob("*.md"), reverse=True):
            first = path.read_text(encoding="utf-8").split("\n", 1)[0]
            meta = dict(
                part.strip().split(": ", 1) for part in first.strip("<!-> \n").split("|") if ": " in part
            )
            if kind and meta.get("kind") != kind:
                continue
            created = datetime.fromisoformat(meta["created"]) if "created" in meta else datetime.now(UTC)
            found.append(
                StoredDocument(
                    str(path),
                    meta.get("kind", "?"),
                    meta.get("title", path.stem),
                    created,
                    path.stat().st_size,
                )
            )
            if len(found) == limit:
                break
        return found

    def _folder(self, project: str) -> Path:
        folder = self._directory / project
        try:
            for directory in (self._directory, folder):
                directory.mkdir(parents=True, exist_ok=True, mode=0o700)
                directory.chmod(0o700)
        except OSError as exc:
            raise DocumentStoreError(f"Cannot create {folder}: {exc}") from exc
        return folder
