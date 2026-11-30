"""Understanding requests: LLM parsing, validation, retry, fallback, rules, cache (FR-001-005, US2)."""

import pytest

from app.planning import (
    Answer,
    CachedInterpreter,
    FallbackInterpreter,
    LLMRequestInterpreter,
    RuleBasedInterpreter,
)
from app.planning.exceptions import InterpretationError
from app.planning.schemas import NO_CONTEXT, VersionChange, WorkKind
from tests.conftest import FakeProvider, fake_llm
from tests.unit.planning.samples import AUTH_QUESTION, DJANGO, MIXED, llm_answer


async def test_llm_answer_becomes_a_validated_analysis() -> None:
    llm = fake_llm(
        "Here you go:\n```json\n" + llm_answer(questions=[AUTH_QUESTION], kind="Feature") + "\n```"
    )
    analysis = await LLMRequestInterpreter(FakeProvider(llm)).interpret(
        "ajoute l'authentification", [], DJANGO
    )
    assert analysis.kind is WorkKind.FEATURE and analysis.interpreter == "llm"
    assert analysis.goal == "Add token authentication" and analysis.targets == [
        "routes",
        "models",
        "security",
    ]
    assert [(q.id, q.blocking) for q in analysis.questions] == [("Q1", True)]
    sent = llm.received[0]
    assert (
        '"request": "ajoute l\'authentification"' in sent[1].content and "Django ==5.0.6" in sent[1].content
    )


async def test_invalid_answer_is_retried_with_the_error() -> None:
    llm = fake_llm("not json at all", llm_answer(kind="bug_fix", goal="Fix it"))
    analysis = await LLMRequestInterpreter(FakeProvider(llm), retries=1).interpret("fix it", [], NO_CONTEXT)
    assert analysis.kind is WorkKind.BUG_FIX
    assert "Your answer was not valid" in llm.received[1][-1].content


async def test_persistent_invalid_answers_raise() -> None:
    llm = fake_llm('{"goal": "x", "kind": "teleportation"}', '{"kind": "feature"}')
    with pytest.raises(InterpretationError, match="did not return a valid analysis"):
        await LLMRequestInterpreter(FakeProvider(llm), retries=1).interpret("x", [], NO_CONTEXT)


async def test_fallback_to_rules_with_a_warning() -> None:
    llm = fake_llm("garbage", "garbage")
    interpreter = FallbackInterpreter(LLMRequestInterpreter(FakeProvider(llm)), RuleBasedInterpreter())
    analysis = await interpreter.interpret("fix the login crash", [], NO_CONTEXT)
    assert (
        analysis.interpreter == "rules" and analysis.kind is WorkKind.BUG_FIX and analysis.confidence == 0.5
    )
    assert "did not return a valid analysis" in analysis.warnings[0]


async def test_unreachable_llm_falls_back_to_rules() -> None:
    class Down(FakeProvider):
        def chat_model(self, **_: object):  # type: ignore[no-untyped-def, override]
            raise ConnectionError("connection refused")

    interpreter = FallbackInterpreter(LLMRequestInterpreter(Down(fake_llm())), RuleBasedInterpreter())
    analysis = await interpreter.interpret("document the API", [], NO_CONTEXT)
    assert analysis.kind is WorkKind.DOCUMENTATION and "LLM is unavailable" in analysis.warnings[0]


@pytest.mark.parametrize(
    ("request_text", "kind"),
    [
        ("Migrate the project to Python 3.13", WorkKind.MIGRATION),
        ("corrige l'erreur du panier", WorkKind.BUG_FIX),
        ("Refactor the billing module", WorkKind.REFACTORING),
        ("Update the README", WorkKind.DOCUMENTATION),
        ("write tests for the parser", WorkKind.TESTING),
        ("explain how routing works", WorkKind.ANALYSIS),
        ("Ajoute un export CSV", WorkKind.FEATURE),
        ("hello there", WorkKind.OTHER),
    ],
)
def test_rule_based_kinds(request_text: str, kind: WorkKind) -> None:
    assert RuleBasedInterpreter().analyze(request_text, [], NO_CONTEXT).kind is kind


def test_rules_extract_versions_paths_and_technologies() -> None:
    analysis = RuleBasedInterpreter().analyze(
        "migrate Django from 5.0 to 5.1 in shop/settings.py", [], DJANGO
    )
    assert analysis.versions == VersionChange(current="5.0", target="5.1")
    assert analysis.technologies == ["Django"] and analysis.targets == ["shop/settings.py"]
    assert analysis.questions == []


def test_rules_ask_what_and_which_version_to_migrate() -> None:
    analysis = RuleBasedInterpreter().analyze("migrate to the latest version", [], MIXED)
    assert [q.id for q in analysis.questions] == ["Q1", "Q2"]
    assert analysis.questions[0].suggestions == ["Symfony", "Vue"]
    answered = RuleBasedInterpreter().analyze(
        "migrate to the latest version",
        [Answer("Q1", "What?", "Symfony"), Answer("Q2", "Which version?", "7.2")],
        MIXED,
    )
    assert answered.questions == [] and answered.technologies == ["Symfony"]
    assert answered.versions == VersionChange(target="7.2")


def test_rules_assume_the_only_framework() -> None:
    analysis = RuleBasedInterpreter().analyze("upgrade to 5.1", [], DJANGO)
    assert analysis.technologies == ["Django"] and analysis.assumptions == [
        "Migrating Django, the project's framework"
    ]


async def test_cache_interprets_each_request_once() -> None:
    llm = fake_llm(llm_answer())  # a single answer: a second LLM call would fail
    interpreter = CachedInterpreter(LLMRequestInterpreter(FakeProvider(llm)))
    first = await interpreter.interpret("add auth", [], DJANGO)
    assert await interpreter.interpret("add auth", [], DJANGO) == first and len(llm.received) == 1


async def test_a_slow_llm_falls_back_to_rules_before_the_tool_timeout() -> None:
    import asyncio

    class Slow(FakeProvider):
        def chat_model(self, **_: object):  # type: ignore[no-untyped-def, override]
            model = fake_llm(llm_answer())

            async def never(*args: object, **kwargs: object) -> None:
                await asyncio.sleep(10)

            object.__setattr__(model, "ainvoke", never)
            return model

    interpreter = FallbackInterpreter(
        LLMRequestInterpreter(Slow(fake_llm()), timeout=0.05), RuleBasedInterpreter()
    )
    analysis = await interpreter.interpret("fix the login crash", [], NO_CONTEXT)
    assert analysis.interpreter == "rules" and "did not answer within 0.05s" in analysis.warnings[0]


def test_the_llm_timeout_must_stay_below_the_tool_timeout() -> None:
    from tests.conftest import make_settings

    with pytest.raises(ValueError, match="PLANNING_LLM_TIMEOUT must be lower than TOOL_TIMEOUT"):
        make_settings(planning_llm_timeout=60, tool_timeout=60)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('x {"a": "http://x.y", // comment\n "b": 1} y', {"a": "http://x.y", "b": 1}),
        ('{"a": "say \\"//hi\\"", "b": 2 // trailing\n}', {"a": 'say "//hi"', "b": 2}),
        (
            '{\n  "kind": "feature", // feature | bug_fix\n  "goal": "Add"\n}',
            {"kind": "feature", "goal": "Add"},
        ),
    ],
    ids=["url-kept", "escaped-quote", "template-comment"],
)
def test_llm_json_with_comments_is_accepted(text: str, expected: dict[str, object]) -> None:
    from app.planning.interpreter import _json_object

    assert _json_object(text) == expected
