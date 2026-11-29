"""``PluginFolder`` model and scan of the plugins directory
(prompt 02-03 §5.1, arch. 08 §4).

The scan answers "what is on disk?": it lists the plugin folders of the
plugins directory with their raw state and readable causes, **without ever
importing plugin code** (INSTALL-001: not even a manifest-reading probe
executes the plugin — only a safe YAML parse of ``orbit.plugin.yaml``).

Detection rules:

- hidden folders (dot-prefixed) and non-directories are **ignored** (arch.
  08 §2.2: a partial copy is never treated as installed; the full
  ``InstalledInvalid`` handling with anti-rebond is the installation
  pipeline's business, prompt 02-05);
- a folder without a manifest is listed with the raw state ``no-manifest``
  and a cause — the state machine treatment (``InstalledInvalid``) comes
  later, from the pipeline of prompt 02-05;
- an unreadable manifest is listed with the raw state
  ``unreadable-manifest`` and the parse error as cause;
- a folder whose manifest declares ``runtime.mode: subprocess`` is listed
  ready but carries the explicit cause *subprocess mode not supported
  before phase 03* (prompt 03-05) — never a crash, and the loader refuses
  to load it with the same structured cause.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Final

from orbit.core.manifest.parser import (
    MANIFEST_FILE_NAME,
    ManifestParseError,
    parse_manifest_text,
)

__all__ = [
    "CAUSE_SUBPROCESS_MODE",
    "INSTALL_MARKER",
    "PluginFolder",
    "RawFolderState",
    "scan_plugin_folders",
]

#: Marker written by the installation pipeline under ``.orbit/`` (arch. 08 §4,
#: STRUCT-002: the Core only ever writes the plugin folder under ``.orbit/``).
INSTALL_MARKER: Final[str] = ".orbit/install-state.json"

#: Explicit cause carried by a scanned folder declaring the ``subprocess``
#: runtime mode (prompt 02-03 §12: a cause, never a crash — the mode arrives
#: with the RuntimeManager, prompt 03-05).
CAUSE_SUBPROCESS_MODE: Final[str] = (
    "subprocess execution mode is not supported before phase 03 "
    "(RuntimeManager, prompt 03-05): the folder is listed but cannot be "
    "loaded in-process"
)

_CAUSE_NO_MANIFEST: Final[str] = (
    "no plugin manifest found in the folder (expected orbit.plugin.yaml): "
    "the folder is ignored until stabilised, then handled as InstalledInvalid "
    "by the installation pipeline (arch. 08 §2.2/§3)"
)


class RawFolderState(StrEnum):
    """Raw on-disk state of a scanned plugin folder (pre-validation)."""

    #: Manifest present and readable — a validation candidate.
    READY = "ready"
    #: No ``orbit.plugin.yaml`` in the folder (partial or foreign folder).
    NO_MANIFEST = "no-manifest"
    #: Manifest present but unreadable/invalid YAML — cause kept readable.
    UNREADABLE_MANIFEST = "unreadable-manifest"


@dataclass(frozen=True)
class PluginFolder:
    """One plugin folder as seen by :func:`scan_plugin_folders`.

    Attributes:
        path: Absolute path of the folder.
        name: Folder name (``path.name``).
        manifest_present: Whether ``orbit.plugin.yaml`` exists.
        install_marker_present: Whether ``.orbit/install-state.json`` exists
            (arch. 08 §4 marker distinguishing an installed folder from a
            plain disk access; informational at this stage).
        raw_state: Raw on-disk state (pre-validation).
        execution_mode: ``runtime.mode`` read from the manifest when it could
            be parsed safely, ``None`` otherwise.
        cause: Readable cause when the folder is not simply ready (no
            manifest, unreadable manifest, unsupported subprocess mode);
            ``None`` for a ready in-process folder.
    """

    path: Path
    name: str
    manifest_present: bool
    install_marker_present: bool
    raw_state: RawFolderState
    execution_mode: str | None
    cause: str | None


def _probe_manifest(folder: Path) -> tuple[dict[str, Any] | None, str | None]:
    """Safe parse of the manifest for the informational probe.

    Returns:
        ``(data, None)`` when the manifest parses, ``(None, cause)``
        otherwise (missing or unreadable manifest). No exception crosses.
    """
    manifest_path = folder / MANIFEST_FILE_NAME
    if not manifest_path.is_file():
        return None, _CAUSE_NO_MANIFEST
    try:
        text = manifest_path.read_text(encoding="utf-8")
    except OSError as error:
        return None, f"manifest cannot be read: {error}"
    try:
        return parse_manifest_text(text), None
    except ManifestParseError as error:
        return None, f"manifest cannot be parsed: {error}"


def scan_plugin_folders(plugins_dir: Path) -> list[PluginFolder]:
    """Scan the plugins directory and list its plugin folders (arch. 08 §4).

    Hidden folders (dot-prefixed) and plain files are ignored (arch. 08
    §2.2). Folders are visited in sorted order for a deterministic result.

    Args:
        plugins_dir: The plugins directory (``<orbit-home>/plugins`` or
            ``ORBIT_PLUGINS_DIR``); a missing directory yields an empty list.

    Returns:
        The scanned folders, each with its raw state and cause when it is
        not a ready in-process plugin folder. Plugin code is never imported.
    """
    if not plugins_dir.is_dir():
        return []
    folders: list[PluginFolder] = []
    for entry in sorted(plugins_dir.iterdir()):
        if entry.name.startswith(".") or not entry.is_dir():
            continue
        data, cause = _probe_manifest(entry)
        if data is None:
            manifest_present = (entry / MANIFEST_FILE_NAME).is_file()
            folders.append(
                PluginFolder(
                    path=entry,
                    name=entry.name,
                    manifest_present=manifest_present,
                    install_marker_present=(entry / INSTALL_MARKER).is_file(),
                    raw_state=(
                        RawFolderState.UNREADABLE_MANIFEST
                        if manifest_present
                        else RawFolderState.NO_MANIFEST
                    ),
                    execution_mode=None,
                    cause=cause,
                )
            )
            continue
        mode = data.get("runtime") or {}
        execution_mode = mode.get("mode", "in-process")
        folders.append(
            PluginFolder(
                path=entry,
                name=entry.name,
                manifest_present=True,
                install_marker_present=(entry / INSTALL_MARKER).is_file(),
                raw_state=RawFolderState.READY,
                execution_mode=execution_mode,
                cause=CAUSE_SUBPROCESS_MODE if execution_mode == "subprocess" else None,
            )
        )
    return folders
