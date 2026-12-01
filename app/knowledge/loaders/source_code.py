"""Source code of any language: chunked by definitions when Code Intelligence understands it."""

from app.knowledge.loaders.base import DocumentLoader


class SourceCodeLoader(DocumentLoader):
    name = "source_code"
    extensions = (
        ".py",
        ".pyi",
        ".php",
        ".js",
        ".jsx",
        ".mjs",
        ".cjs",
        ".ts",
        ".tsx",
        ".vue",
        ".svelte",
        ".java",
        ".kt",
        ".kts",
        ".scala",
        ".go",
        ".rs",
        ".rb",
        ".c",
        ".h",
        ".cpp",
        ".cc",
        ".hpp",
        ".cs",
        ".swift",
        ".dart",
        ".ex",
        ".exs",
        ".sh",
        ".bash",
        ".sql",
        ".html",
        ".twig",
        ".css",
        ".scss",
    )
    filenames = ("Dockerfile", "Makefile", "Jenkinsfile", "Gemfile", "Rakefile")
