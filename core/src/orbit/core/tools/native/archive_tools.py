"""Native ``archive.create`` / ``archive.extract`` tools (prompt 06-02,
arch. 14 §6, DEC-V27).

Zip and tar handling, **inside the file sandbox** (DEC-V17: creation reads
a sandboxed directory, extraction writes into one — extraction is a
write and receives the same escape controls, arch. 17 §4). Both tools are
``effectful`` and audited.

Extraction hardening (the prompt makes the path-traversal case a
mandatory failure test):

- **zip** — every member name is checked **before** extraction: absolute
  paths, ``..`` traversal and Windows drive forms are refused; symlink
  and hardlink members are refused outright (a zip link can point
  anywhere, and the sandbox check happens at *use* time — refusing the
  member removes the window entirely). Extraction then streams member by
  member into the sandbox-resolved target;
- **tar** — the same pre-scan (names, link members, device/special
  members), then extraction runs with the stdlib ``filter="data"``
  (PEP 706) as defence in depth: the data filter independently rejects
  absolute paths, ``..`` traversal, links pointing outside and special
  files;
- **bounds** — at most 10 000 members and 256 MiB of total uncompressed
  content per archive (a compressed bomb cannot fill the disk through a
  single call; the totals are counted **before** extraction).
"""

from __future__ import annotations

import contextlib
import os
import stat
import tarfile
import zipfile
from collections.abc import Mapping
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from orbit.core.tools.native.sandbox import FileSandbox, FileSandboxError
from orbit.core.tools.native.spec import NativeTool, NativeToolHandler
from orbit.sdk.errors import ValidationFailed
from orbit.sdk.tools import ToolDefinition

__all__ = [
    "MAX_ARCHIVE_ENTRIES",
    "MAX_ARCHIVE_TOTAL_BYTES",
    "build_archive_tools",
]

#: Bounds of one archive handled in a single call.
MAX_ARCHIVE_ENTRIES = 10_000
MAX_ARCHIVE_TOTAL_BYTES = 256 * 1024 * 1024
#: Per-member streamed bound — catches a zip whose central directory lies
#: about the uncompressed size (the totals pre-scan reads declared sizes).
MAX_ARCHIVE_MEMBER_BYTES = 64 * 1024 * 1024

_MAX_PATH_ARGUMENT = 1024
_READ_CHUNK = 1024 * 1024

_SANDBOX_NOTE = (
    "Paths are confined to the Orbit data directory and the explicitly allowed "
    "directories; the sandbox confines the tool paths, not the rights of the "
    "Orbit process (ARCH-007)."
)

_PATH_PROPERTY = {"type": "string", "minLength": 1, "maxLength": _MAX_PATH_ARGUMENT}


def _resolve(sandbox: FileSandbox, raw: object) -> Path:
    try:
        return sandbox.resolve(raw)
    except FileSandboxError as error:
        raise ValidationFailed(str(error)) from error


def _check_member_name(name: str) -> PurePosixPath:
    """Lexically validate one archive member name (zip-slip guard).

    Refuses absolute paths (POSIX and Windows forms) and ``..`` segments;
    backslashes are normalised to separators first so a Windows-built
    archive cannot smuggle a traversal through.
    """
    if "\x00" in name:
        raise ValidationFailed(f"The archive member {name!r} contains a NUL byte")
    if (
        PurePosixPath(name).is_absolute()
        or PureWindowsPath(name).is_absolute()
        or _windows_drive(name)
    ):
        raise ValidationFailed(f"The archive member {name!r} is an absolute path")
    parts = PurePosixPath(name.replace("\\", "/")).parts
    if not parts:
        raise ValidationFailed(f"The archive member {name!r} has an empty path")
    if any(part == ".." for part in parts):
        raise ValidationFailed(f"The archive member {name!r} traverses upward (..) and is refused")
    return PurePosixPath(*parts)


def _windows_drive(name: str) -> bool:
    return len(name) >= 2 and name[1] == ":" and name[0].isalpha()


def _iter_source_files(source: Path) -> list[Path]:
    """Every regular file under ``source``, refusing symlinks.

    ``os.walk(followlinks=False)`` never descends into symlinked
    directories, and any symlink met along the way is refused: without
    this, a link inside the sandbox could pull outside content into the
    archive (arch. 17 §4).
    """
    files: list[Path] = []
    for root, dir_names, file_names in os.walk(source, followlinks=False):
        root_path = Path(root)
        for name in dir_names:
            if (root_path / name).is_symlink():
                raise ValidationFailed(
                    f"The source directory contains the symlink {name!r} and is refused"
                )
        for name in file_names:
            child = root_path / name
            if child.is_symlink():
                raise ValidationFailed(
                    f"The source directory contains the symlink {name!r} and is refused"
                )
            files.append(child)
    return files


def _create_zip(source: Path, target: Path) -> int:
    entries = 0
    try:
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for child in _iter_source_files(source):
                if entries >= MAX_ARCHIVE_ENTRIES:
                    raise ValidationFailed(
                        f"The directory exceeds the {MAX_ARCHIVE_ENTRIES}-entry limit"
                    )
                archive.write(child, child.relative_to(source).as_posix())
                entries += 1
    except Exception:
        # Never leave a partial archive behind on a refusal or failure.
        with contextlib.suppress(OSError):
            target.unlink(missing_ok=True)
        raise
    return entries


def _create_tar(source: Path, target: Path) -> int:
    entries = 0
    try:
        with tarfile.open(target, "w") as archive:
            for child in _iter_source_files(source):
                if entries >= MAX_ARCHIVE_ENTRIES:
                    raise ValidationFailed(
                        f"The directory exceeds the {MAX_ARCHIVE_ENTRIES}-entry limit"
                    )
                archive.add(child, arcname=child.relative_to(source).as_posix())
                entries += 1
    except Exception:
        with contextlib.suppress(OSError):
            target.unlink(missing_ok=True)
        raise
    return entries


def _extract_zip(archive_path: Path, target_dir: Path) -> int:
    """Extract one zip with per-member validation, refusing links and
    escapes **before** writing anything."""
    try:
        with zipfile.ZipFile(archive_path) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ARCHIVE_ENTRIES:
                raise ValidationFailed(
                    f"The archive exceeds the {MAX_ARCHIVE_ENTRIES}-member limit"
                )
            total = 0
            for info in infos:
                mode = info.external_attr >> 16
                file_type = mode & 0o170000
                if file_type not in (0, stat.S_IFREG, stat.S_IFDIR):
                    # Unix type bits are declared and it is neither a plain
                    # file nor a directory: link, device, socket — refused.
                    # (``file_type == 0``: an entry created without unix
                    # attributes, e.g. by ``writestr`` — a plain file.)
                    raise ValidationFailed(
                        f"The archive member {info.filename!r} is a link or special "
                        "file and is refused by the extraction policy"
                    )
                total += info.file_size
                if total > MAX_ARCHIVE_TOTAL_BYTES:
                    raise ValidationFailed(
                        f"The archive exceeds the {MAX_ARCHIVE_TOTAL_BYTES}-byte "
                        "total content limit"
                    )
                _check_member_name(info.filename)
            extracted = 0
            for info in infos:
                destination = target_dir.joinpath(*_check_member_name(info.filename).parts)
                if info.is_dir():
                    destination.mkdir(parents=True, exist_ok=True)
                    continue
                destination.parent.mkdir(parents=True, exist_ok=True)
                written = 0
                with archive.open(info) as member, destination.open("wb") as out:
                    while chunk := member.read(_READ_CHUNK):
                        written += len(chunk)
                        if written > MAX_ARCHIVE_MEMBER_BYTES:
                            raise ValidationFailed(
                                f"The archive member {info.filename!r} exceeds the "
                                f"{MAX_ARCHIVE_MEMBER_BYTES}-byte limit"
                            )
                        out.write(chunk)
                extracted += 1
            return extracted
    except zipfile.BadZipFile as error:
        raise ValidationFailed("The archive file is not a valid zip") from error
    except OSError as error:
        raise ValidationFailed("The archive cannot be extracted") from error


def _tar_member_violation(name: str, reason: str) -> ValidationFailed:
    return ValidationFailed(
        f"The tar member {name!r} is refused by the extraction policy ({reason})"
    )


def _extract_tar(archive_path: Path, target_dir: Path) -> int:
    """Extract one tar: pre-scan (links, special members, escapes, totals)
    then ``extractall`` with the stdlib data filter as defence in depth."""
    try:
        with tarfile.open(archive_path) as archive:
            members = archive.getmembers()
            if len(members) > MAX_ARCHIVE_ENTRIES:
                raise ValidationFailed(
                    f"The archive exceeds the {MAX_ARCHIVE_ENTRIES}-member limit"
                )
            total = 0
            for member in members:
                if member.issym() or member.islnk():
                    raise _tar_member_violation(member.name, "link member")
                if member.isdev():
                    raise _tar_member_violation(member.name, "special file member")
                _check_member_name(member.name)
                total += member.size
                if total > MAX_ARCHIVE_TOTAL_BYTES:
                    raise ValidationFailed(
                        f"The archive exceeds the {MAX_ARCHIVE_TOTAL_BYTES}-byte "
                        "total content limit"
                    )
            # Defence in depth: even if a pre-scan check were ever relaxed,
            # the PEP 706 "data" filter still refuses escapes, links out of
            # the destination and special files at extraction time.
            archive.extractall(target_dir, filter="data")
            return len(members)
    except tarfile.ReadError as error:
        raise ValidationFailed("The archive file is not a valid tar") from error
    except tarfile.FilterError as error:  # pragma: no cover - defence in depth
        raise ValidationFailed(
            "The archive contains a member refused by the extraction policy"
        ) from error
    except OSError as error:
        raise ValidationFailed("The archive cannot be extracted") from error


def _archive_create(sandbox: FileSandbox) -> NativeToolHandler:
    def handler(args: Mapping[str, Any]) -> dict[str, Any]:
        source = _resolve(sandbox, args["source_dir"])
        target = _resolve(sandbox, args["target"])
        if not source.is_dir():
            raise ValidationFailed(f"The source_dir {args['source_dir']!r} is not a directory")
        if target.exists():
            raise ValidationFailed(f"The target {args['target']!r} already exists")
        if target.parent != target and not target.parent.is_dir():
            raise ValidationFailed("The target parent directory does not exist")
        fmt = str(args["format"])
        try:
            entries = _create_zip(source, target) if fmt == "zip" else _create_tar(source, target)
        except OSError as error:
            raise ValidationFailed(f"The archive cannot be created: {error}") from error
        return {"entries": entries, "size": target.stat().st_size}

    return handler


def _archive_extract(sandbox: FileSandbox) -> NativeToolHandler:
    def handler(args: Mapping[str, Any]) -> dict[str, Any]:
        archive_path = _resolve(sandbox, args["archive"])
        target_dir = _resolve(sandbox, args["target_dir"])
        if not archive_path.is_file():
            raise ValidationFailed(f"The archive {args['archive']!r} does not exist")
        target_dir.mkdir(parents=True, exist_ok=True)
        fmt = str(args["format"])
        extracted = (
            _extract_zip(archive_path, target_dir)
            if fmt == "zip"
            else _extract_tar(archive_path, target_dir)
        )
        return {"entries": extracted}

    return handler


def build_archive_tools(sandbox: FileSandbox) -> list[NativeTool]:
    """The native compression tools of the virtual provider ``core``."""
    create = ToolDefinition(
        name="archive.create",
        version="1.0.0",
        description=(
            "Creates a zip (deflated) or tar archive of one sandbox directory "
            "(at most 10 000 files). " + _SANDBOX_NOTE + " Effectful and audited."
        ),
        input_schema={
            "type": "object",
            "required": ["source_dir", "target", "format"],
            "properties": {
                "source_dir": _PATH_PROPERTY,
                "target": _PATH_PROPERTY,
                "format": {"enum": ["zip", "tar"]},
            },
            "additionalProperties": False,
        },
        output_schema={
            "type": "object",
            "required": ["entries", "size"],
            "properties": {
                "entries": {"type": "integer"},
                "size": {"type": "integer"},
            },
        },
        idempotent=False,
        risk="effectful",
        audited=True,
        timeout_default=60.0,
    )
    extract = ToolDefinition(
        name="archive.extract",
        version="1.0.0",
        description=(
            "Extracts a zip or tar archive into one sandbox directory. Path "
            "traversal (zip-slip), absolute members, links and special files are "
            "refused; at most 10 000 members and 256 MiB of total content. "
            + _SANDBOX_NOTE
            + " Effectful and audited."
        ),
        input_schema={
            "type": "object",
            "required": ["archive", "target_dir", "format"],
            "properties": {
                "archive": _PATH_PROPERTY,
                "target_dir": _PATH_PROPERTY,
                "format": {"enum": ["zip", "tar"]},
            },
            "additionalProperties": False,
        },
        output_schema={
            "type": "object",
            "required": ["entries"],
            "properties": {"entries": {"type": "integer"}},
        },
        idempotent=False,
        risk="effectful",
        audited=True,
        timeout_default=60.0,
    )
    return [
        NativeTool(create, _archive_create(sandbox)),
        NativeTool(extract, _archive_extract(sandbox)),
    ]
