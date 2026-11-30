"""Understanding a request: from free text to a validated :class:`RequestAnalysis`.

* :class:`LLMRequestInterpreter`: the LLM understands what the developer wants (any language,
  any phrasing) and says what it needs to ask. It is called at temperature 0; its JSON answer is
  validated, and an invalid answer is sent back once with the error.
* :class:`RuleBasedInterpreter`: deterministic keywords and patterns. It is the safety net when the
  LLM is unavailable or keeps answering invalid JSON; its analyses carry a low confidence.
* :class:`FallbackInterpreter` chains them; :class:`CachedInterpreter` makes a request interpreted
  once per session, so asking twice gives the same plan.
"""

import asyncio
import hashlib
import json
import re
import time
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.planning.exceptions import InterpretationError
from app.planning.prompts import INTERPRETER_PROMPT, RETRY_PROMPT
from app.planning.schemas import PlanContext, Question, RequestAnalysis, VersionChange, WorkKind
from app.providers.llm import LLMProvider


@dataclass(frozen=True)
class Answer:
    """The developer's answer to a question asked earlier."""

    question_id: str
    question: str
    answer: str


class RequestInterpreter(Protocol):
    async def interpret(
        self, request: str, answers: Sequence[Answer], context: PlanContext
    ) -> RequestAnalysis: ...


# -- LLM ------------------------------------------------------------------------------------------


class _LLMQuestion(BaseModel):
    model_config = ConfigDict(extra="ignore")
    text: str = Field(min_length=1)
    why: str = ""
    suggestions: list[str] = Field(default_factory=list)
    blocking: bool = True


class _LLMAnalysis(BaseModel):
    """What the LLM must return; lenient on extra fields, strict on the ones used."""

    model_config = ConfigDict(extra="ignore")
    on_topic: bool = True
    rejection_reason: str | None = None
    goal: str = Field(min_length=1)
    kind: WorkKind
    targets: list[str] = Field(default_factory=list)
    technologies: list[str] = Field(default_factory=list)
    current_version: str | None = None
    target_version: str | None = None
    constraints: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    questions: list[_LLMQuestion] = Field(default_factory=list)
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)
    language: str = "en"

    @field_validator("kind", mode="before")
    @classmethod
    def _normalise_kind(cls, value: Any) -> Any:
        return value.strip().lower().replace("-", "_").replace(" ", "_") if isinstance(value, str) else value


class LLMRequestInterpreter:
    def __init__(self, provider: LLMProvider, *, retries: int = 1, timeout: float | None = None) -> None:
        self._provider = provider
        self._retries = retries
        self._timeout = timeout  # seconds for the whole interpretation, retries included

    async def interpret(
        self, request: str, answers: Sequence[Answer], context: PlanContext
    ) -> RequestAnalysis:
        payload = {
            "request": request,
            "answers": [{"question": a.question, "answer": a.answer} for a in answers],
            "project": _context_summary(context),
        }
        messages: list[BaseMessage] = [
            SystemMessage(content=INTERPRETER_PROMPT),
            HumanMessage(content=json.dumps(payload, ensure_ascii=False)),
        ]
        error = "no answer"
        deadline = None if self._timeout is None else time.monotonic() + self._timeout
        for _ in range(self._retries + 1):
            remaining = None if deadline is None else max(0.0, deadline - time.monotonic())
            try:
                model = self._provider.chat_model(temperature=0.0)
                reply = await asyncio.wait_for(model.ainvoke(messages), remaining)
            except TimeoutError as exc:
                raise InterpretationError(f"The LLM did not answer within {self._timeout:g}s") from exc
            except Exception as exc:  # any provider failure (network, model missing) -> fallback
                raise InterpretationError(f"The LLM is unavailable: {exc}") from exc
            text = reply.content if isinstance(reply.content, str) else json.dumps(reply.content)
            try:
                parsed = _LLMAnalysis.model_validate(_json_object(text))
            except (ValueError, ValidationError) as exc:
                error = _short(exc)
                messages += [AIMessage(content=text), HumanMessage(content=RETRY_PROMPT.format(error=error))]
                continue
            return _to_analysis(request, parsed)
        raise InterpretationError(f"The LLM did not return a valid analysis: {error}")


def _json_object(text: str) -> Any:
    """The JSON object in an LLM answer, tolerating code fences and text around it."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object in the answer")
    candidate = text[start : end + 1]
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        return json.loads(_without_comments(candidate))  # small models copy "// ..." comments


def _without_comments(text: str) -> str:
    """Remove ``// ...`` line comments outside JSON strings."""
    kept: list[str] = []
    in_string = escaped = False
    index = 0
    while index < len(text):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif text.startswith("//", index):
            newline = text.find("\n", index)
            index = len(text) if newline < 0 else newline
            continue
        kept.append(char)
        index += 1
    return "".join(kept)


def _to_analysis(request: str, parsed: _LLMAnalysis) -> RequestAnalysis:
    versions = (
        VersionChange(current=parsed.current_version, target=parsed.target_version)
        if parsed.current_version or parsed.target_version
        else None
    )
    return RequestAnalysis(
        request=request,
        goal=parsed.goal.strip(),
        kind=parsed.kind,
        on_topic=parsed.on_topic,
        rejection_reason=parsed.rejection_reason,
        targets=_clean(parsed.targets),
        technologies=_clean(parsed.technologies),
        versions=versions,
        constraints=_clean(parsed.constraints),
        assumptions=_clean(parsed.assumptions),
        questions=[
            Question(
                id=f"Q{i}",
                text=q.text.strip(),
                why=q.why,
                suggestions=_clean(q.suggestions),
                blocking=q.blocking,
            )
            for i, q in enumerate(parsed.questions, start=1)
        ],
        confidence=round(parsed.confidence, 2),
        interpreter="llm",
        language=parsed.language or "en",
    )


def _context_summary(context: PlanContext) -> dict[str, Any]:
    if not context.available:
        return {"known": False}
    return {
        "known": True,
        "type": context.project_type,
        "languages": context.languages,
        "frameworks": [f"{f.name} {f.version or ''}".strip() for f in context.frameworks],
        "units": context.units,
        "test_command": context.command("test"),
    }


# -- Rules ----------------------------------------------------------------------------------------

# Keywords per kind of work, by priority (first match wins). English and French.
KEYWORDS: tuple[tuple[WorkKind, tuple[str, ...]], ...] = (
    (
        WorkKind.MIGRATION,
        ("migrate", "migration", "upgrade", "update to", "migrer", "passer à", "monter de version"),
    ),
    (
        WorkKind.BUG_FIX,
        (
            "fix",
            "bug",
            "crash",
            "error",
            "exception",
            "broken",
            "fails",
            "failing",
            "not work",
            "corrige",
            "corriger",
            "bogue",
            "erreur",
            "plante",
            "ne marche pas",
            "ne fonctionne pas",
        ),
    ),
    (
        WorkKind.REFACTORING,
        (
            "refactor",
            "restructure",
            "clean up",
            "cleanup",
            "simplify",
            "reorganize",
            "extract",
            "refactoriser",
            "nettoyer",
            "simplifier",
            "restructurer",
        ),
    ),
    (WorkKind.DOCUMENTATION, ("document", "readme", "docs", "docstring", "documenter")),
    (
        WorkKind.TESTING,
        ("write tests", "add tests", "test coverage", "unit tests", "tests unitaires", "des tests"),
    ),
    (WorkKind.ANALYSIS, ("analyze", "analyse", "explain", "audit", "investigate", "understand", "expliquer")),
    (
        WorkKind.FEATURE,
        (
            "add",
            "create",
            "implement",
            "build",
            "support",
            "new",
            "ajoute",
            "ajouter",
            "créer",
            "crée",
            "implémenter",
            "implémente",
            "nouveau",
            "nouvelle",
        ),
    ),
)
_VERSION_CHANGE = re.compile(r"(\d+(?:\.\d+)*)\s*(?:to|->|→|vers|à)\s*(\d+(?:\.\d+)*)", re.IGNORECASE)
_TARGET_VERSION = re.compile(r"(?:to|vers|version|v)\s*(\d+(?:\.\d+)*)\b", re.IGNORECASE)
_PATH = re.compile(r"(?<![\w/])([\w.-]+/[\w./-]+|[\w-]+\.[a-z]{1,5})(?![\w/])")
TECHNOLOGY_QUESTION, VERSION_QUESTION = "Q1", "Q2"


class RuleBasedInterpreter:
    """Deterministic understanding by keywords; used when the LLM is unavailable."""

    confidence = 0.5

    async def interpret(
        self, request: str, answers: Sequence[Answer], context: PlanContext
    ) -> RequestAnalysis:
        return self.analyze(request, answers, context)

    def analyze(self, request: str, answers: Sequence[Answer], context: PlanContext) -> RequestAnalysis:
        text = request.lower()
        kind = next(
            (
                k
                for k, words in KEYWORDS
                if any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text) for w in words)
            ),
            WorkKind.OTHER,
        )
        answered = {a.question_id: a.answer for a in answers}
        known = [f.name for f in context.frameworks] + context.languages
        technologies = [name for name in dict.fromkeys(known) if name.lower() in text]
        versions = _versions(request)
        questions: list[Question] = []
        assumptions: list[str] = []
        if kind is WorkKind.MIGRATION:
            frameworks = [f.name for f in context.frameworks]
            if TECHNOLOGY_QUESTION in answered:
                technologies = [answered[TECHNOLOGY_QUESTION]]
            elif not technologies and len(frameworks) == 1:
                technologies = frameworks
                assumptions.append(f"Migrating {frameworks[0]}, the project's framework")
            elif not technologies:
                questions.append(
                    Question(
                        id=TECHNOLOGY_QUESTION,
                        text="What should be migrated (framework, language or library)?",
                        why="The migration steps depend on the technology",
                        suggestions=frameworks or context.languages,
                    )
                )
            if VERSION_QUESTION in answered:
                versions = VersionChange(
                    current=versions.current if versions else None, target=answered[VERSION_QUESTION]
                )
            elif versions is None or versions.target is None:
                questions.append(
                    Question(
                        id=VERSION_QUESTION,
                        text="Which version should it be migrated to?",
                        why="Breaking changes depend on the target version",
                        suggestions=["the latest stable version"],
                    )
                )
        extra = [a for a in answers if a.question_id not in (TECHNOLOGY_QUESTION, VERSION_QUESTION)]
        return RequestAnalysis(
            request=request,
            goal=_goal(request),
            kind=kind,
            targets=sorted(dict.fromkeys(m.group(1) for m in _PATH.finditer(request))),
            technologies=technologies,
            versions=versions,
            constraints=[f"{a.question}: {a.answer}" for a in extra],
            assumptions=assumptions,
            questions=questions,
            confidence=self.confidence if kind is not WorkKind.OTHER else 0.3,
            interpreter="rules",
            warnings=["Request understood by keyword rules (low confidence): check the goal"],
        )


def _versions(request: str) -> VersionChange | None:
    change = _VERSION_CHANGE.search(request)
    if change:
        return VersionChange(current=change.group(1), target=change.group(2))
    target = _TARGET_VERSION.search(request)
    return VersionChange(target=target.group(1)) if target else None


def _goal(request: str) -> str:
    first = request.strip().splitlines()[0].strip().rstrip(".")
    goal = first[:200]
    return goal[:1].upper() + goal[1:]


# -- Composition ----------------------------------------------------------------------------------


class FallbackInterpreter:
    """The primary interpreter (LLM), and the fallback (rules) when it fails."""

    def __init__(self, primary: RequestInterpreter, fallback: RequestInterpreter) -> None:
        self._primary = primary
        self._fallback = fallback

    async def interpret(
        self, request: str, answers: Sequence[Answer], context: PlanContext
    ) -> RequestAnalysis:
        try:
            return await self._primary.interpret(request, answers, context)
        except InterpretationError as exc:
            analysis = await self._fallback.interpret(request, answers, context)
            return analysis.model_copy(update={"warnings": [str(exc), *analysis.warnings]})


class CachedInterpreter:
    """Interprets each (request, answers, project state) once: the same question gets the same plan."""

    def __init__(self, inner: RequestInterpreter, *, max_entries: int = 128) -> None:
        self._inner = inner
        self._max_entries = max_entries
        self._cache: OrderedDict[str, RequestAnalysis] = OrderedDict()

    async def interpret(
        self, request: str, answers: Sequence[Answer], context: PlanContext
    ) -> RequestAnalysis:
        key = hashlib.sha256(
            json.dumps(
                [
                    request,
                    sorted((a.question_id, a.question, a.answer) for a in answers),
                    context.fingerprint,
                    context.available,
                ],
                ensure_ascii=False,
            ).encode()
        ).hexdigest()
        cached = self._cache.get(key)
        if cached is not None:
            self._cache.move_to_end(key)
            return cached
        analysis = await self._inner.interpret(request, answers, context)
        self._cache[key] = analysis
        while len(self._cache) > self._max_entries:
            self._cache.popitem(last=False)
        return analysis


def _clean(values: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(v.strip() for v in values if v and v.strip()))


def _short(exc: Exception) -> str:
    return str(exc).splitlines()[0][:300] if str(exc) else type(exc).__name__
