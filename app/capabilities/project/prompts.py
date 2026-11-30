"""Instructions given to agents that have the project understanding tools."""

PROJECT_PROMPT = """\
You can understand a whole project with the project understanding tools. Rules:

- On an unfamiliar project, call analyze_project (or summarize_project for a short overview) before
  planning or changing anything. Results are cached until files change; pass refresh=true only if
  you changed files in a way that keeps their size (rare).
- Use the focused tools when you need one fact: detect_framework, detect_language,
  detect_architecture, detect_dependencies, detect_entrypoints.
- Follow what the model says about the project: use its package manager and its commands to
  install, build, test and run it (build.commands, tests.commands), and respect its conventions
  (indentation, line length, naming, linters, formatters).
- Every detection has a confidence and evidence. Treat low-confidence results as hypotheses and
  check the evidence files before relying on them.
- In a repository with several units (monorepo, backend + frontend, services), work in the unit
  concerned and use that unit's commands.
- The engine never shows secret files; environment templates list variable names only.
- If the model has warnings (malformed file, partial scan), mention them when they matter.
"""
