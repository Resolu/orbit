"""Native ``file.*`` tools (prompt 06-02, arch. 14 §6, arch. 17 §4, DEC-V17).

Read, write, rename and list — **sandboxed** on the Orbit ``data/``
directory plus the explicitly allowed directories
(:class:`~orbit.core.tools.native.sandbox.FileSandbox`). Every operation:

- resolves the caller path through the sandbox first (traversal ``..``,
  absolute paths outside the roots and escaping symlinks are refused with
  a typed ``ValidationFailed``, journaled Core-side);
- is ``effectful`` and **audited**: even a read touches the user's data,
  and every invocation lands in the append-only AuditLog (arch. 12 §7);
- states its honest limit in the description: the sandbox confines the
  **tool paths**, not the rights of the Orbit process (ARCH-007).

v1 boundaries, stated in the descriptions and the report: text-only
content (UTF-8; no binary mode), no ``delete`` operation (outside the
tranching of OQ-09), reads capped at 1 MiB and listings capped at
10 000 entries.
"""

from __future__ import annotations

import contextlib
import fnmatch
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from orbit.core.tools.native.sandbox import FileSandbox, FileSandboxError
from orbit.core.tools.native.spec import NativeTool, NativeToolHandler
from orbit.sdk.errors import ValidationFailed
from orbit.sdk.tools import ToolDefinition

__all__ = ["MAX_LIST_ENTRIES", "MAX_READ_BYTES", "build_file_tools"]

#: Bounded single-read size (bytes).
MAX_READ_BYTES = 1_048_576

#: Bounded listing length (entries).
MAX_LIST_ENTRIES = 10_000

_MAX_PATH_ARGUMENT = 1024
_MAX_CONTENT_BYTES = 1_048_576
_MAX_ENCODING_NAME = 32

_SANDBOX_NOTE = (
    "Paths are confined to the Orbit data directory and the explicitly allowed "
    "directories; the sandbox confines the tool paths, not the rights of the "
    "Orbit process (ARCH-007)."
)

_PATH_PROPERTY = {"type": "string", "minLength": 1, "maxLength": _MAX_PATH_ARGUMENT}


def _resolve(sandbox: FileSandbox, raw: object) -> Path:
    """Sandbox-resolve one path, translating the refusal into the canonical
    ``ValidationFailed`` (the journalising happens in the sandbox)."""
    try:
        return sandbox.resolve(raw)
    except FileSandboxError as error:
        raise ValidationFailed(str(error)) from error


def _file_read(sandbox: FileSandbox) -> NativeToolHandler:
    def handler(args: Mapping[str, Any]) -> dict[str, Any]:
        path = _resolve(sandbox, args["path"])
        encoding = str(args.get("encoding", "utf-8"))
        if len(encoding) > _MAX_ENCODING_NAME:
            raise ValidationFailed("The encoding argument is too long")
        if path.is_dir():
            raise ValidationFailed(f"The path {args['path']!r} is a directory, not a file")
        try:
            with path.open("rb") as stream:
                raw = stream.read(MAX_READ_BYTES + 1)
        except FileNotFoundError as error:
            raise ValidationFailed(f"The file {args['path']!r} does not exist") from error
        except IsADirectoryError as error:  # pragma: no cover - raced with the check
            raise ValidationFailed(f"The path {args['path']!r} is a directory") from error
        except OSError as error:
            raise ValidationFailed(f"The file {args['path']!r} cannot be read") from error
        try:
            content = raw[:MAX_READ_BYTES].decode(encoding, errors="replace")
        except LookupError as error:
            raise ValidationFailed(f"Unknown encoding {encoding!r}") from error
        return {
            "content": content,
            "size": len(raw[:MAX_READ_BYTES]),
            "truncated": len(raw) > MAX_READ_BYTES,
        }

    return handler


def _file_write(sandbox: FileSandbox) -> NativeToolHandler:
    def handler(args: Mapping[str, Any]) -> dict[str, Any]:
        path = _resolve(sandbox, args["path"])
        content = args["content"]
        if not isinstance(content, str):
            raise ValidationFailed("The content argument must be a string (text-only in v1)")
        append = bool(args.get("append", False))
        create_dirs = bool(args.get("create_dirs", False))
        parent = path.parent
        if create_dirs and not parent.exists():
            try:
                parent.mkdir(parents=True, exist_ok=True)
            except OSError as error:
                raise ValidationFailed("The parent directory cannot be created") from error
        if not parent.is_dir():
            raise ValidationFailed("The parent directory does not exist (pass create_dirs)")
        data = content.encode("utf-8")
        if len(data) > _MAX_CONTENT_BYTES:
            raise ValidationFailed(
                f"The content exceeds the {_MAX_CONTENT_BYTES}-byte limit of file.write"
            )
        try:
            if append:
                with path.open("a", encoding="utf-8", newline="") as stream:
                    stream.write(content)
            else:
                # Atomic replace: a failed or concurrent write never leaves
                # a truncated file behind (same pattern as the Core
                # configuration writer, prompt 04-11).
                descriptor, temporary = tempfile.mkstemp(
                    dir=parent, prefix=".orbit-write-", suffix=".tmp"
                )
                try:
                    with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as stream:
                        stream.write(content)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.replace(temporary, path)
                except OSError:
                    with contextlib.suppress(OSError):
                        os.unlink(temporary)
                    raise
        except OSError as error:
            raise ValidationFailed(f"The file {args['path']!r} cannot be written") from error
        return {"size": len(data)}

    return handler


def _file_rename(sandbox: FileSandbox) -> NativeToolHandler:
    def handler(args: Mapping[str, Any]) -> dict[str, Any]:
        source = _resolve(sandbox, args["path"])
        target = _resolve(sandbox, args["new_path"])
        if not source.exists():
            raise ValidationFailed(f"The source {args['path']!r} does not exist")
        if target.exists():
            # A silent overwrite is never acceptable for an explicit rename.
            raise ValidationFailed(f"The destination {args['new_path']!r} already exists")
        if not target.parent.is_dir():
            raise ValidationFailed("The destination parent directory does not exist")
        try:
            os.rename(source, target)
        except OSError as error:
            raise ValidationFailed(f"The rename of {args['path']!r} failed") from error
        return {}

    return handler


def _file_list(sandbox: FileSandbox) -> NativeToolHandler:
    def handler(args: Mapping[str, Any]) -> dict[str, Any]:
        raw_path = str(args.get("path", "") or "")
        # No path argument: the primary root (the Orbit data directory)
        # itself — the sandbox's anchor, by construction.
        directory = _resolve(sandbox, raw_path) if raw_path else sandbox.primary_root
        pattern = str(args.get("pattern", "*"))
        if not directory.is_dir():
            raise ValidationFailed(f"The path {raw_path!r} is not a directory")
        entries: list[dict[str, Any]] = []
        truncated = False
        try:
            children = sorted(directory.iterdir(), key=lambda child: child.name)
        except OSError as error:
            raise ValidationFailed(f"The directory {raw_path!r} cannot be listed") from error
        for child in children:
            if not fnmatch.fnmatchcase(child.name, pattern):
                continue
            if len(entries) >= MAX_LIST_ENTRIES:
                truncated = True
                break
            try:
                if child.is_dir():
                    kind, size = "directory", 0
                elif child.is_file():
                    kind, size = "file", child.stat().st_size
                else:
                    kind, size = "other", 0
            except OSError:
                kind, size = "other", 0
            entries.append({"name": child.name, "kind": kind, "size": size})
        return {"entries": entries, "truncated": truncated}

    return handler


def build_file_tools(sandbox: FileSandbox) -> list[NativeTool]:
    """The native sandboxed file tools of the virtual provider ``core``."""
    read = ToolDefinition(
        name="file.read",
        version="1.0.0",
        description=(
            "Reads one text file (UTF-8 by default, capped at 1 MiB). "
            + _SANDBOX_NOTE
            + " Effectful and audited: it reads user data."
        ),
        input_schema={
            "type": "object",
            "required": ["path"],
            "properties": {
                "path": _PATH_PROPERTY,
                "encoding": {"type": "string", "maxLength": _MAX_ENCODING_NAME},
            },
            "additionalProperties": False,
        },
        output_schema={
            "type": "object",
            "required": ["content", "size", "truncated"],
            "properties": {
                "content": {"type": "string"},
                "size": {"type": "integer"},
                "truncated": {"type": "boolean"},
            },
        },
        idempotent=True,
        risk="effectful",
        audited=True,
        timeout_default=10.0,
    )
    write = ToolDefinition(
        name="file.write",
        version="1.0.0",
        description=(
            "Writes one text file (UTF-8, capped at 1 MiB, atomic replace; "
            "optional append and parent creation). " + _SANDBOX_NOTE + " Effectful and audited."
        ),
        input_schema={
            "type": "object",
            "required": ["path", "content"],
            "properties": {
                "path": _PATH_PROPERTY,
                "content": {"type": "string", "maxLength": _MAX_CONTENT_BYTES},
                "create_dirs": {"type": "boolean"},
                "append": {"type": "boolean"},
            },
            "additionalProperties": False,
        },
        output_schema={
            "type": "object",
            "required": ["size"],
            "properties": {"size": {"type": "integer"}},
        },
        idempotent=False,
        risk="effectful",
        audited=True,
        timeout_default=10.0,
    )
    rename = ToolDefinition(
        name="file.rename",
        version="1.0.0",
        description=(
            "Renames or moves one file or directory inside the sandbox; an "
            "existing destination is refused, never silently overwritten. "
            + _SANDBOX_NOTE
            + " Effectful and audited."
        ),
        input_schema={
            "type": "object",
            "required": ["path", "new_path"],
            "properties": {"path": _PATH_PROPERTY, "new_path": _PATH_PROPERTY},
            "additionalProperties": False,
        },
        output_schema={"type": "object"},
        idempotent=False,
        risk="effectful",
        audited=True,
        timeout_default=10.0,
    )
    list_tool = ToolDefinition(
        name="file.list",
        version="1.0.0",
        description=(
            "Lists one sandbox directory (the Orbit data directory when no "
            "path is given; non-recursive, optional shell pattern, capped at "
            "10 000 entries). " + _SANDBOX_NOTE + " Effectful and audited."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string", "maxLength": _MAX_PATH_ARGUMENT},
                "pattern": {"type": "string", "maxLength": 256},
            },
            "additionalProperties": False,
        },
        output_schema={
            "type": "object",
            "required": ["entries", "truncated"],
            "properties": {
                "entries": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["name", "kind", "size"],
                        "properties": {
                            "name": {"type": "string"},
                            "kind": {"type": "string"},
                            "size": {"type": "integer"},
                        },
                    },
                },
                "truncated": {"type": "boolean"},
            },
        },
        idempotent=True,
        risk="effectful",
        audited=True,
        timeout_default=10.0,
    )
    return [
        NativeTool(read, _file_read(sandbox)),
        NativeTool(write, _file_write(sandbox)),
        NativeTool(rename, _file_rename(sandbox)),
        NativeTool(list_tool, _file_list(sandbox)),
    ]
