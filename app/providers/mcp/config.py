"""Reads MCP server files and the environment (the only OS access of the MCP layer).

``mcp_servers.json`` (project) and ``mcp.d/*.json`` (one server per file) are returned as raw JSON with a
fingerprint; validation and merging belong to the MCP layer's discovery.
"""

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class ConfigFileError(Exception):
    """A server file exists but cannot be read or is not valid JSON."""


@dataclass(frozen=True)
class ServerFile:
    path: str
    data: dict[str, Any]
    fingerprint: str


def read_server_file(path: Path) -> ServerFile | None:
    """The file's JSON object, or None when the file does not exist."""
    path = path.expanduser()
    if not path.is_file():
        return None
    try:
        raw = path.read_bytes()
        data = json.loads(raw)
    except (OSError, ValueError) as exc:
        raise ConfigFileError(f"{path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigFileError(f"{path}: a JSON object is expected")
    return ServerFile(str(path), data, hashlib.sha256(raw).hexdigest()[:16])


def read_server_dir(directory: Path) -> tuple[list[ServerFile], list[str]]:
    """Every ``*.json`` file of ``directory`` (sorted), and the errors of the unreadable ones."""
    directory = directory.expanduser()
    if not directory.is_dir():
        return [], []
    files: list[ServerFile] = []
    errors: list[str] = []
    for path in sorted(directory.glob("*.json")):
        try:
            if (found := read_server_file(path)) is not None:
                files.append(found)
        except ConfigFileError as exc:
            errors.append(str(exc))
    return files, errors


def environment_variable(name: str) -> str | None:
    """The value of an environment variable: ``${VAR}`` references and API keys of MCP servers."""
    return os.environ.get(name)
