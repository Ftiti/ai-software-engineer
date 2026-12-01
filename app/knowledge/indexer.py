"""Indexing: bring a collection in line with the project's documents, doing as little work as possible.

For each file of the source snapshot:

* its stored hash equals the file's hash → **unchanged**, nothing is read for embedding;
* otherwise it is loaded, chunked, and only the chunks the collection does not already hold are
  embedded; the document's other chunks are **reused** (their metadata is refreshed, their vectors
  kept), and chunks that no longer exist are deleted;
* files gone from the project are **removed** from the collection.

A document is written only after all its embeddings succeeded, so a failure never leaves it half
indexed. A time budget bounds each call. Chunks are embedded and written in batches, so a large document can
progress over several calls: its chunks stay *pending* until the last one is written, and only then
does it get its hash. Each call writes at least one batch, so indexing always progresses, and an
embedding failure after some progress ends the call early instead of losing its report. The next call
resumes: finished documents are unchanged, written chunks are reused.
"""

import time
from collections.abc import Callable

from app.knowledge.chunker import CODE_KINDS, Chunker
from app.knowledge.embeddings import KnowledgeEmbeddingService
from app.knowledge.exceptions import (
    EmbeddingError,
    KnowledgeError,
    UnreadableDocument,
    UnsupportedDocument,
    VectorStoreUnavailable,
)
from app.knowledge.loaders import LoaderRegistry, content_hash
from app.knowledge.metadata import DOCUMENT_HASH, PATH, chunk_metadata
from app.knowledge.schemas import Chunk, Document, IndexReport, SkippedFile
from app.knowledge.sources import CodeStructure, DocumentSource, SourceFile, SourceSnapshot
from app.providers.vectorstore import VectorRecord, VectorStore, VectorStoreError


class Indexer:
    def __init__(
        self,
        source: DocumentSource,
        loaders: LoaderRegistry,
        chunker: Chunker,
        embeddings: KnowledgeEmbeddingService,
        store: VectorStore,
        *,
        code: CodeStructure | None = None,
        max_file_bytes: int = 524_288,
        batch: int = 32,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._source = source
        self._loaders = loaders
        self._chunker = chunker
        self._embeddings = embeddings
        self._store = store
        self._code = code
        self._max_file_bytes = max_file_bytes
        self._batch = batch  # chunks embedded and written together: the unit of progress
        self._clock = clock

    async def index(
        self, collection: str, snapshot: SourceSnapshot, *, budget: float | None = None
    ) -> IndexReport:
        started = self._clock()
        computed_before = self._embeddings.computed
        counts = {"indexed": 0, "unchanged": 0, "removed": 0, "ignored": 0, "added": 0, "reused": 0}
        skipped: list[SkippedFile] = []
        warnings = (
            ["The project has more files than the scan budget: part of it is indexed"]
            if snapshot.truncated
            else []
        )
        try:
            exists = await self._store.exists(collection)
            stored = await self._store.values(collection, PATH, DOCUMENT_HASH) if exists else {}
            candidates: list[SourceFile] = []
            for file in snapshot.files:
                loader = self._loaders.for_path(file.path)
                if loader is None:
                    counts["ignored"] += 1
                elif file.size > self._max_file_bytes:
                    skipped.append(
                        SkippedFile(path=file.path, reason=f"larger than {self._max_file_bytes} bytes")
                    )
                elif not loader.available:
                    skipped.append(SkippedFile(path=file.path, reason=loader.unavailable_reason))
                else:
                    candidates.append(file)
            present = {f.path for f in candidates}
            for gone in sorted(set(stored) - present):
                await self._store.delete(
                    collection, sorted(await self._store.ids_where(collection, PATH, gone))
                )
                counts["removed"] += 1

            complete = True
            processed = 0
            for file in candidates:
                # stop between documents once over budget, but always make progress
                if budget is not None and processed and self._clock() - started > budget:
                    complete = False
                    break
                try:
                    text = await self._source.read(file.path)
                except (UnreadableDocument, UnsupportedDocument) as exc:
                    skipped.append(SkippedFile(path=file.path, reason=str(exc)))
                    continue
                if not text.strip():
                    counts["ignored"] += 1  # an empty file has no knowledge (e.g. __init__.py)
                    continue
                if stored.get(file.path) == content_hash(text):
                    counts["unchanged"] += 1
                    continue
                loader = self._loaders.for_path(file.path)
                assert loader is not None
                document = loader.load(file, text)
                deadline = None if budget is None else started + budget
                try:
                    added, reused, finished = await self._write(
                        collection, document, replacing=file.path in stored, deadline=deadline
                    )
                except EmbeddingError as exc:
                    if not processed:
                        raise  # nothing could be indexed: the caller must know
                    warnings.append(
                        f"Stopped early: {exc}. Indexed documents are kept; call again to continue"
                    )
                    complete = False
                    break
                counts["added"] += added
                counts["reused"] += reused
                if not finished:
                    complete = False
                    warnings.append(f"{file.path} is partly indexed: call again to continue")
                    break
                processed += 1  # only real work counts: unchanged files cost nothing
                counts["indexed"] += 1
        except VectorStoreError as exc:
            raise VectorStoreUnavailable(f"The vector store failed: {exc}") from exc

        return IndexReport(
            collection=collection,
            root=snapshot.root,
            documents=len(snapshot.files),
            indexed=counts["indexed"],
            unchanged=counts["unchanged"],
            removed=counts["removed"],
            ignored=counts["ignored"],
            skipped=skipped,
            chunks_added=counts["added"],
            chunks_reused=counts["reused"],
            embeddings_computed=self._embeddings.computed - computed_before,
            complete=complete,
            duration_seconds=round(self._clock() - started, 3),
            warnings=warnings,
        )

    async def _write(
        self, collection: str, document: Document, *, replacing: bool, deadline: float | None
    ) -> tuple[int, int, bool]:
        """Index one document, batch by batch; returns (chunks added, chunks reused, finished).

        New chunks are written as they are embedded, marked *pending* (empty document hash). Only when
        every chunk is written does the document receive its hash, so an interrupted document is never
        taken for indexed: the next call reuses its written chunks and embeds the rest.
        """
        spans = (
            await self._code.definitions(document.path)
            if self._code and document.kind in CODE_KINDS
            else None
        )
        chunks = self._chunker.chunk(document, spans)
        exists = await self._store.exists(collection)
        known = await self._store.existing(collection, [c.id for c in chunks]) if exists else set()
        new = [c for c in chunks if c.id not in known]
        reused = [c for c in chunks if c.id in known]
        for chunk in reused:  # positions may have moved; vectors stay; pending until the document is done
            await self._store.set_metadata(
                collection, [chunk.id], chunk_metadata(document, chunk, pending=True)
            )
        added = 0
        for start in range(0, len(new), self._batch):
            group = new[start : start + self._batch]
            vectors = await self._embeddings.embed_documents([embedding_text(document, c) for c in group])
            await self._store.ensure(collection, len(vectors[0]))
            await self._store.upsert(
                collection,
                [
                    VectorRecord(c.id, v, c.text, chunk_metadata(document, c, pending=True))
                    for c, v in zip(group, vectors, strict=True)
                ],
            )
            added += len(group)
            if added < len(new) and deadline is not None and self._clock() > deadline:
                return added, len(reused), False  # resumed by the next call
        if chunks:
            await self._store.set_metadata(collection, [c.id for c in chunks], {DOCUMENT_HASH: document.hash})
        if replacing or new:
            stale = await self._store.ids_where(collection, PATH, document.path) - {c.id for c in chunks}
            await self._store.delete(collection, sorted(stale))
        return added, len(reused), True


def embedding_text(document: Document, chunk: Chunk) -> str:
    """What is embedded: the chunk with its location, which carries meaning ("README > Tools")."""
    location = f"{document.path} — {chunk.section}" if chunk.section else document.path
    return f"{location}\n{chunk.text}"


__all__ = ["Indexer", "KnowledgeError", "embedding_text"]
