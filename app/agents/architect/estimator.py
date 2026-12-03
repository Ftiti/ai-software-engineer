"""Complexity estimate from the facts: what the change touches, how it is coupled, how it is protected.

Each contribution is a reason; the level comes from the total score; the effort range is indicative and
the confidence drops when the analysis could not see everything (coverage).
"""

from app.agents.architect.schemas import (
    ArchitectureFacts,
    ComplexityEstimate,
    DependencyAnalysis,
    Impact,
    Smell,
)
from app.runtime import WorkTask

LEVELS = [
    (3, "low", 1.0, 4.0),
    (7, "medium", 4.0, 16.0),
    (12, "high", 16.0, 40.0),
    (10**9, "very_high", 40.0, 120.0),
]


class ComplexityEstimator:
    def estimate(
        self,
        facts: ArchitectureFacts,
        analysis: DependencyAnalysis,
        impact: Impact | None,
        smells: list[Smell],
        task: WorkTask,
    ) -> ComplexityEstimate:
        score = 0
        reasons: list[str] = []

        def add(points: int, reason: str) -> None:
            nonlocal score
            if points:
                score += points
                reasons.append(f"{reason} (+{points})")

        if impact is None:
            modules = len(analysis.modules)
            add(1 if modules < 50 else 2 if modules < 300 else 3, f"analysis of {modules} modules")
        else:
            add(min(4, len(impact.modules) // 3 + 1), f"touches {len(impact.modules)} modules")
            add(
                min(3, len(impact.components) - 1) if impact.components else 0,
                f"{len(impact.components)} components",
            )
            add(1 if impact.lines > 1000 else 0, f"{impact.lines} lines in the impacted modules")
            impacted = set(impact.modules)
            cycles = [c for c in analysis.cycles if impacted & set(c.members)]
            add(2 * min(2, len(cycles)), f"{len(cycles)} dependency cycle(s) in the impacted area")
            local = [
                s for s in smells if s.location in {m.path for m in analysis.modules if m.module in impacted}
            ]
            add(min(2, len(local)), f"{len(local)} smell(s) in the impacted area")
            api = [a.module for a in analysis.public_api if a.module in impact.seeds]
            add(2 if api else 0, f"public API changed: {', '.join(api[:3])}")
        if any(s.kind == "missing_tests" and s.severity == "high" for s in smells):
            add(2, "no automated tests to protect the change")
        if task.kind == "migrate":
            add(3, "migration")
        if task.modifies is False and task.kind in ("analyze", "inspect"):
            score = max(0, score - 1)
        missing = [c.area for c in facts.coverage if not c.available]
        confidence = round(max(0.3, 0.85 - 0.15 * len(missing)), 2)
        if missing:
            reasons.append(f"partial view ({', '.join(missing)}): lower confidence")
        level, low, high = next((name, lo, hi) for limit, name, lo, hi in LEVELS if score <= limit)
        return ComplexityEstimate(
            level=level, min_hours=low, max_hours=high, confidence=confidence, reasons=reasons
        )
