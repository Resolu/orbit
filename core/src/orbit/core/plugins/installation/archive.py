"""Archive intake of the user-driven installation (prompt 04-06, SEC-005).

The installation pipeline of prompt 02-05 handles *folders*; the Core UI
(prompt 04-06, dialogue of UI 05 §2.3) is the **SEC-005 extension point**:
the user-driven installation of an archive (OQ-03/DEC-V21: raw folder +
``zip`` import). This module carries the archive mechanics only — no
decision, no registration:

- the manifest is read **before any extraction** (DEC-V21: the manifest is
  verified before extraction — a first check is possible from the archive
  bytes alone);
- extraction goes to a **staging directory** with strict member checks
  (regular files only, no absolute paths, no ``..`` traversal, per-file and
  total size caps) — the plugins directory is never touched by a partial
  or hostile archive;
- the SHA-256 fingerprint of the archive bytes is computed for the
  AuditLog (DEC-V22: empreinte journalisée; provenance v1).

The callers (the installation pipeline, then the facade) run the full
validation and the RT-005 dependency report on the staging folder before
anything is registered.
"""

from __future__ import annotations

import hashlib
import io
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from orbit.core.manifest.model import PluginManifest
from orbit.core.manifest.parser import ManifestParseError, parse_manifest_text

__all__ = [
    "ArchiveError",
    "ArchiveInspection",
    "ArchiveTooLargeError",
    "ArchiveUnsafeMemberError",
    "InstallPreflightReport",
    "ManifestNotInArchiveError",
    "extract_archive_to_staging",
    "inspect_archive",
    "sha256_hex",
]

#: Hard cap of one uploaded archive (loopback-only administration surface;
#: a plugin archive is source code, 64 MiB is generous).
MAX_ARCHIVE_BYTES: Final[int] = 64 * 1024 * 1024

#: Hard cap of a single extracted member (defence in depth against zip bombs).
MAX_MEMBER_BYTES: Final[int] = 64 * 1024 * 1024

#: Hard cap of the extracted tree.
MAX_TOTAL_BYTES: Final[int] = 256 * 1024 * 1024

#: Hard cap of the member count (defence in depth).
MAX_MEMBERS: Final[int] = 20_000

MANIFEST_MEMBER: Final[str] = "orbit.plugin.yaml"


class ArchiveError(ValueError):
    """Base class of the archive intake errors (readable causes only)."""


class ArchiveTooLargeError(ArchiveError):
    """The archive (or one of its members) exceeds the documented caps."""


class ArchiveUnsafeMemberError(ArchiveError):
    """A member would escape the staging directory or is not a regular file."""


class ManifestNotInArchiveError(ArchiveError):
    """The archive holds no readable ``orbit.plugin.yaml`` (DEC-V21 first check)."""


@dataclass(frozen=True, slots=True)
class ArchiveInspection:
    """First check of an archive, read **without extraction** (DEC-V21).

    Attributes:
        manifest: The parsed manifest model.
        manifest_text: Raw manifest content (for the technical details block).
        sha256: HEX fingerprint of the archive bytes (DEC-V22).
        member_count: Number of members the archive declares.
    """

    manifest: PluginManifest
    manifest_text: str
    sha256: str
    member_count: int


@dataclass(frozen=True, slots=True)
class PackageInfo:
    """One declared pip package of the SEC-005 report (manifest §3)."""

    name: str
    version: str | None = None
    optional: bool = False


@dataclass(frozen=True, slots=True)
class InstallPreflightReport:
    """The SEC-005 report shown **before** acceptance (UI 05 §2.3, CUI-505).

    The UI must render this report and require an explicit acceptance
    before calling the installation; the recommended permissions are
    *suggestions* (DEC-V11) — checking them never authorises anything by
    itself (CUI-506).

    Attributes:
        plugin_id / name / version / description / author / license:
            Manifest identity block.
        execution_mode: ``in-process`` or ``subprocess`` (arch. 09).
        sha256: HEX fingerprint of the archive bytes (DEC-V22).
        packages: Declared pip packages (SEC-005: shown before acceptance).
        recommended_permissions: Manifest ``permissions.recommended``
            (suggestions, non-binding — DEC-V11/CUI-506).
        recommended_tools: Manifest ``recommends.tools``.
        tools: Names of the declared ``kind: tool`` capabilities (v1 has no
            ``dangerous`` flag in the manifest schema — the full list is
            shown instead, noted as a v1 limitation).
        capabilities: Declared capabilities as ``kind:name`` pairs.
        manifest_valid: Result of the five validation controls on the
            extracted staging folder.
        manifest_issues: Readable issues when the manifest is invalid.
        dependencies_ok / dependency_conflicts / packages_checked /
        dependency_warning: RT-005 report (in-process plugins; a
            ``subprocess`` plugin uses a dedicated venv — no shared-env
            conflict is possible, ``dependencies_ok`` is ``True``).
        blocking: ``True`` when the installation must be refused (invalid
            manifest or RT-005 conflict) — the UI renders the report as
            blocking and never offers a partial installation (CUI-505).
        blocked_reason: Readable blocking cause (empty when not blocking).
    """

    plugin_id: str
    name: str
    version: str
    description: str
    author: str | None
    license: str | None
    execution_mode: str
    sha256: str
    packages: tuple[PackageInfo, ...]
    recommended_permissions: tuple[str, ...]
    recommended_tools: tuple[str, ...]
    tools: tuple[str, ...]
    capabilities: tuple[str, ...]
    manifest_valid: bool
    manifest_issues: tuple[str, ...]
    dependencies_ok: bool
    dependency_conflicts: tuple[str, ...]
    packages_checked: tuple[str, ...]
    dependency_warning: str
    blocking: bool
    blocked_reason: str


def sha256_hex(data: bytes) -> str:
    """HEX SHA-256 fingerprint of the archive bytes (DEC-V22, AuditLog)."""
    return hashlib.sha256(data).hexdigest()


def _manifest_member_path(archive: zipfile.ZipFile) -> str:
    """Locate the ``orbit.plugin.yaml`` member (root or single top folder)."""
    names = archive.namelist()
    if MANIFEST_MEMBER in names:
        return MANIFEST_MEMBER
    tops = {name.split("/", 1)[0] for name in names if name.strip()}
    candidates = sorted(
        name for name in names if name.count("/") == 1 and name.endswith(f"/{MANIFEST_MEMBER}")
    )
    if len(tops) == 1 and len(candidates) == 1:
        return candidates[0]
    msg = (
        f"The archive holds no {MANIFEST_MEMBER} at its root (or under a single "
        "top-level folder): DEC-V21 requires a verifiable manifest before extraction."
    )
    raise ManifestNotInArchiveError(msg)


def inspect_archive(data: bytes) -> ArchiveInspection:
    """Read the manifest of an archive **before any extraction** (DEC-V21).

    Raises:
        ArchiveTooLargeError: The archive exceeds :data:`MAX_ARCHIVE_BYTES`.
        ArchiveError: The bytes are not a readable zip archive.
        ManifestNotInArchiveError: No manifest member (see above).
        ManifestParseError: The manifest is not valid YAML / normalisable.
    """
    if len(data) > MAX_ARCHIVE_BYTES:
        msg = f"The archive exceeds the {MAX_ARCHIVE_BYTES} byte cap (SEC-005)."
        raise ArchiveTooLargeError(msg)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            member = _manifest_member_path(archive)
            manifest_text = archive.read(member).decode("utf-8")
            member_count = len(archive.namelist())
    except ManifestNotInArchiveError:
        raise
    except (zipfile.BadZipFile, UnicodeDecodeError) as error:
        msg = f"The archive is not a readable plugin archive: {error}"
        raise ArchiveError(msg) from error
    parsed: Any = parse_manifest_text(manifest_text)
    if not isinstance(parsed, dict):
        msg = "The manifest of the archive is empty or not a mapping."
        raise ManifestParseError(msg)
    return ArchiveInspection(
        manifest=PluginManifest.from_dict(parsed),
        manifest_text=manifest_text,
        sha256=sha256_hex(data),
        member_count=member_count,
    )


def _safe_dir(staging: Path, member_name: str) -> Path:
    """Resolve a directory member inside ``staging``, refusing every escape."""
    relative = Path(member_name.rstrip("/"))
    if relative.is_absolute() or ".." in relative.parts or not relative.parts:
        msg = f"Unsafe archive member {member_name!r}: path traversal refused (SEC-005)."
        raise ArchiveUnsafeMemberError(msg)
    target = staging / relative
    if staging.resolve() not in target.resolve().parents and target.resolve() != staging.resolve():
        msg = f"Unsafe archive member {member_name!r}: it escapes the staging area."
        raise ArchiveUnsafeMemberError(msg)
    return target


def _safe_target(staging: Path, member_name: str) -> Path:
    """Resolve a member inside ``staging``, refusing every escape (SEC-005)."""
    if member_name.endswith("/"):  # directory entry
        raise ArchiveUnsafeMemberError(f"Unexpected directory member {member_name!r}.")
    relative = Path(member_name)
    if relative.is_absolute() or ".." in relative.parts or not relative.parts:
        msg = f"Unsafe archive member {member_name!r}: path traversal refused (SEC-005)."
        raise ArchiveUnsafeMemberError(msg)
    target = staging / relative
    if staging.resolve() not in target.resolve().parents:
        msg = f"Unsafe archive member {member_name!r}: it escapes the staging area."
        raise ArchiveUnsafeMemberError(msg)
    return target


def extract_archive_to_staging(data: bytes, staging: Path) -> Path:
    """Extract an archive into ``staging`` (never the plugins directory).

    Every member is checked (regular files only, no traversal, caps) and
    the extraction is **all-or-nothing**: any refused member aborts the
    whole extraction and the staging directory is cleaned (RT-005 spirit:
    never a partial installation).

    Returns:
        The plugin folder inside ``staging`` (the directory holding
        ``orbit.plugin.yaml``).

    Raises:
        ArchiveTooLargeError / ArchiveUnsafeMemberError: A cap or a member
            check failed — nothing is kept.
    """
    staging.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_MEMBERS:
                msg = f"The archive holds {len(infos)} members (cap: {MAX_MEMBERS})."
                raise ArchiveTooLargeError(msg)
            total = 0
            roots: set[str] = set()
            for info in infos:
                if info.filename.endswith("/"):  # plain directory entry
                    target_dir = _safe_dir(staging, info.filename)
                    target_dir.mkdir(parents=True, exist_ok=True)
                    continue
                target = _safe_target(staging, info.filename)
                payload = archive.read(info)
                total += len(payload)
                if len(payload) > MAX_MEMBER_BYTES or total > MAX_TOTAL_BYTES:
                    msg = f"Archive member {info.filename!r} exceeds the size caps (SEC-005)."
                    raise ArchiveTooLargeError(msg)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(payload)
                roots.add(target.relative_to(staging).parts[0])
            folder = staging / sorted(roots)[0] if _single_root(staging) else staging
            if not (folder / MANIFEST_MEMBER).is_file():
                msg = f"The extracted tree holds no {MANIFEST_MEMBER} (DEC-V21)."
                raise ManifestNotInArchiveError(msg)
            return folder
    except Exception:
        _cleanup(staging)
        raise


def _single_root(staging: Path) -> bool:
    entries = [entry for entry in staging.iterdir() if entry.name != ""] if staging.is_dir() else []
    return len(entries) == 1 and entries[0].is_dir()


def _cleanup(staging: Path) -> None:
    """Best-effort removal of a failed staging extraction."""
    import shutil

    shutil.rmtree(staging, ignore_errors=True)
