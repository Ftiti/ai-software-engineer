"""Framework detection: the 11 required frameworks (AC-2, SC-001) and extensibility (US5)."""

from pathlib import Path

import pytest

from app.capabilities.project import FrameworkDetector, FrameworkRegistry, default_frameworks
from app.capabilities.project.indexer import UnitContext
from app.capabilities.project.schemas import Framework, FrameworkCategory
from tests.unit.project.conftest import Analyze, MakeService, write
from tests.unit.project.samples import COMPANIONS, FRAMEWORK_SAMPLES


@pytest.mark.parametrize("expected", sorted(FRAMEWORK_SAMPLES))
async def test_each_framework_is_identified_without_false_positives(analyze: Analyze, expected: str) -> None:
    model = await analyze(FRAMEWORK_SAMPLES[expected])
    names = {f.name for f in model.frameworks}
    assert expected in names
    assert names == {expected} | COMPANIONS.get(expected, set()), f"unexpected frameworks: {names}"
    framework = next(f for f in model.frameworks if f.name == expected)
    assert framework.confidence >= 0.5 and framework.evidence and framework.unit == "."


@pytest.mark.parametrize(
    ("name", "version"),
    [
        ("Laravel", "^11.0"),
        ("Symfony", "7.1.*"),
        ("FastAPI", ">=0.110"),
        ("Django", "==5.0.6"),
        ("Next.js", "14.2.3"),
        ("Angular", "^17.3.0"),
    ],
)
async def test_framework_version_is_the_declared_constraint(
    analyze: Analyze, name: str, version: str
) -> None:
    model = await analyze(FRAMEWORK_SAMPLES[name])
    assert next(f for f in model.frameworks if f.name == name).version == version


async def test_nest_on_the_express_adapter_is_not_express(analyze: Analyze) -> None:
    """Only direct dependencies count: ``@nestjs/platform-express`` does not make an Express app."""
    model = await analyze(FRAMEWORK_SAMPLES["NestJS"])
    assert any(d.name == "@nestjs/platform-express" for d in model.dependencies.external)
    assert [f.name for f in model.frameworks] == ["NestJS"]


async def test_a_marker_alone_is_not_a_framework(analyze: Analyze) -> None:
    model = await analyze({"artisan": "<?php\n", "manage.py": "print()\n"})
    assert model.frameworks == []


async def test_fastapi_confidence_includes_the_application_import(analyze: Analyze) -> None:
    model = await analyze(FRAMEWORK_SAMPLES["FastAPI"])
    fastapi = model.frameworks[0]
    assert fastapi.confidence == 0.9  # dependency 0.6 + import 0.3
    assert any("app/main.py imports fastapi" in e for e in fastapi.evidence)


# -- US5: extensibility ----------------------------------------------------------------------------


class SvelteDetector(FrameworkDetector):
    name = "Svelte"
    category = FrameworkCategory.FRONTEND
    language = "JavaScript"
    dependencies = ("svelte",)
    markers = ("svelte.config.js",)


class BrokenDetector(FrameworkDetector):
    name = "Broken"
    category = FrameworkCategory.BACKEND
    language = "PHP"

    def detect(self, unit: UnitContext) -> Framework | None:
        raise RuntimeError("plug-in bug")


async def test_a_new_framework_is_one_detector_and_one_registration(
    make_service: MakeService, workspace: Path
) -> None:
    registry = default_frameworks()
    registry.register(SvelteDetector())
    write(workspace, {"package.json": '{"dependencies": {"svelte": "^4.2.0"}}', "svelte.config.js": ""})
    model = await make_service(frameworks=registry).model()
    svelte = next(f for f in model.frameworks if f.name == "Svelte")
    assert (svelte.version, svelte.confidence, svelte.category) == ("^4.2.0", 0.8, FrameworkCategory.FRONTEND)


async def test_a_failing_detector_becomes_a_warning(make_service: MakeService, workspace: Path) -> None:
    write(workspace, FRAMEWORK_SAMPLES["Flask"])
    registry = FrameworkRegistry([BrokenDetector(), *default_frameworks().detectors])
    model = await make_service(frameworks=registry).model()
    assert [f.name for f in model.frameworks] == ["Flask"]
    assert any("'Broken' failed" in w and "plug-in bug" in w for w in model.warnings)


def test_registering_a_framework_twice_is_refused() -> None:
    registry = default_frameworks()
    registry.register(SvelteDetector())
    with pytest.raises(ValueError, match="already registered"):
        registry.register(SvelteDetector())


def test_the_default_registry_supports_the_required_frameworks() -> None:
    names = {d.name for d in default_frameworks().detectors}
    assert set(FRAMEWORK_SAMPLES) <= names
