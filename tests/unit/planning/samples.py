"""Recorded LLM answers and project contexts for planning tests."""

import json
from typing import Any

from app.planning.schemas import FrameworkInfo, PlanContext


def llm_answer(**fields: Any) -> str:
    """A well-formed interpreter answer; ``fields`` override the defaults."""
    answer: dict[str, Any] = {
        "on_topic": True,
        "goal": "Add token authentication",
        "kind": "feature",
        "targets": ["routes", "models", "security"],
        "technologies": [],
        "constraints": [],
        "assumptions": [],
        "questions": [],
        "confidence": 0.9,
        "language": "en",
    }
    answer.update(fields)
    return json.dumps(answer)


AUTH_QUESTION = {
    "text": "Which authentication method should be used?",
    "why": "Sessions, tokens and social login need different code",
    "suggestions": ["session login", "token (JWT)", "social login"],
    "blocking": True,
}

DJANGO = PlanContext(
    root=".",
    name="shop",
    project_type="backend",
    primary_language="Python",
    languages=["Python"],
    frameworks=[FrameworkInfo(name="Django", version="==5.0.6")],
    units=["."],
    entry_points=["manage.py", "shop/urls.py", "shop/wsgi.py"],
    commands={"install": ["pip install -r requirements.txt"], "test": ["python manage.py test"]},
    test_frameworks=["pytest"],
    files=180,
    fingerprint="django-fingerprint",
)

NEST = PlanContext(
    root=".",
    name="billing",
    project_type="backend",
    primary_language="TypeScript",
    languages=["TypeScript"],
    frameworks=[FrameworkInfo(name="NestJS", version="^10.0.0")],
    units=["."],
    entry_points=["src/main.ts"],
    commands={"install": ["npm install"], "test": ["npm test"]},
    test_frameworks=["Jest"],
    files=90,
    fingerprint="nest-fingerprint",
)

MIXED = PlanContext(
    root=".",
    project_type="fullstack",
    primary_language="PHP",
    languages=["PHP", "JavaScript"],
    frameworks=[FrameworkInfo(name="Symfony", unit="backend"), FrameworkInfo(name="Vue", unit="frontend")],
    units=[".", "backend", "frontend"],
    commands={"test": ["composer test"]},
    test_frameworks=["PHPUnit"],
    files=3000,
    fingerprint="mixed-fingerprint",
)

UNTESTED = DJANGO.model_copy(update={"test_frameworks": [], "commands": {}, "fingerprint": "untested"})
