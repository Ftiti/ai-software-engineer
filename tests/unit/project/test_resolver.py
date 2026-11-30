"""Resolver: entry points, modules, commands and dependencies (FR-016-020)."""

from app.capabilities.project.schemas import CommandPurpose, EntryPointKind, ModuleKind
from tests.unit.project.conftest import Analyze
from tests.unit.project.samples import DJANGO, EXPRESS, FLASK


async def test_django_entry_points_modules_and_commands(analyze: Analyze) -> None:
    model = await analyze(DJANGO)
    entries = {e.path: e for e in model.entry_points}
    assert (
        entries["manage.py"].kind is EntryPointKind.CLI and entries["manage.py"].command == "python manage.py"
    )
    assert {"mysite/wsgi.py", "mysite/asgi.py", "mysite/urls.py"} <= set(entries)
    assert "polls/urls.py" not in entries  # an app's urls are not the project's entry point
    assert [(m.name, m.kind) for m in model.modules if m.kind is ModuleKind.APP] == [
        ("polls", ModuleKind.APP)
    ]
    by_purpose = {c.purpose: c.command for c in model.build.commands}
    assert by_purpose[CommandPurpose.RUN] == "python manage.py runserver"
    assert by_purpose[CommandPurpose.INSTALL] == "pip install -r requirements.txt"
    assert by_purpose[CommandPurpose.TEST] == "python manage.py test"  # framework default
    dev = [d for d in model.dependencies.external if d.manifest == "requirements-dev.txt"]
    assert [(d.name, d.scope) for d in dev] == [("pytest-django", "development")]


async def test_flask_application_entry_point(analyze: Analyze) -> None:
    model = await analyze(FLASK)
    app = next(e for e in model.entry_points if e.path == "app.py")
    assert app.kind is EntryPointKind.WEB and app.command == "flask --app app run"
    assert any(c.command == "flask --app app run --debug" for c in model.build.commands)


async def test_express_entry_points_from_manifest_and_convention(analyze: Analyze) -> None:
    model = await analyze(EXPRESS)
    sources = {(e.path, e.source) for e in model.entry_points}
    assert ("server.js", "Express") in sources  # convention (deduplicated with 'main')
    commands = {c.purpose: c.command for c in model.build.commands}
    assert commands[CommandPurpose.RUN] == "npm start" and commands[CommandPurpose.TEST] == "npm test"


async def test_makefile_targets_are_commands(analyze: Analyze) -> None:
    model = await analyze(
        {"Makefile": "install:\n\tpip install .\ntest: install\n\tpytest\nX := 1\n", "a.py": ""}
    )
    assert [(c.purpose, c.command) for c in model.build.commands] == [
        (CommandPurpose.INSTALL, "make install"),
        (CommandPurpose.TEST, "make test"),
    ]


async def test_declared_test_command_wins_over_tool_defaults(analyze: Analyze) -> None:
    model = await analyze(
        {
            "pyproject.toml": '[project]\nname = "x"\ndependencies = []\n[tool.pytest.ini_options]\n',
            "Makefile": "test:\n",
        }
    )
    assert [c.command for c in model.tests.commands] == ["make test"]


async def test_pytest_default_uses_the_environment_prefix(analyze: Analyze) -> None:
    model = await analyze({"pyproject.toml": '[project]\nname = "x"\n[tool.poetry]\n', "conftest.py": ""})
    assert [c.command for c in model.tests.commands] == ["poetry run pytest"]
