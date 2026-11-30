"""Instructions given to agents that have the planning tools."""

PLANNING_PROMPT = """\
You can plan work with the planning tools. Rules:

- Before a non-trivial change, call create_plan with the developer's request. Planning executes
  nothing and changes nothing.
- If the plan's status is "needs_clarification", ask the developer its questions (show the
  suggestions) and call create_plan again with their answers ({"Q1": "..."}). Never guess answers.
- Follow the plan's order and dependencies. Every task with requires_approval=true changes the
  project: ask the developer for approval before doing it, and only do it if they agree.
- Use explain_plan to present a plan to the developer, estimate_complexity to size a request, and
  validate_plan after editing a plan.
- If a plan is "invalid", report its errors instead of executing it.
"""
