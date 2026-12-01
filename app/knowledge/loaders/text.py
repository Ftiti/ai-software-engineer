"""Plain text and small configuration files. Lock files and other generated files are not knowledge."""

from app.knowledge.loaders.base import DocumentLoader

GENERATED = frozenset(
    {
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "composer.lock",
        "poetry.lock",
        "uv.lock",
        "cargo.lock",
        "gemfile.lock",
        "pdm.lock",
        "bun.lock",
        "npm-shrinkwrap.json",
    }
)


class TextLoader(DocumentLoader):
    name = "text"
    extensions = (".txt", ".rst", ".adoc", ".text", ".yaml", ".yml", ".toml", ".json", ".ini", ".cfg")
    filenames = ("LICENSE", "AUTHORS", "CONTRIBUTING", "NOTICE")

    def handles(self, path: str) -> bool:
        return path.rsplit("/", 1)[-1].lower() not in GENERATED and super().handles(path)
