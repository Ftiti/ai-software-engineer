"""Discovery of MCP servers: nothing is written in the code.

Sources, by increasing precedence when two declare the same name:

* :class:`PlatformServersSource`: the platform's own servers, found by scanning ``app/mcp/servers``
  (each package declares a ``DEFINITION``). They are *exposed* (for external clients), never connected;
* :class:`ConfigFileSource`: the project file (``MCP_CONFIG_PATH``, ``mcpServers`` format);
* :class:`DirectorySource`: a personal folder (``MCP_CONFIG_DIR``), one server per file;
* servers added by code (:meth:`MCPManager.add_server`) override all of them.

Files are read by the provider (``app/providers/mcp/config.py``); this module validates and merges.
"""

import asyncio
import hashlib
import importlib
import json
import pkgutil
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from pydantic import ValidationError

import app.mcp.transports  # noqa: F401 - registers the built-in transports
from app.mcp.authentication import AuthSpec
from app.mcp.exceptions import InvalidServerConfig, MCPError
from app.mcp.schemas import ORIGIN_PRECEDENCE, PlatformServer, ServerOrigin, ServerSpec, normalise_name
from app.mcp.transport import parse_transport, transport_keys
from app.mcp.transports.stdio import StdioTransport
from app.providers.mcp import ConfigFileError, ServerFile, read_server_dir, read_server_file

# key in the file -> ServerSpec field
OPTION_KEYS = {
    "enabled": "enabled",
    "minVersion": "min_version",
    "timeout": "request_timeout",
    "connectTimeout": "connect_timeout",
    "maxAttempts": "max_attempts",
    "trustReadOnlyHints": "trust_read_only_hints",
    "capability": "capability",
    "maxTools": "max_tools",
    "tags": "tags",
}
IGNORED_KEYS = {"description", "disabled", "alwaysAllow", "autoApprove"}  # used by other MCP clients


@dataclass
class Discovered:
    specs: list[ServerSpec] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class DiscoverySource(Protocol):
    name: str

    async def discover(self) -> Discovered: ...


def spec_from_entry(
    name: str, entry: Mapping[str, Any], *, origin: ServerOrigin, source: str
) -> tuple[ServerSpec, list[str]]:
    """A server specification from one ``mcpServers`` entry, and warnings for keys it ignores."""
    if not isinstance(entry, Mapping):
        raise InvalidServerConfig(f"Server {name!r} must be a JSON object")
    clean = normalise_name(name, 40)
    warnings = [f"Server name {name!r} was normalised to {clean!r}"] if clean != name else []
    unknown = set(entry) - transport_keys() - set(OPTION_KEYS) - {"auth"} - IGNORED_KEYS
    if unknown:
        warnings.append(f"Server {clean!r}: unknown keys ignored: {sorted(unknown)}")
    options = {field_: entry[key] for key, field_ in OPTION_KEYS.items() if key in entry}
    if entry.get("disabled") is True:
        options["enabled"] = False
    try:
        auth = AuthSpec.model_validate(entry.get("auth") or {})
        spec = ServerSpec(
            name=clean,
            origin=origin,
            source=source,
            transport=parse_transport(entry),
            auth=auth,
            fingerprint=hashlib.sha256(json.dumps(entry, sort_keys=True).encode()).hexdigest()[:16],
            **options,
        )
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(map(str, e['loc'])) or name}: {e['msg']}" for e in exc.errors())
        raise InvalidServerConfig(f"Server {clean!r}: {problems}") from exc
    return spec, warnings


def _specs_of(file: ServerFile, origin: ServerOrigin, single_name: str | None) -> Discovered:
    found = Discovered()
    servers = file.data.get("mcpServers")
    entries = servers if isinstance(servers, Mapping) else {single_name: file.data} if single_name else {}
    for name, entry in entries.items():
        try:
            spec, warnings = spec_from_entry(str(name), entry, origin=origin, source=file.path)
        except MCPError as exc:
            found.warnings.append(f"{file.path}: {exc}")
            continue
        found.specs.append(spec)
        found.warnings += warnings
    return found


class ConfigFileSource:
    name = "file"

    def __init__(self, path: Path, read: Callable[[Path], ServerFile | None] = read_server_file) -> None:
        self._path = path
        self._read = read

    async def discover(self) -> Discovered:
        try:
            file = await asyncio.to_thread(self._read, self._path)
        except ConfigFileError as exc:
            return Discovered(warnings=[str(exc)])
        return Discovered() if file is None else _specs_of(file, ServerOrigin.CONFIG_FILE, None)


class DirectorySource:
    name = "folder"

    def __init__(
        self,
        directory: Path,
        read: Callable[[Path], tuple[list[ServerFile], list[str]]] = read_server_dir,
    ) -> None:
        self._directory = directory
        self._read = read

    async def discover(self) -> Discovered:
        files, errors = await asyncio.to_thread(self._read, self._directory)
        found = Discovered(warnings=list(errors))
        for file in files:
            part = _specs_of(file, ServerOrigin.CONFIG_DIR, Path(file.path).stem)
            found.specs += part.specs
            found.warnings += part.warnings
        return found


class PlatformServersSource:
    """The platform's servers: every package of ``package`` that declares a ``DEFINITION``."""

    name = "platform"

    def __init__(self, package: str = "app.mcp.servers", python: str = sys.executable) -> None:
        self._package = package
        self._python = python

    async def discover(self) -> Discovered:
        found = Discovered()
        root = importlib.import_module(self._package)
        for module in pkgutil.iter_modules(root.__path__):
            if not module.ispkg:
                continue
            path = f"{self._package}.{module.name}"
            definition = getattr(importlib.import_module(path), "DEFINITION", None)
            if not isinstance(definition, PlatformServer):
                continue
            found.specs.append(
                ServerSpec(
                    name=f"platform-{definition.name}",
                    origin=ServerOrigin.PLATFORM,
                    source=path,
                    transport=StdioTransport(command=self._python, args=["-m", path]),
                    capability=definition.capability,
                    role="exposed",
                    fingerprint=path,
                )
            )
        return found


async def discover_all(sources: Sequence[DiscoverySource]) -> tuple[dict[str, ServerSpec], list[str]]:
    """Every source at once, merged by name: the most specific origin wins; conflicts are reported."""
    results = await asyncio.gather(*(source.discover() for source in sources))
    merged: dict[str, ServerSpec] = {}
    warnings: list[str] = []
    for result in results:
        warnings += result.warnings
        for spec in result.specs:
            other = merged.get(spec.name)
            if other is None:
                merged[spec.name] = spec
                continue
            winner, loser = (
                (spec, other)
                if ORIGIN_PRECEDENCE[spec.origin] >= ORIGIN_PRECEDENCE[other.origin]
                else (other, spec)
            )
            merged[spec.name] = winner
            warnings.append(
                f"Server {spec.name!r} is declared twice: {winner.source} is used, {loser.source} is ignored"
            )
    return merged, warnings
