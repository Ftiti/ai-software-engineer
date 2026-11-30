# Tool Contracts: Planner Engine

All planning tools are read-only: they never execute, call other tools or change files (FR-019). Errors
are readable `ToolResult` errors.

| Tool | Input | Output |
|---|---|---|
| `create_plan` | `request` (str, required), `path` (str, default `.`: project folder for context), `answers` (object `{question_id: answer}`, optional) | `ExecutionPlan` (status `ready` or `needs_clarification` with `questions`) |
| `analyze_request` | `request`, `path` | `RequestAnalysis` (goal, kind, targets, constraints, assumptions, questions, confidence) |
| `estimate_complexity` | `request`, `path`, `answers` (optional) | `{plan_id, complexity, min_minutes, max_minutes, confidence, reasons, tasks: [{id, title, estimate}]}` |
| `validate_plan` | `plan_id` (str) **or** `plan` (object: an `ExecutionPlan`) | `ValidationReport` |
| `explain_plan` | `plan_id` **or** `plan` | `{plan_id, explanation}` (plain text, ≤ 400 words) |

Example flow:

```text
create_plan {"request": "add authentication"}
  -> status "needs_clarification", questions [{"id": "Q1", "text": "Which authentication method?",
     "suggestions": ["session login", "token (JWT)", "social login"], "blocking": true}]
create_plan {"request": "add authentication", "answers": {"Q1": "token (JWT)"}}
  -> status "ready", plan_id "3fa9c1d27b40", tasks T01..T09, approvals [T05, T06, T08]
explain_plan {"plan_id": "3fa9c1d27b40"}
```

## In-process contract (future Supervisor)

```python
planner: Planner  # built by the composition root
plan = await planner.plan(request, path=".", answers={})
report = planner.validate(plan)
text = planner.explain(plan)
```
