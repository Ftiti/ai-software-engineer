"""Scheduling: which tasks may run now, which can never run, and in what waves.

Pure functions of a plan and the task runs: readiness is recomputed from task states at every step, so
resuming after an approval or a restart, and partial failures, stay correct.
"""

from collections.abc import Mapping, Sequence

from app.runtime.schemas import TaskRun, WorkPlan, WorkTask
from app.runtime.state import BLOCKING_TASK_STATES, DONE_TASK_STATES, TaskState


class Scheduler:
    def __init__(self, max_parallel: int = 1) -> None:
        if max_parallel < 1:
            raise ValueError("max_parallel must be at least 1")
        self.max_parallel = max_parallel

    @staticmethod
    def ready(plan: WorkPlan, runs: Mapping[str, TaskRun]) -> list[WorkTask]:
        """Pending tasks whose dependencies all completed, in plan order."""
        return [
            task
            for task in plan.tasks
            if runs[task.id].state is TaskState.PENDING
            and all(runs[d].state is TaskState.COMPLETED for d in task.depends_on if d in runs)
        ]

    @staticmethod
    def blocked(plan: WorkPlan, runs: Mapping[str, TaskRun]) -> dict[str, str]:
        """Pending tasks that can never run (a dependency failed, was refused or skipped, directly or
        transitively), with the reason. Their runs are not changed here."""
        states = {task_id: run.state for task_id, run in runs.items()}
        blocked: dict[str, str] = {}
        changed = True
        while changed:
            changed = False
            for task in plan.tasks:
                if states[task.id] is not TaskState.PENDING or task.id in blocked:
                    continue
                cause = next((d for d in task.depends_on if states.get(d) in BLOCKING_TASK_STATES), None)
                if cause is not None:
                    blocked[task.id] = f"depends on {cause}, which {states[cause]}"
                    states[task.id] = TaskState.SKIPPED
                    changed = True
        return blocked

    @staticmethod
    def finished(runs: Mapping[str, TaskRun]) -> bool:
        return all(run.state in DONE_TASK_STATES for run in runs.values())

    def waves(self, tasks: Sequence[WorkTask]) -> list[list[WorkTask]]:
        """``tasks`` (all ready) in groups of at most ``max_parallel``."""
        return [list(tasks[i : i + self.max_parallel]) for i in range(0, len(tasks), self.max_parallel)]
