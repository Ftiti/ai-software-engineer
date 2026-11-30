"""Smaller ecosystems: Go modules, Cargo (Rust), Bundler (Ruby), Maven and Gradle (JVM).

Go, Cargo and Bundler dependencies are read; Maven and Gradle are recognised (package manager,
commands) without parsing their build scripts.
"""

import re
from collections.abc import Sequence
from typing import Any

from app.capabilities.project.ecosystems.base import Ecosystem, Manifest
from app.capabilities.project.paths import join
from app.capabilities.project.scanner import FileReader
from app.capabilities.project.schemas import CommandPurpose, DependencyScope

_GO_REQUIRE = re.compile(r"^\s*([^\s()]+)\s+(v[^\s]+)")
_GEM = re.compile(r"""^\s*gem\s+['"]([^'"]+)['"](?:\s*,\s*['"]([^'"]+)['"])?""")
_GROUP = re.compile(r"^\s*group\s+(.+?)\s+do\b")


class GoEcosystem(Ecosystem):
    name = "go"
    manifest_files = ("go.mod",)

    def parse(self, unit: str, files: Sequence[str], reader: FileReader) -> Manifest | None:
        found = self.in_unit(unit, files, "go.mod")
        if not found:
            return None
        path = found[0]
        manifest = Manifest(ecosystem=self.name, unit=unit, files=[path], package_manager="go modules")
        in_block = False
        for line in (reader.text(path) or "").splitlines():
            stripped = line.split("//", 1)[0].strip()
            if stripped.startswith("module "):
                manifest.name = stripped.split(None, 1)[1]
            elif stripped.startswith("require ("):
                in_block = True
            elif in_block and stripped == ")":
                in_block = False
            elif in_block or stripped.startswith("require "):
                match = _GO_REQUIRE.match(stripped.removeprefix("require "))
                if match:
                    manifest.add_dependency(match.group(1), match.group(2), DependencyScope.RUNTIME, path)
        manifest.add_command(CommandPurpose.INSTALL, "go mod download", path)
        manifest.add_command(CommandPurpose.BUILD, "go build ./...", path)
        manifest.add_command(CommandPurpose.TEST, "go test ./...", path)
        return manifest


class CargoEcosystem(Ecosystem):
    name = "rust"
    manifest_files = ("Cargo.toml",)

    def parse(self, unit: str, files: Sequence[str], reader: FileReader) -> Manifest | None:
        found = self.in_unit(unit, files, "Cargo.toml")
        if not found:
            return None
        path = found[0]
        data = reader.data(path)
        cargo: dict[str, Any] = data if isinstance(data, dict) else {}
        declared = cargo.get("package")
        package: dict[str, Any] = declared if isinstance(declared, dict) else {}
        manifest = Manifest(
            ecosystem=self.name, unit=unit, files=[path], name=package.get("name"), package_manager="cargo"
        )
        for key, scope in (
            ("dependencies", DependencyScope.RUNTIME),
            ("dev-dependencies", DependencyScope.DEVELOPMENT),
        ):
            section = cargo.get(key)
            for name, spec in (section if isinstance(section, dict) else {}).items():
                version = (
                    spec if isinstance(spec, str) else spec.get("version") if isinstance(spec, dict) else None
                )
                manifest.add_dependency(name, version, scope, path)
        workspace = cargo.get("workspace")
        if isinstance(workspace, dict) and isinstance(workspace.get("members"), list):
            manifest.workspaces = sorted(str(m) for m in workspace["members"])
            manifest.workspace_tool = "Cargo workspaces"
        manifest.library = join(unit, "src/lib.rs") in files
        manifest.add_command(CommandPurpose.BUILD, "cargo build", path)
        manifest.add_command(CommandPurpose.TEST, "cargo test", path)
        if join(unit, "src/main.rs") in files:
            manifest.add_command(CommandPurpose.RUN, "cargo run", path)
        return manifest


class BundlerEcosystem(Ecosystem):
    name = "ruby"
    manifest_files = ("Gemfile",)

    def parse(self, unit: str, files: Sequence[str], reader: FileReader) -> Manifest | None:
        found = self.in_unit(unit, files, "Gemfile")
        if not found:
            return None
        path = found[0]
        manifest = Manifest(ecosystem=self.name, unit=unit, files=[path], package_manager="bundler")
        group_depth = 0
        for line in (reader.text(path) or "").splitlines():
            if _GROUP.match(line):
                group_depth += 1
            elif line.strip() == "end" and group_depth:
                group_depth -= 1
            elif match := _GEM.match(line):
                scope = DependencyScope.DEVELOPMENT if group_depth else DependencyScope.RUNTIME
                manifest.add_dependency(match.group(1), match.group(2), scope, path)
        manifest.add_command(CommandPurpose.INSTALL, "bundle install", path)
        return manifest


class MavenEcosystem(Ecosystem):
    name = "maven"
    manifest_files = ("pom.xml",)

    def parse(self, unit: str, files: Sequence[str], reader: FileReader) -> Manifest | None:
        found = self.in_unit(unit, files, "pom.xml")
        if not found:
            return None
        manifest = Manifest(ecosystem=self.name, unit=unit, files=found, package_manager="maven")
        wrapper = "./mvnw" if join(unit, "mvnw") in files else "mvn"
        manifest.add_command(CommandPurpose.INSTALL, f"{wrapper} install", found[0])
        manifest.add_command(CommandPurpose.TEST, f"{wrapper} test", found[0])
        return manifest


class GradleEcosystem(Ecosystem):
    name = "gradle"
    manifest_files = ("build.gradle", "build.gradle.kts")

    def parse(self, unit: str, files: Sequence[str], reader: FileReader) -> Manifest | None:
        found = self.in_unit(unit, files, *self.manifest_files)
        if not found:
            return None
        manifest = Manifest(ecosystem=self.name, unit=unit, files=found, package_manager="gradle")
        wrapper = "./gradlew" if join(unit, "gradlew") in files else "gradle"
        manifest.add_command(CommandPurpose.BUILD, f"{wrapper} build", found[0])
        manifest.add_command(CommandPurpose.TEST, f"{wrapper} test", found[0])
        return manifest
