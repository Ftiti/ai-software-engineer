"""Declarative knowledge of the engine: what files, dependencies and folders *mean*.

Everything here is data, evaluated generically by :mod:`detector` and :mod:`analyzer`. Supporting a
new language, tool, CI system or convention source means adding a line to a table, never changing
the pipeline. Framework knowledge lives in :mod:`frameworks`, package-ecosystem knowledge in
:mod:`ecosystems`.

File patterns (``files``) are matched against paths relative to the unit (or project) root:

* without ``/``: the file name, anywhere in the unit (``"jest.config.*"``);
* with ``/``: the relative path (``".github/workflows/*.yml"``);
* starting with ``**/``: the relative path at any depth (``"**/k8s/*.yaml"``).
"""

from dataclasses import dataclass

from app.capabilities.project.schemas import (
    ArchitectureStyle,
    CommandPurpose,
    ConfigCategory,
    LanguageKind,
    ToolCategory,
)

# -- Languages ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LanguageRule:
    name: str
    kind: LanguageKind
    extensions: tuple[str, ...] = ()  # lowercase, with the dot; multi-part allowed (".blade.php")
    filenames: tuple[str, ...] = ()  # exact file names (Dockerfile, Makefile)


_P, _M, _S, _D, _DOC = (
    LanguageKind.PROGRAMMING,
    LanguageKind.MARKUP,
    LanguageKind.STYLESHEET,
    LanguageKind.DATA,
    LanguageKind.DOCUMENTATION,
)

LANGUAGES: tuple[LanguageRule, ...] = (
    LanguageRule("Blade", _M, (".blade.php",)),  # before PHP: longest extension wins
    LanguageRule("Python", _P, (".py", ".pyi")),
    LanguageRule("PHP", _P, (".php",)),
    LanguageRule("JavaScript", _P, (".js", ".jsx", ".mjs", ".cjs")),
    LanguageRule("TypeScript", _P, (".ts", ".tsx", ".mts", ".cts")),
    LanguageRule("Vue", _P, (".vue",)),
    LanguageRule("Svelte", _P, (".svelte",)),
    LanguageRule("Java", _P, (".java",)),
    LanguageRule("Kotlin", _P, (".kt", ".kts")),
    LanguageRule("Scala", _P, (".scala",)),
    LanguageRule("Groovy", _P, (".groovy", ".gradle")),
    LanguageRule("Go", _P, (".go",)),
    LanguageRule("Rust", _P, (".rs",)),
    LanguageRule("Ruby", _P, (".rb", ".rake"), ("Gemfile", "Rakefile")),
    LanguageRule("C", _P, (".c", ".h")),
    LanguageRule("C++", _P, (".cpp", ".cc", ".cxx", ".hpp", ".hh")),
    LanguageRule("C#", _P, (".cs",)),
    LanguageRule("Swift", _P, (".swift",)),
    LanguageRule("Dart", _P, (".dart",)),
    LanguageRule("Elixir", _P, (".ex", ".exs")),
    LanguageRule("Shell", _P, (".sh", ".bash", ".zsh")),
    LanguageRule("SQL", _P, (".sql",)),
    LanguageRule("Dockerfile", _D, (".dockerfile",), ("Dockerfile",)),
    LanguageRule("Makefile", _D, (".mk",), ("Makefile", "makefile", "GNUmakefile")),
    LanguageRule("HTML", _M, (".html", ".htm")),
    LanguageRule("Twig", _M, (".twig",)),
    LanguageRule("Jinja", _M, (".jinja", ".jinja2", ".j2")),
    LanguageRule("CSS", _S, (".css",)),
    LanguageRule("SCSS", _S, (".scss", ".sass")),
    LanguageRule("Less", _S, (".less",)),
    LanguageRule("JSON", _D, (".json",)),
    LanguageRule("YAML", _D, (".yml", ".yaml")),
    LanguageRule("TOML", _D, (".toml",)),
    LanguageRule("XML", _D, (".xml",)),
    LanguageRule("INI", _D, (".ini", ".cfg")),
    LanguageRule("Markdown", _DOC, (".md", ".mdx")),
    LanguageRule("reStructuredText", _DOC, (".rst",)),
)

# Source extensions of each language, used to recognise test files and per-unit languages.
JS_LANGUAGES = frozenset({"JavaScript", "TypeScript"})

# -- Tools ----------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ToolRule:
    """A tool is used when one of its files exists, one of its packages is a direct dependency, or
    one of its configuration keys is present (``("pyproject.toml", "tool.pytest")``)."""

    name: str
    category: ToolCategory
    files: tuple[str, ...] = ()
    dependencies: tuple[str, ...] = ()
    config: tuple[tuple[str, str], ...] = ()
    # Default test command when the project declares none; "{prefix}" runs it in the unit's
    # environment (e.g. "poetry run ").
    test_command: str | None = None
    project_wide: bool = False  # evaluated once on the whole repository (CI, orchestration)


_BUILD, _TEST, _LINT, _FMT, _TYPE = (
    ToolCategory.BUILD_TOOL,
    ToolCategory.TEST_FRAMEWORK,
    ToolCategory.LINTER,
    ToolCategory.FORMATTER,
    ToolCategory.TYPE_CHECKER,
)

TOOL_RULES: tuple[ToolRule, ...] = (
    # Build tools
    ToolRule("Vite", _BUILD, ("vite.config.*",), ("vite",)),
    ToolRule("Webpack", _BUILD, ("webpack.config.*",), ("webpack",)),
    ToolRule("Rollup", _BUILD, ("rollup.config.*",), ("rollup",)),
    ToolRule("esbuild", _BUILD, (), ("esbuild",)),
    ToolRule("Parcel", _BUILD, (".parcelrc",), ("parcel",)),
    ToolRule("TypeScript compiler", _BUILD, ("tsconfig.json",), ("typescript",)),
    ToolRule("Angular CLI", _BUILD, ("angular.json",), ("@angular/cli",)),
    ToolRule("Laravel Mix", _BUILD, ("webpack.mix.js",), ("laravel-mix",)),
    ToolRule("Webpack Encore", _BUILD, (), ("@symfony/webpack-encore",)),
    ToolRule("Make", _BUILD, ("Makefile", "makefile", "GNUmakefile")),
    ToolRule("CMake", _BUILD, ("CMakeLists.txt",)),
    ToolRule("Maven", _BUILD, ("pom.xml",)),
    ToolRule("Gradle", _BUILD, ("build.gradle", "build.gradle.kts")),
    ToolRule(
        "Hatch", _BUILD, ("hatch.toml",), (), (("pyproject.toml", "build-system.build-backend=hatchling"),)
    ),
    ToolRule(
        "setuptools",
        _BUILD,
        ("setup.py",),
        (),
        (("pyproject.toml", "build-system.build-backend=setuptools"),),
    ),
    ToolRule("Poetry", _BUILD, (), (), (("pyproject.toml", "build-system.build-backend=poetry"),)),
    ToolRule("Docker", _BUILD, ("Dockerfile", "*.Dockerfile", "Dockerfile.*")),
    # Test frameworks
    ToolRule(
        "pytest",
        _TEST,
        ("pytest.ini", "conftest.py"),
        ("pytest",),
        (("pyproject.toml", "tool.pytest"), ("setup.cfg", "tool:pytest"), ("tox.ini", "pytest")),
        "{prefix}pytest",
    ),
    ToolRule(
        "PHPUnit", _TEST, ("phpunit.xml", "phpunit.xml.dist"), ("phpunit/phpunit",), (), "vendor/bin/phpunit"
    ),
    ToolRule("Pest", _TEST, ("tests/Pest.php",), ("pestphp/pest",), (), "vendor/bin/pest"),
    ToolRule("Jest", _TEST, ("jest.config.*",), ("jest",), (("package.json", "jest"),), "npx jest"),
    ToolRule("Vitest", _TEST, ("vitest.config.*",), ("vitest",), (), "npx vitest run"),
    ToolRule("Mocha", _TEST, (".mocharc*",), ("mocha",), (), "npx mocha"),
    ToolRule("Jasmine", _TEST, ("jasmine.json",), ("jasmine", "jasmine-core")),
    ToolRule("Karma", _TEST, ("karma.conf.*",), ("karma",)),
    ToolRule("Cypress", _TEST, ("cypress.config.*", "cypress.json"), ("cypress",)),
    ToolRule("Playwright", _TEST, ("playwright.config.*",), ("@playwright/test",)),
    ToolRule("Go test", _TEST, ("*_test.go",), (), (), "go test ./..."),
    ToolRule("Cargo test", _TEST, (), (), (("Cargo.toml", "package"),), "cargo test"),
    ToolRule("RSpec", _TEST, (".rspec",), ("rspec",), (), "bundle exec rspec"),
    # Linters, formatters, type checkers
    ToolRule("Ruff", _LINT, ("ruff.toml", ".ruff.toml"), ("ruff",), (("pyproject.toml", "tool.ruff"),)),
    ToolRule("Flake8", _LINT, (".flake8",), ("flake8",), (("setup.cfg", "flake8"), ("tox.ini", "flake8"))),
    ToolRule("Pylint", _LINT, (".pylintrc", "pylintrc"), ("pylint",), (("pyproject.toml", "tool.pylint"),)),
    ToolRule(
        "ESLint", _LINT, (".eslintrc*", "eslint.config.*"), ("eslint",), (("package.json", "eslintConfig"),)
    ),
    ToolRule("Stylelint", _LINT, (".stylelintrc*", "stylelint.config.*"), ("stylelint",)),
    ToolRule(
        "PHPStan", _LINT, ("phpstan.neon", "phpstan.neon.dist"), ("phpstan/phpstan", "larastan/larastan")
    ),
    ToolRule("Psalm", _LINT, ("psalm.xml", "psalm.xml.dist"), ("vimeo/psalm",)),
    ToolRule(
        "PHP_CodeSniffer",
        _LINT,
        ("phpcs.xml", "phpcs.xml.dist", ".phpcs.xml"),
        ("squizlabs/php_codesniffer",),
    ),
    ToolRule("RuboCop", _LINT, (".rubocop.yml",), ("rubocop",)),
    ToolRule("golangci-lint", _LINT, (".golangci.yml", ".golangci.yaml")),
    ToolRule("Ruff format", _FMT, (), (), (("pyproject.toml", "tool.ruff.format"),)),
    ToolRule("Black", _FMT, (), ("black",), (("pyproject.toml", "tool.black"),)),
    ToolRule("isort", _FMT, (".isort.cfg",), ("isort",), (("pyproject.toml", "tool.isort"),)),
    ToolRule(
        "Prettier",
        _FMT,
        (".prettierrc*", "prettier.config.*"),
        ("prettier",),
        (("package.json", "prettier"),),
    ),
    ToolRule("Biome", _FMT, ("biome.json", "biome.jsonc"), ("@biomejs/biome",)),
    ToolRule(
        "PHP-CS-Fixer", _FMT, (".php-cs-fixer.php", ".php-cs-fixer.dist.php"), ("friendsofphp/php-cs-fixer",)
    ),
    ToolRule("Laravel Pint", _FMT, ("pint.json",), ("laravel/pint",)),
    ToolRule("rustfmt", _FMT, ("rustfmt.toml", ".rustfmt.toml")),
    ToolRule(
        "mypy",
        _TYPE,
        ("mypy.ini", ".mypy.ini"),
        ("mypy",),
        (("pyproject.toml", "tool.mypy"), ("setup.cfg", "mypy")),
    ),
    ToolRule("Pyright", _TYPE, ("pyrightconfig.json",), ("pyright",), (("pyproject.toml", "tool.pyright"),)),
    ToolRule("TypeScript", _TYPE, ("tsconfig.json",), ("typescript",)),
    # CI/CD (project-wide)
    ToolRule(
        "GitHub Actions",
        ToolCategory.CI,
        (".github/workflows/*.yml", ".github/workflows/*.yaml"),
        project_wide=True,
    ),
    ToolRule("GitLab CI", ToolCategory.CI, (".gitlab-ci.yml",), project_wide=True),
    ToolRule("Jenkins", ToolCategory.CI, ("Jenkinsfile",), project_wide=True),
    ToolRule("CircleCI", ToolCategory.CI, (".circleci/config.yml",), project_wide=True),
    ToolRule("Azure Pipelines", ToolCategory.CI, ("azure-pipelines.yml",), project_wide=True),
    ToolRule("Bitbucket Pipelines", ToolCategory.CI, ("bitbucket-pipelines.yml",), project_wide=True),
    ToolRule("Travis CI", ToolCategory.CI, (".travis.yml",), project_wide=True),
    # Containers and orchestration (project-wide)
    ToolRule(
        "Docker",
        ToolCategory.CONTAINER,
        ("Dockerfile", "*.Dockerfile", "Dockerfile.*", ".dockerignore"),
        project_wide=True,
    ),
    ToolRule(
        "Docker Compose",
        ToolCategory.CONTAINER,
        (
            "docker-compose.yml",
            "docker-compose.yaml",
            "docker-compose.*.yml",
            "docker-compose.*.yaml",
            "compose.yml",
            "compose.yaml",
        ),
        project_wide=True,
    ),
    ToolRule(
        "Kubernetes",
        ToolCategory.ORCHESTRATION,
        ("**/k8s/*.yaml", "**/k8s/*.yml", "**/kubernetes/*.yaml", "**/kubernetes/*.yml"),
        project_wide=True,
    ),
    ToolRule("Helm", ToolCategory.ORCHESTRATION, ("Chart.yaml",), project_wide=True),
    # Monorepo tools (project-wide; npm/Yarn/pnpm/Cargo/uv workspaces come from the manifests)
    ToolRule("pnpm workspaces", ToolCategory.MONOREPO_TOOL, ("pnpm-workspace.yaml",), project_wide=True),
    ToolRule("Lerna", ToolCategory.MONOREPO_TOOL, ("lerna.json",), project_wide=True),
    ToolRule("Nx", ToolCategory.MONOREPO_TOOL, ("nx.json",), project_wide=True),
    ToolRule("Turborepo", ToolCategory.MONOREPO_TOOL, ("turbo.json",), project_wide=True),
    ToolRule("Rush", ToolCategory.MONOREPO_TOOL, ("rush.json",), project_wide=True),
    ToolRule("Go workspaces", ToolCategory.MONOREPO_TOOL, ("go.work",), project_wide=True),
)

# The project's own list of files that are not part of it (generated, local), read at the root.
IGNORE_FILE = ".gitignore"

# Containers: files whose CMD/ENTRYPOINT is an entry point.
DOCKERFILE_PATTERNS: tuple[str, ...] = ("Dockerfile", "Dockerfile.*", "*.Dockerfile")
# Make: files whose targets are commands, and the purpose of well-known target names.
MAKEFILE_NAMES: tuple[str, ...] = ("Makefile", "makefile", "GNUmakefile")
MAKE_TARGET_PURPOSES: dict[str, CommandPurpose] = {
    "install": CommandPurpose.INSTALL,
    "build": CommandPurpose.BUILD,
    "test": CommandPurpose.TEST,
    "tests": CommandPurpose.TEST,
    "run": CommandPurpose.RUN,
    "start": CommandPurpose.RUN,
    "serve": CommandPurpose.DEV,
    "dev": CommandPurpose.DEV,
    "lint": CommandPurpose.LINT,
    "format": CommandPurpose.FORMAT,
    "fmt": CommandPurpose.FORMAT,
    "typecheck": CommandPurpose.TYPECHECK,
    "type-check": CommandPurpose.TYPECHECK,
}

# Configuration category of the files matched by a tool rule.
CONFIG_CATEGORY_OF_TOOL: dict[ToolCategory, ConfigCategory] = {
    ToolCategory.PACKAGE_MANAGER: ConfigCategory.PACKAGE,
    ToolCategory.BUILD_TOOL: ConfigCategory.BUILD,
    ToolCategory.TEST_FRAMEWORK: ConfigCategory.TEST,
    ToolCategory.LINTER: ConfigCategory.LINT,
    ToolCategory.FORMATTER: ConfigCategory.FORMAT,
    ToolCategory.TYPE_CHECKER: ConfigCategory.TYPE_CHECK,
    ToolCategory.CI: ConfigCategory.CI,
    ToolCategory.CONTAINER: ConfigCategory.CONTAINER,
    ToolCategory.ORCHESTRATION: ConfigCategory.CONTAINER,
    ToolCategory.MONOREPO_TOOL: ConfigCategory.BUILD,
}

# Tool files that are not configuration (sources, lock files).
NON_CONFIG_PATTERNS: tuple[str, ...] = ("*_test.go", "conftest.py", "setup.py", "tests/Pest.php")

# Other configuration files worth listing.
EDITOR_CONFIG_FILES: tuple[str, ...] = (".editorconfig", ".vscode/settings.json", ".pre-commit-config.yaml")

# -- Environment files ----------------------------------------------------------------------------

# Read (variable names only): they are meant to be committed and hold no secret values.
ENV_TEMPLATE_PATTERNS: tuple[str, ...] = (
    ".env.example",
    ".env.dist",
    ".env.sample",
    ".env.template",
    ".env.*.example",
    ".env.*.dist",
    "*.env.example",
    "env.example",
)
# Listed by name only, never read.
ENV_FILE_PATTERNS: tuple[str, ...] = (".env", ".env.*", "*.env")

# -- Conventions ----------------------------------------------------------------------------------

# (file, dotted key) holding a maximum line length, by priority.
LINE_LENGTH_SOURCES: tuple[tuple[str, str], ...] = (
    ("pyproject.toml", "tool.ruff.line-length"),
    ("ruff.toml", "line-length"),
    (".ruff.toml", "line-length"),
    ("pyproject.toml", "tool.black.line-length"),
    (".prettierrc", "printWidth"),
    (".prettierrc.json", "printWidth"),
    ("biome.json", "formatter.lineWidth"),
)
# (file, dotted key) holding an indentation width.
INDENT_SIZE_SOURCES: tuple[tuple[str, str], ...] = (
    (".prettierrc", "tabWidth"),
    (".prettierrc.json", "tabWidth"),
    ("biome.json", "formatter.indentWidth"),
)

# Test files and folders, matched on file and folder names.
TEST_FILE_PATTERNS: tuple[str, ...] = (
    "test_*.py",
    "*_test.py",
    "*Test.php",
    "*.test.js",
    "*.test.jsx",
    "*.test.ts",
    "*.test.tsx",
    "*.spec.js",
    "*.spec.jsx",
    "*.spec.ts",
    "*.spec.tsx",
    "*_test.go",
    "*_spec.rb",
    "*Test.java",
    "*Tests.cs",
)
TEST_DIRECTORY_NAMES: frozenset[str] = frozenset(
    {"tests", "test", "__tests__", "spec", "specs", "e2e", "cypress"}
)

# -- Architecture ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ArchitectureRule:
    """A style is recognised when at least ``required`` of ``groups`` have a matching folder.

    Each group lists alternative folder names (compared case-insensitively, ``-``/``_`` ignored).
    """

    style: ArchitectureStyle
    groups: tuple[frozenset[str], ...]
    required: int


def _names(*names: str) -> frozenset[str]:
    return frozenset(names)


ARCHITECTURE_RULES: tuple[ArchitectureRule, ...] = (
    ArchitectureRule(
        ArchitectureStyle.MVC,
        (
            _names("controllers", "controller"),
            _names("models", "model"),
            _names("views", "view", "templates"),
        ),
        3,
    ),
    ArchitectureRule(
        ArchitectureStyle.LAYERED,
        (
            _names("controllers", "api", "routes", "routers", "handlers", "presentation", "web"),
            _names("services", "service", "business", "logic"),
            _names("repositories", "repository", "dao", "persistence", "db", "database"),
            _names("models", "entities", "entity", "schemas"),
        ),
        3,
    ),
    ArchitectureRule(
        ArchitectureStyle.CLEAN,
        (
            _names("domain"),
            _names("application", "usecases", "usecase"),
            _names("infrastructure", "infra"),
            _names("presentation", "interfaces", "ui", "delivery"),
        ),
        3,
    ),
    ArchitectureRule(
        ArchitectureStyle.HEXAGONAL,
        (_names("ports", "port"), _names("adapters", "adapter"), _names("domain", "core")),
        3,
    ),
)
# Folders whose sub-folders are feature/domain modules (modular architecture).
MODULE_CONTAINER_NAMES: frozenset[str] = frozenset(
    {"modules", "features", "domains", "contexts", "bounded_contexts"}
)
COMPONENT_FOLDER_NAMES: frozenset[str] = frozenset({"components"})
