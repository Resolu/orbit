"""Folder-stability (anti-rebond) and install-marker bookkeeping (prompt 02-05,
arch. 08 §2.1/§4).

Two responsibilities of the installation pipeline:

- **Anti-rebond (INSTALL-002)**: a folder event is only processed once the
  folder has been *stable* — no content change observed for
  ``stability_seconds`` (default 2 s, configurable; the tests use much
  shorter values) — so a folder still being copied is never considered
  installed. :func:`wait_until_folder_stable` polls a lightweight snapshot of
  the folder (relative paths, sizes, mtimes); a vanished folder is stable
  immediately (its snapshot is constant).

- **Folder fingerprint and install marker (arch. 08 §4)**:
  :func:`folder_fingerprint` computes a SHA-256 over the folder *content*
  (relative paths + file contents), deliberately **excluding** ``.orbit/`` —
  the marker the Core itself writes must not feed back into the fingerprint
  (no self-triggered modification loops). The marker
  ``.orbit/install-state.json`` (INSTALL-003: the only thing the Core ever
  writes inside a plugin folder) records the installed identity — plugin id,
  version, fingerprint, UTC date (TIME-001) — and lets the pipeline
  distinguish an effective content change from a mere disk access.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

__all__ = [
    "DEFAULT_STABILITY_SECONDS",
    "INSTALL_MARKER_RELATIVE",
    "ORBIT_DIR_NAME",
    "FolderSnapshot",
    "InstallMarker",
    "InstallMarkerError",
    "folder_fingerprint",
    "read_install_marker",
    "utc_now_iso",
    "wait_until_folder_stable",
    "write_install_marker",
]

logger = logging.getLogger("orbit.core.plugins.installation")

#: Name of the Core-reserved subdirectory of a plugin folder (STRUCT-002,
#: INSTALL-003: the Core only ever writes the plugin folder under ``.orbit/``).
ORBIT_DIR_NAME: Final[str] = ".orbit"

#: Relative path of the install marker (arch. 08 §4).
INSTALL_MARKER_RELATIVE: Final[str] = ".orbit/install-state.json"

#: Default anti-rebond stability window (arch. 08 §2.1: 2 s without change).
DEFAULT_STABILITY_SECONDS: Final[float] = 2.0


class InstallMarkerError(RuntimeError):
    """The install marker could not be written or parsed."""


@dataclass(frozen=True)
class FolderSnapshot:
    """Lightweight observation of a folder used by the stability check.

    ``exists`` is ``False`` for a vanished folder (whose snapshot is then
    constant — a missing folder is stable by definition)."""

    exists: bool
    entries: tuple[tuple[str, int, int], ...]

    @classmethod
    def capture(cls, folder: Path) -> FolderSnapshot:
        """Snapshot ``folder``: sorted ``(relative path, size, mtime_ns)`` of
        every file, hidden directories (``.orbit/``) included so that a
        half-copied tree is seen as unstable; I/O errors are tolerated (the
        entry is skipped, the snapshot remains usable)."""
        if not folder.is_dir():
            return cls(exists=False, entries=())
        entries: list[tuple[str, int, int]] = []
        for path in sorted(folder.rglob("*")):
            if path.is_dir():
                continue
            try:
                stat = path.stat()
            except OSError:  # pragma: no cover - racing with the copier
                continue
            entries.append((path.relative_to(folder).as_posix(), stat.st_size, stat.st_mtime_ns))
        return cls(exists=True, entries=tuple(entries))


def folder_fingerprint(folder: Path) -> str:
    """SHA-256 of the folder content (relative paths + file contents).

    Hidden entries (``.orbit/`` and any dot-prefixed file or directory) are
    excluded: the Core writes the install marker inside the folder and must
    not observe its own write as a content change (arch. 08 §4). Unreadable
    files are hashed by their metadata so the fingerprint stays total.

    Returns:
        The hexadecimal digest (``""`` for a missing folder).
    """
    digest = hashlib.sha256()
    if not folder.is_dir():
        return ""
    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder)
        if any(part.startswith(".") for part in relative.parts):
            continue
        if path.is_dir():
            continue
        digest.update(relative.as_posix().encode("utf-8"))
        digest.update(b"\0")
        try:
            digest.update(path.read_bytes())
        except OSError:
            try:
                stat = path.stat()
            except OSError:  # pragma: no cover - racing with the copier
                continue
            digest.update(f"unreadable:{stat.st_size}:{stat.st_mtime_ns}".encode())
        digest.update(b"\0")
    return digest.hexdigest()


async def wait_until_folder_stable(
    folder: Path,
    *,
    stability_seconds: float,
    probe_interval: float = 0.1,
) -> bool:
    """Wait until ``folder`` stopped changing for ``stability_seconds``
    (INSTALL-002 anti-rebond).

    The folder is probed every ``probe_interval`` seconds; any snapshot
    change restarts the stability clock. A vanished folder is stable
    immediately (a half-deleted folder is final, not in-progress).

    Args:
        folder: The plugin folder being observed.
        stability_seconds: Required quiet period (default 2 s in production;
            the tests configure much shorter values).
        probe_interval: Delay between two snapshots.

    Returns:
        ``True`` when the folder is present and stable, ``False`` when it is
        gone (the caller re-evaluates the event accordingly).
    """
    if stability_seconds <= 0:
        return FolderSnapshot.capture(folder).exists
    previous = FolderSnapshot.capture(folder)
    if not previous.exists:
        # A vanished folder is final, not in-progress (a deletion is never
        # half-done): no stability wait applies.
        return False
    quiet_since: float | None = None
    while True:
        await asyncio.sleep(probe_interval)
        current = FolderSnapshot.capture(folder)
        if current != previous:
            previous = current
            quiet_since = None
            if not current.exists:
                return False
            continue
        now = asyncio.get_running_loop().time()
        if quiet_since is None:
            quiet_since = now
            continue
        if now - quiet_since >= stability_seconds:
            return current.exists


# --- Install marker (arch. 08 §4, INSTALL-003) ---------------------------------


@dataclass(frozen=True)
class InstallMarker:
    """Content of ``.orbit/install-state.json`` (arch. 08 §4).

    Attributes:
        plugin_id: Installed plugin identifier.
        version: Installed version (SemVer string).
        folder_fingerprint: Folder fingerprint at installation time — the
            baseline distinguishing an effective modification from a disk
            access.
        installed_at: ISO 8601 UTC installation date (TIME-001).
    """

    plugin_id: str
    version: str
    folder_fingerprint: str
    installed_at: str

    def to_json(self) -> str:
        """Serialise the marker (JSON, UTF-8, ``.orbit/`` only)."""
        return json.dumps(
            {
                "plugin_id": self.plugin_id,
                "version": self.version,
                "folder_fingerprint": self.folder_fingerprint,
                "installed_at": self.installed_at,
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )


def write_install_marker(folder: Path, marker: InstallMarker) -> Path:
    """Write the install marker under ``<folder>/.orbit/`` (INSTALL-003: the
    only Core write inside a plugin folder).

    Returns:
        The marker path.

    Raises:
        InstallMarkerError: The ``.orbit/`` directory or the file could not
            be written (the installation is then reported as failed by the
            pipeline).
    """
    orbit_dir = folder / ORBIT_DIR_NAME
    marker_path = folder / INSTALL_MARKER_RELATIVE
    try:
        orbit_dir.mkdir(parents=True, exist_ok=True)
        marker_path.write_text(marker.to_json(), encoding="utf-8")
    except OSError as error:
        msg = f"Cannot write the install marker {marker_path}: {error}"
        raise InstallMarkerError(msg) from error
    logger.debug("Install marker written: %s", marker_path)
    return marker_path


def read_install_marker(folder: Path) -> InstallMarker | None:
    """Read the install marker of a folder (``None`` when absent — no
    baseline fingerprint is known, which is not an error).

    Raises:
        InstallMarkerError: The marker exists but is not valid JSON with the
            expected fields (a corrupted marker is an explicit error, never a
            silent reset).
    """
    marker_path = folder / INSTALL_MARKER_RELATIVE
    if not marker_path.is_file():
        return None
    try:
        data: dict[str, Any] = json.loads(marker_path.read_text(encoding="utf-8"))
        return InstallMarker(
            plugin_id=str(data["plugin_id"]),
            version=str(data["version"]),
            folder_fingerprint=str(data["folder_fingerprint"]),
            installed_at=str(data["installed_at"]),
        )
    except (OSError, ValueError, KeyError, TypeError) as error:
        msg = f"Corrupted install marker {marker_path}: {error}"
        raise InstallMarkerError(msg) from error


def utc_now_iso() -> str:
    """ISO 8601 UTC timestamp (TIME-001)."""
    return datetime.now(UTC).isoformat()
