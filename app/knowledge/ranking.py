"""Ranking: from raw hits to the final ordered, de-duplicated, explained results.

* **Fusion**: semantic and keyword hits are combined with Reciprocal Rank Fusion (each list gives
  ``1 / (60 + rank)``), normalised to 0..1. RRF needs no calibration between a cosine similarity and a
  keyword score, so it behaves the same with every store.
* **Weights**: an optional factor per document kind (configuration, 1.0 by default).
* **De-duplication**: the same text found twice (copied files) is returned once.
* **Ties** (one result wins on meaning, the other on exact words) go to the stronger exact-word
  evidence, then to the stronger meaning.
* **Threshold and top-k**.
"""

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.knowledge.schemas import SearchMode
from app.providers.vectorstore import VectorHit

RRF_K = 60


@dataclass(frozen=True)
class Ranked:
    hit: VectorHit
    score: float
    semantic_rank: int | None = None
    semantic_score: float | None = None
    keyword_rank: int | None = None
    keyword_score: float | None = None


def fuse(semantic: Sequence[VectorHit], keyword: Sequence[VectorHit], mode: SearchMode) -> list[Ranked]:
    if mode is SearchMode.SEMANTIC:
        return [Ranked(h, h.score, i, h.score) for i, h in enumerate(semantic, start=1)]
    if mode is SearchMode.KEYWORD:
        best = max((h.score for h in keyword), default=1.0) or 1.0
        return [
            Ranked(h, h.score / best, keyword_rank=i, keyword_score=h.score)
            for i, h in enumerate(keyword, start=1)
        ]
    entries: dict[str, dict[str, object]] = {}
    for rank, hit in enumerate(semantic, start=1):
        entries.setdefault(hit.id, {"hit": hit})
        entries[hit.id] |= {"semantic_rank": rank, "semantic_score": hit.score}
    for rank, hit in enumerate(keyword, start=1):
        entries.setdefault(hit.id, {"hit": hit})
        entries[hit.id] |= {"keyword_rank": rank, "keyword_score": hit.score}
    best = 2 / (RRF_K + 1)
    fused = []
    for entry in entries.values():
        total = sum(
            1 / (RRF_K + r)
            for r in (entry.get("semantic_rank"), entry.get("keyword_rank"))
            if isinstance(r, int)
        )
        fused.append(Ranked(score=round(total / best, 4), **entry))  # type: ignore[arg-type]
    return fused


def _order(candidate: Ranked) -> tuple[float, float, float, str, str]:
    """Best score first; on a tie, stronger exact-word evidence, then stronger meaning, then path."""
    return (
        -candidate.score,
        -(candidate.keyword_score or 0.0),
        -(candidate.semantic_score or 0.0),
        str(candidate.hit.metadata.get("path", "")),
        candidate.hit.id,
    )


def rank(
    candidates: Sequence[Ranked],
    k: int,
    *,
    min_score: float = 0.0,
    weights: Mapping[str, float] | None = None,
) -> list[Ranked]:
    weighted = [
        Ranked(
            **{
                **c.__dict__,
                "score": round(c.score * (weights or {}).get(str(c.hit.metadata.get("kind", "")), 1.0), 4),
            }
        )
        for c in candidates
    ]
    ordered = sorted(weighted, key=_order)
    seen: set[str] = set()
    kept: list[Ranked] = []
    for candidate in ordered:
        fingerprint = hashlib.sha256(" ".join(candidate.hit.text.split()).encode()).hexdigest()
        if fingerprint in seen or candidate.score < min_score:
            continue
        seen.add(fingerprint)
        kept.append(candidate)
        if len(kept) == k:
            break
    return kept
