"""Project understanding tools: thin wrappers exposing :class:`ProjectService`.

Error translation and serialisation come from :class:`app.capabilities.base.AsyncCapabilityTool`.
"""

from typing import Any, TypeVar

from pydantic import BaseModel

from app.capabilities.base import AsyncCapabilityTool
from app.capabilities.filesystem.exceptions import FilesystemError
from app.capabilities.project.exceptions import ProjectError
from app.capabilities.project.schemas import DependencyRequest, ProjectRequest
from app.capabilities.project.service import ProjectService
from app.tools import BaseTool

InputT = TypeVar("InputT", bound=BaseModel)


class ProjectTool(AsyncCapabilityTool[InputT]):
    errors = (ProjectError, FilesystemError)

    def __init__(self, service: ProjectService) -> None:
        self._service = service


class AnalyzeProjectTool(ProjectTool[ProjectRequest]):
    name = "analyze_project"
    read_only = True
    description = (
        "Understand a whole project in one call: type, languages, frameworks, architecture, units "
        "(sub-projects), modules, dependencies, entry points, configuration, CI/Docker, tests, build "
        "commands and coding conventions, each with confidence and evidence. Start here on an unfamiliar "
        "project; results are cached until files change."
    )
    input_model = ProjectRequest

    async def _arun(self, params: ProjectRequest) -> BaseModel:
        return await self._service.model(params.path, refresh=params.refresh)


class DetectLanguageTool(ProjectTool[ProjectRequest]):
    name = "detect_language"
    read_only = True
    description = "Programming languages of the project (files, size share, primary language), per unit."
    input_model = ProjectRequest

    async def _arun(self, params: ProjectRequest) -> BaseModel:
        return await self._service.languages(params.path, refresh=params.refresh)


class DetectFrameworkTool(ProjectTool[ProjectRequest]):
    name = "detect_framework"
    read_only = True
    description = (
        "Frameworks used by the project (e.g. Laravel, Symfony, Django, FastAPI, Flask, React, Next.js, "
        "Vue, Angular, Express, NestJS) with version constraint, unit, confidence and evidence."
    )
    input_model = ProjectRequest

    async def _arun(self, params: ProjectRequest) -> BaseModel:
        return await self._service.frameworks(params.path, refresh=params.refresh)


class DetectArchitectureTool(ProjectTool[ProjectRequest]):
    name = "detect_architecture"
    read_only = True
    description = (
        "Architecture of the project: type (backend, frontend, full-stack, library, CLI, monorepo, "
        "microservices), styles (MVC, layered, clean, hexagonal, modular...), layers, services, units "
        "and modules."
    )
    input_model = ProjectRequest

    async def _arun(self, params: ProjectRequest) -> BaseModel:
        return await self._service.architecture(params.path, refresh=params.refresh)


class DetectDependenciesTool(ProjectTool[DependencyRequest]):
    name = "detect_dependencies"
    read_only = True
    description = (
        "Declared dependencies (name, version constraint, runtime/development, ecosystem, manifest), "
        "package managers, and dependencies between the project's own units."
    )
    input_model = DependencyRequest

    async def _arun(self, params: DependencyRequest) -> BaseModel:
        return await self._service.dependencies(
            params.path, refresh=params.refresh, include_dev=params.include_dev, unit=params.unit
        )


class DetectEntrypointsTool(ProjectTool[ProjectRequest]):
    name = "detect_entrypoints"
    read_only = True
    description = (
        "Entry points (web application, CLI, front-end bootstrap, scripts, containers) and the commands "
        "to install, build, test, run and lint the project."
    )
    input_model = ProjectRequest

    async def _arun(self, params: ProjectRequest) -> BaseModel:
        return await self._service.entry_points(params.path, refresh=params.refresh)


class SummarizeProjectTool(ProjectTool[ProjectRequest]):
    name = "summarize_project"
    read_only = True
    description = "A short description of the project (at most 400 words) and its key facts."
    input_model = ProjectRequest

    async def _arun(self, params: ProjectRequest) -> BaseModel:
        return await self._service.summary(params.path, refresh=params.refresh)


TOOL_CLASSES: tuple[type[ProjectTool[Any]], ...] = (
    AnalyzeProjectTool,
    DetectLanguageTool,
    DetectFrameworkTool,
    DetectArchitectureTool,
    DetectDependenciesTool,
    DetectEntrypointsTool,
    SummarizeProjectTool,
)


def project_tools(service: ProjectService) -> list[BaseTool[Any]]:
    """One instance of every project tool, sharing ``service``."""
    return [tool_class(service) for tool_class in TOOL_CLASSES]
