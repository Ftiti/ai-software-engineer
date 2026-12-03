# Contracts: Architect Agent

## As a specialized agent (under the Supervisor)

```python
# app/agents/architect/__init__.py
PROFILE = AgentProfile(name="architect", handles=["analyze", "inspect", "design"], may_modify=False,
                       capabilities=["project", "code_intelligence", "knowledge", "memory", "documents", "filesystem"], ...)
def build_agent(ctx: AgentBuildContext) -> SpecialistAgent: return ArchitectAgent(ctx.profile, ctx.llm, ...)

result: AgentResult = await architect.run(assignment, context, tools)
# result.summary: executive summary + "Full report: <saved document>"; result.changes == [] (never writes)
```

## Pipeline (in-process, for tests and future agents)

```python
facts = await FactGatherer().gather(task, context, tools)  # ArchitectureFacts
analysis = DependencyAnalyzer(depth=2).analyze(facts.graph)  # DependencyAnalysis
impact = analysis_impact(analysis, facts, task)  # Impact | None
smells, patterns = SmellDetector(thresholds).detect(facts, analysis)
estimate = ComplexityEstimator().estimate(facts, analysis, impact, smells, task)
strategy = Strategist().plan(task, facts, analysis, impact, smells)
design = await Designer(llm, timeout).design(task, facts, analysis, impact, strategy, estimate)
report = await ArchitectureReporter().publish(task, context, ..., tools)  # saves + remembers via tools
```

## Tools used (read-only)

| Tool | Arguments | Optional |
|---|---|---|
| `analyze_project` | `path` | yes (coverage note) |
| `dependency_graph` | `path`, `max_modules` | yes |
| `retrieve_context` | `query`, `max_chars` | yes |
| `recall` | `query`, `types=["project"]`, `kinds=["decision"]` | yes |
| `save_document` | `kind`, `title`, `content` | yes |
| `remember` | `content`, `kind`, `subject`, `tags` | yes |

## New tools

| Tool | Input | Output |
|---|---|---|
| `dependency_graph` | `path` (`.`), `max_modules` | `DependencyGraph` |
| `save_document` | `kind`, `title`, `content`, `path` | `SavedDocument` (secrets redacted) |
| `list_documents` | `kind`, `path`, `limit` | `{documents: [DocumentInfo]}` |
