"""Planning tools: thin wrappers around the :class:`Planner`. They plan; they never execute.

Error translation and serialisation come from :class:`app.capabilities.base.AsyncCapabilityTool`.
"""

from typing import Any, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.capabilities.base import AsyncCapabilityTool
from app.capabilities.planning.context import PlanStore
from app.planning import Planner
from app.planning.exceptions import PlanningError
from app.planning.schemas import ExecutionPlan, PlanExplanation
from app.tools import BaseTool

InputT = TypeVar("InputT", bound=BaseModel)


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AnalyzeRequestRequest(_Request):
    request: str = Field(description="What the developer wants, in their own words (any language).")
    path: str = Field(default=".", description="Project folder, relative to the workspace, for context.")


class CreatePlanRequest(AnalyzeRequestRequest):
    answers: dict[str, str] = Field(
        default_factory=dict,
        description="Answers to the questions of a previous plan, by question id, e.g. {'Q1': 'JWT tokens'}.",
    )


class PlanReference(_Request):
    plan_id: str | None = Field(default=None, description="Id of a plan returned by create_plan.")
    plan: ExecutionPlan | None = Field(default=None, description="A full plan, e.g. one edited by hand.")

    @model_validator(mode="after")
    def _one(self) -> "PlanReference":
        if (self.plan_id is None) == (self.plan is None):
            raise ValueError("Give exactly one of 'plan_id' or 'plan'")
        return self


class PlanningTool(AsyncCapabilityTool[InputT]):
    errors = (PlanningError,)

    def __init__(self, planner: Planner, store: PlanStore) -> None:
        self._planner = planner
        self._store = store

    def _resolve(self, reference: PlanReference) -> ExecutionPlan:
        return reference.plan if reference.plan is not None else self._store.get(reference.plan_id or "")


class CreatePlanTool(PlanningTool[CreatePlanRequest]):
    name = "create_plan"
    read_only = True
    description = (
        "Turn a request into an execution plan: goal, ordered tasks with dependencies, required "
        "capabilities, risks, approvals, validation steps, expected result. Plans only, executes nothing. "
        "If status is 'needs_clarification', ask the developer the questions and call again with 'answers'."
    )
    input_model = CreatePlanRequest

    async def _arun(self, params: CreatePlanRequest) -> BaseModel:
        plan = await self._planner.plan(params.request, params.path, params.answers)
        self._store.put(plan)
        return plan


class AnalyzeRequestTool(PlanningTool[AnalyzeRequestRequest]):
    name = "analyze_request"
    read_only = True
    description = (
        "Understand a request without planning it: goal, kind of work, targets, technologies, constraints, "
        "assumptions and the questions to ask the developer."
    )
    input_model = AnalyzeRequestRequest

    async def _arun(self, params: AnalyzeRequestRequest) -> BaseModel:
        return await self._planner.analyze(params.request, params.path)


class EstimateComplexityTool(PlanningTool[CreatePlanRequest]):
    name = "estimate_complexity"
    read_only = True
    description = (
        "Estimate the work a request represents: complexity (low to very_high), duration range, "
        "confidence, reasons, and per-task estimates."
    )
    input_model = CreatePlanRequest

    async def _arun(self, params: CreatePlanRequest) -> BaseModel:
        plan, report = await self._planner.estimate(params.request, params.path, params.answers)
        self._store.put(plan)
        return report


class ValidatePlanTool(PlanningTool[PlanReference]):
    name = "validate_plan"
    read_only = True
    description = (
        "Check a plan (by plan_id, or a full plan): dependencies exist and form no cycle, order, approvals "
        "of every modifying task, verification of every change, known capabilities."
    )
    input_model = PlanReference

    async def _arun(self, params: PlanReference) -> BaseModel:
        return self._planner.validate(self._resolve(params))


class ExplainPlanTool(PlanningTool[PlanReference]):
    name = "explain_plan"
    read_only = True
    description = (
        "Explain a plan in plain words: what will be done, in which order, the risks and the approvals."
    )
    input_model = PlanReference

    async def _arun(self, params: PlanReference) -> BaseModel:
        plan = self._resolve(params)
        return PlanExplanation(plan_id=plan.plan_id, explanation=self._planner.explain(plan))


TOOL_CLASSES: tuple[type[PlanningTool[Any]], ...] = (
    CreatePlanTool,
    AnalyzeRequestTool,
    EstimateComplexityTool,
    ValidatePlanTool,
    ExplainPlanTool,
)


def planning_tools(planner: Planner, store: PlanStore) -> list[BaseTool[Any]]:
    return [tool_class(planner, store) for tool_class in TOOL_CLASSES]
