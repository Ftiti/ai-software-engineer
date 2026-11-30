"""Workspace path helpers: pure string functions, no filesystem access.

Paths are relative to the workspace root, use ``/`` and ``.`` for the root (the form every
capability returns). Patterns follow :mod:`rules`: a bare name matches the file name at any depth,
a path is anchored at the base, ``**/`` matches at any depth.
"""

from fnmatch import fnmatchcase


def join(base: str, relative: str) -> str:
    """Workspace path of ``relative`` inside ``base`` (``"."`` is the workspace root)."""
    relative = relative.strip("/")
    if base in ("", "."):
        return relative or "."
    return f"{base}/{relative}" if relative not in ("", ".") else base


def parent(path: str) -> str | None:
    """``"a/b"`` -> ``"a"``, ``"a"`` -> ``"."``, ``"."`` -> None."""
    if path in ("", "."):
        return None
    return path.rsplit("/", 1)[0] if "/" in path else "."


def basename(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def relative_to(path: str, base: str) -> str:
    """``relative_to("a/b/c", "a")`` -> ``"b/c"``; paths are workspace-relative."""
    if base == ".":
        return path
    return "." if path == base else path[len(base) + 1 :]


def is_under(path: str, folder: str) -> bool:
    return folder == "." or path == folder or path.startswith(f"{folder}/")


def matches(relative: str, pattern: str) -> bool:
    """Pattern semantics of :mod:`rules`: a bare name matches the file name at any depth, a path
    is anchored at the base, ``**/`` matches at any depth."""
    if "/" not in pattern:
        return fnmatchcase(basename(relative), pattern)
    if pattern.startswith("**/"):
        rest = pattern[3:]
        return fnmatchcase(relative, rest) or fnmatchcase(relative, f"*/{rest}")
    return fnmatchcase(relative, pattern)


def normalize(path: str) -> str:
    """Collapse ``.`` and ``..`` in a workspace path (no filesystem access)."""
    parts: list[str] = []
    for part in path.split("/"):
        if part in ("", "."):
            continue
        if part == ".." and parts:
            parts.pop()
        elif part != "..":
            parts.append(part)
    return "/".join(parts) or "."


class IgnoreRules:
    """The project's own ignore list (``.gitignore`` syntax, simplified).

    Supported: comments, blank lines, ``!`` negation, trailing ``/`` (folders only), anchored
    patterns (containing ``/``) and wildcards. The last matching rule wins, as in Git. Only the
    file at the project root is used; nested ignore files are not read.
    """

    def __init__(self, text: str = "") -> None:
        self._rules: list[tuple[str, bool, bool, bool]] = []  # pattern, negated, folder only, anchored
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            negated = line.startswith("!")
            line = line.removeprefix("!")
            folder_only = line.endswith("/")
            line = line.rstrip("/")
            anchored = "/" in line  # a leading or inner "/" ties the pattern to the root
            line = line.lstrip("/")
            if line:
                self._rules.append((line, negated, folder_only, anchored))

    def __bool__(self) -> bool:
        return bool(self._rules)

    def ignores(self, relative: str, *, is_dir: bool) -> bool:
        """Whether ``relative`` (relative to the project root) is ignored."""
        ignored = False
        for pattern, negated, folder_only, anchored in self._rules:
            if folder_only and not is_dir:
                continue
            target = relative if anchored else basename(relative)
            if fnmatchcase(target, pattern):
                ignored = not negated
        return ignored
