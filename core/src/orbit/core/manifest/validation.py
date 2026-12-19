"""The five manifest validation controls (prompt 02-01, arch. 05 §6).

Validation happens **before any import of plugin code** (MANIFEST-005,
INSTALL-001): it reads files and checks structure only — it never touches
``importlib`` nor the entry module.

Five successive controls (arch. 05 §6), each producing readable causes:

1. **Syntax** — YAML valid (safe parse + type normalisation) and conforming
   to the JSON Schema of the manifest ``apiVersion``; an ``apiVersion`` newer
   than the highest one supported by the Core is explicitly rejected
   (arch. 05 §8, arch. 18 §3).
2. **Identity** — the ``id`` is unique against the already-known plugin ids
   (MANIFEST-002). The persistent PluginRegistry double-check arrives with
   prompt 02-02; here the check runs against the ids detected in the plugins
   directory (see :func:`validate_plugin_directory`).
3. **Compatibility** — current Core version within ``[orbit.min, orbit.max)``
   (``orbit.max`` EXCLUSIVE, MANIFEST-003) and ``sdk.min`` lower than or equal
   to the SDK version shipped by the Core (arch. 18 §2.1/§4).
4. **Structure** — mandatory files present: entry module resolvable on disk
   (never imported), referenced requirement files, configuration schema.
5. **Coherence** — internal references resolved: capability schema files,
   well-formed capability references (arch. 11 §2), declared icons
   (ICON-001/ICON-008), notification targets declared (CUI-1317).

Every failure is reported as a :class:`ManifestIssue` (control, field,
human-readable message) wrapped in a :class:`ManifestValidation` result; no
raw exception crosses this API. :class:`InstalledInvalidCause` is the
persistable form of a cause (stored by the PluginRegistry in 02-02) for the
``InstalledInvalid`` state (arch. 08 §3/§8).

Not implemented here (out of scope, later prompts): the installation pipeline
(02-05), the persistent registry (02-02), code loading (02-03) and the
declarations/registrations reconciliation MANIFEST-001 (run at plugin
Initialize, prompt 02-04).
"""

from __future__ import annotations

import json
import logging
import os
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from importlib import resources
from pathlib import Path
from typing import Any, cast

from jsonschema import Draft202012Validator
from pydantic import BaseModel, ConfigDict

from orbit.core.manifest.model import NavigationItem, PluginManifest, SemVer
from orbit.core.manifest.parser import (
    MANIFEST_FILE_NAME,
    ManifestParseError,
    parse_manifest_text,
    read_manifest_file,
)
from orbit.core.ui.web import (
    BRIDGE_RUNTIME_SCRIPT,
    RESERVED_RUNTIME_DIR,
    WEB_ASSET_EXTENSIONS,
    WEB_ASSET_MAX_FILE_BYTES,
    WEB_ASSETS_MAX_BYTES,
    WEB_ASSETS_MAX_FILES,
    WEB_ENTRY_MAX_BYTES,
)
from orbit.core.version import ORBIT_CORE_VERSION, ORBIT_SDK_VERSION
from orbit.sdk.ui import validate_bridge_capabilities, validate_bridge_version

__all__ = [
    "CAPABILITY_REF_RE",
    "KNOWN_STANDARD_ICONS",
    "MANIFEST_FILE_NAME",
    "SUPPORTED_API_VERSIONS",
    "InstalledInvalidCause",
    "ManifestIssue",
    "ManifestValidation",
    "ValidationControl",
    "load_manifest_schema",
    "validate_manifest",
    "validate_plugin_directory",
]

logger = logging.getLogger("orbit.core.manifest.validation")

#: Default Core/SDK versions used by the validation entry points (module-level
#: singletons so that argument defaults stay constant expressions).
DEFAULT_CORE_VERSION: SemVer = SemVer.parse(ORBIT_CORE_VERSION)
DEFAULT_SDK_VERSION: SemVer = SemVer.parse(ORBIT_SDK_VERSION)

#: Manifest ``apiVersion`` values this Core understands (arch. 05 §8: at
#: least the two last versions in the long run; v1 is the only one so far).
SUPPORTED_API_VERSIONS: tuple[int, ...] = (1,)

#: Directory holding the embedded JSON Schema resources.
_SCHEMA_RESOURCE_PACKAGE = "orbit.core.manifest.schema"

#: Canonical capability reference ``<kind>:<provider>:<name>[@<major>]``
#: (arch. 11 §2). The ``event`` kind uses ``event:publish|subscribe:<pattern>``.
CAPABILITY_REF_RE = re.compile(
    r"^(api|tool|mcp|generic|event)(:[A-Za-z0-9][A-Za-z0-9._*\-]*)+(@[0-9]+)?$"
)

#: Standard icon dictionary of the design system (ICON-008,
#: ``documentation/design-system/foundations/icons.md`` §3). Navigation icons
#: must be declared: either in this standard dictionary, or — for plugin
#: specific icons — through a manifest declaration field that arch. 05 §3
#: does not define in v1 (divergence reported to the command authority; only
#: dictionary icons validate at this stage).
KNOWN_STANDARD_ICONS: frozenset[str] = frozenset(
    {
        "bot",
        "workflow",
        "list-todo",
        "git-pull-request",
        "hammer",
        "container",
        "ticket",
        "terminal",
        "settings",
        "search",
        "x",
        "copy",
        "refresh-cw",
        "trash-2",
        "pencil",
        "plus",
        "filter",
        "arrow-up-down",
        "more-horizontal",
        "arrow-left",
        "panel-right",
        "panel-left-close",
        "plug-zap",
        "plug-off",
        "book-open",
        "circle-help",
        "activity",
        "bell",
        "history",
        "external-link",
        "circle-alert",
        "triangle-alert",
        "circle-check",
        "info",
    }
)


class ValidationControl(StrEnum):
    """The five successive validation controls (arch. 05 §6)."""

    SYNTAX = "syntax"
    IDENTITY = "identity"
    COMPATIBILITY = "compatibility"
    STRUCTURE = "structure"
    COHERENCE = "coherence"


class ManifestIssue(BaseModel):
    """One readable validation cause: the failing control, the manifest
    field (JSON path) when known, and a message displayable in the UI as-is
    (I18N-001: English)."""

    model_config = ConfigDict(frozen=True)

    control: ValidationControl
    field: str | None = None
    message: str

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready representation (persisted by 02-02)."""
        data = self.model_dump(mode="json")
        return {str(key): value for key, value in data.items()}


class InstalledInvalidCause(BaseModel):
    """Persistable cause for the ``InstalledInvalid`` state (arch. 08 §3).

    Stored by the PluginRegistry (prompt 02-02): failing control, field,
    message, schematised details and an ISO 8601 UTC timestamp (TIME-001).
    """

    model_config = ConfigDict(frozen=True)

    control: str
    field: str | None
    message: str
    details: dict[str, Any] = {}
    detected_at: str

    @classmethod
    def from_issue(
        cls, issue: ManifestIssue, *, detected_at: datetime | None = None
    ) -> InstalledInvalidCause:
        """Build the persistable cause from a validation issue.

        Args:
            issue: The failing issue to persist.
            detected_at: Timestamp override (tests); defaults to now (UTC).
        """
        moment = detected_at or datetime.now(UTC)
        return cls(
            control=str(issue.control.value),
            field=issue.field,
            message=issue.message,
            detected_at=moment.isoformat(),
        )


@dataclass(frozen=True)
class ManifestValidation:
    """Result of the manifest validation.

    On success: ``manifest`` carries the normalised :class:`PluginManifest`
    and ``issues`` is empty. On failure: ``manifest`` is ``None`` and
    ``issues`` lists the readable causes of the first failing control
    (controls are successive: a later control never runs on a manifest its
    predecessor rejected).
    """

    manifest: PluginManifest | None
    issues: tuple[ManifestIssue, ...]

    @property
    def ok(self) -> bool:
        """True when the manifest passed the five controls."""
        return self.manifest is not None and not self.issues

    def installed_invalid_cause(
        self, *, detected_at: datetime | None = None
    ) -> InstalledInvalidCause | None:
        """Persistable cause of the failure (``None`` when valid)."""
        if not self.issues:
            return None
        return InstalledInvalidCause.from_issue(self.issues[0], detected_at=detected_at)


# --- Helpers -----------------------------------------------------------------


def _failure(*issues: ManifestIssue) -> ManifestValidation:
    return ManifestValidation(manifest=None, issues=tuple(issues))


def _issue(control: ValidationControl, message: str, field: str | None = None) -> ManifestIssue:
    return ManifestIssue(control=control, field=field, message=message)


def _json_path(parts: Sequence[int | str]) -> str:
    """Format a jsonschema error path as ``$.capabilities[0].name``."""
    path = "$"
    for part in parts:
        if isinstance(part, int):
            path += f"[{part}]"
        else:
            path += f".{part}"
    return path


def load_manifest_schema(api_version: int) -> Mapping[str, Any]:
    """Load the embedded JSON Schema for a manifest ``apiVersion``.

    Args:
        api_version: Manifest format version; at v1 of the project only
            ``1`` exists.

    Returns:
        The parsed JSON Schema mapping.

    Raises:
        ValueError: No schema exists for this ``apiVersion``.
    """
    if api_version not in SUPPORTED_API_VERSIONS:
        msg = f"No JSON Schema embedded for manifest apiVersion {api_version}"
        raise ValueError(msg)
    resource = resources.files(_SCHEMA_RESOURCE_PACKAGE).joinpath(
        "orbit-plugin-manifest.schema.json"
    )
    with resource.open("r", encoding="utf-8") as stream:
        return cast("dict[str, Any]", json.load(stream))


def _contained_in_plugin_dir(plugin_dir: Path, relative: str) -> bool:
    """Whether ``relative`` resolves inside the plugin directory."""
    resolved = (plugin_dir / relative).resolve()
    return resolved.is_relative_to(plugin_dir.resolve())


def _entry_module_exists(plugin_dir: Path, module: str) -> bool:
    """Whether the entry module exists on disk (checked, never imported)."""
    parts = module.split(".")
    if any(not part or part.startswith(".") for part in parts):
        return False
    base = plugin_dir.joinpath(*parts)
    return (Path(f"{base}.py").is_file()) or ((base / "__init__.py").is_file())


def _check_capability_refs(refs: Sequence[str], field: str, issues: list[ManifestIssue]) -> None:
    """Verify the CapabilityRef format ``<kind>:<provider>:<name>[@<major>]``
    (arch. 11 §2). Form only: DEC-V11 makes permissions non-restrictive."""
    for ref in refs:
        if not isinstance(ref, str) or CAPABILITY_REF_RE.match(ref) is None:
            issues.append(
                _issue(
                    ValidationControl.COHERENCE,
                    field=field,
                    message=(
                        f"Malformed capability reference {ref!r}: expected "
                        "'<kind>:<provider>:<name>[@<major>]' (arch. 11 §2)"
                    ),
                )
            )


def _control_syntax(
    plugin_dir: Path, supported_api_versions: Sequence[int]
) -> tuple[dict[str, Any] | None, list[ManifestIssue]]:
    """Control 1 — syntax: readable, safe, normalised and schema-conforming."""
    issues: list[ManifestIssue] = []
    manifest_path = plugin_dir / MANIFEST_FILE_NAME
    try:
        text = read_manifest_file(manifest_path)
    except ManifestParseError as exc:
        return None, [_issue(ValidationControl.SYNTAX, str(exc))]

    try:
        data = parse_manifest_text(text)
    except ManifestParseError as exc:
        return None, [_issue(ValidationControl.SYNTAX, str(exc))]

    if data is None:
        return None, [
            _issue(ValidationControl.SYNTAX, field=None, message="Manifest file is empty")
        ]
    if not isinstance(data, dict):
        return None, [
            _issue(
                ValidationControl.SYNTAX,
                field=None,
                message=f"Manifest root must be a mapping, got {type(data).__name__}",
            )
        ]

    api_version = data.get("apiVersion")
    if isinstance(api_version, bool) or not isinstance(api_version, int):
        return None, [
            _issue(
                ValidationControl.SYNTAX,
                field="apiVersion",
                message=(
                    f"apiVersion must be an integer, got {api_version!r}; the Core "
                    f"supports manifest apiVersion {list(supported_api_versions)}"
                ),
            )
        ]
    if api_version not in supported_api_versions:
        highest = max(supported_api_versions)
        if api_version > highest:
            message = (
                f"Manifest apiVersion {api_version} is newer than the highest version "
                f"supported by this Core ({highest}); update Orbit to install this "
                "plugin (arch. 05 §8)"
            )
        else:
            message = (
                f"Unsupported manifest apiVersion {api_version}; the Core supports "
                f"apiVersion {list(supported_api_versions)}"
            )
        return None, [_issue(ValidationControl.SYNTAX, field="apiVersion", message=message)]

    schema = load_manifest_schema(api_version)
    validator = Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(data), key=lambda error: list(error.absolute_path))
    for error in errors:
        field = _json_path(list(error.absolute_path)) or None
        if error.validator == "additionalProperties":
            # jsonschema reports unknown fields at the object level; surface
            # the offending property in the field path instead.
            match = re.search(r"\('([^']+)'", error.message)
            if match:
                field = f"{field}.{match.group(1)}"
        issues.append(_issue(ValidationControl.SYNTAX, field=field, message=error.message))
    if issues:
        return None, issues
    return data, issues


def _check_web_assets(plugin_dir: Path, index: int, item: NavigationItem) -> list[ManifestIssue]:
    """Filesystem validation of one web view declaration (15-01 §3.2, §5.8).

    Resolves (never compares strings) the asset root and entry page inside the
    plugin directory, refuses symlinks anywhere in the tree, the reserved
    ``__orbit__`` namespace and every file outside the MIME whitelist or over
    quota. The bridge capability set is checked by the coherence control.
    """
    web = item.web
    if web is None:
        return []
    issues: list[ManifestIssue] = []
    field = f"ui.navigation[{index}].web"
    plugin_root = plugin_dir.resolve()
    assets_dir = plugin_dir / web.assets
    assets_resolved = assets_dir.resolve()

    if not assets_resolved.is_relative_to(plugin_root):
        return [
            _issue(
                ValidationControl.STRUCTURE,
                field=f"{field}.assets",
                message=(
                    f"Asset root {web.assets!r} resolves outside the plugin directory (WEB-005)"
                ),
            )
        ]
    if not assets_dir.is_dir():
        return [
            _issue(
                ValidationControl.STRUCTURE,
                field=f"{field}.assets",
                message=f"Asset root {web.assets!r} does not exist or is not a directory",
            )
        ]
    if assets_dir.is_symlink():
        return [
            _issue(
                ValidationControl.STRUCTURE,
                field=f"{field}.assets",
                message=f"Asset root {web.assets!r} is a symbolic link (WEB-ASSET-002)",
            )
        ]
    reserved = assets_dir / RESERVED_RUNTIME_DIR
    if reserved.exists() or reserved.is_symlink():
        issues.append(
            _issue(
                ValidationControl.STRUCTURE,
                field=f"{field}.assets",
                message=(
                    f"Asset root contains the reserved runtime directory "
                    f"{RESERVED_RUNTIME_DIR!r}; it is served by the Core, never by a plugin"
                ),
            )
        )

    regular_files: list[Path] = []
    symlinks: list[str] = []
    for current, dirnames, filenames in os.walk(assets_dir, followlinks=False):
        for name in (*dirnames, *filenames):
            candidate = Path(current) / name
            if candidate.is_symlink():
                symlinks.append(str(candidate.relative_to(plugin_dir)))
        for name in filenames:
            candidate = Path(current) / name
            if not candidate.is_symlink():
                regular_files.append(candidate)
    if symlinks:
        issues.append(
            _issue(
                ValidationControl.STRUCTURE,
                field=f"{field}.assets",
                message=(
                    "Symbolic link(s) are forbidden in the asset tree "
                    f"(WEB-ASSET-002): {sorted(symlinks)[:5]}"
                ),
            )
        )
        return issues

    entry_path = assets_dir / web.entry
    entry_resolved = entry_path.resolve()
    if not entry_resolved.is_relative_to(assets_resolved):
        issues.append(
            _issue(
                ValidationControl.STRUCTURE,
                field=f"{field}.entry",
                message=f"Entry page {web.entry!r} resolves outside the asset root",
            )
        )
    elif not entry_path.is_file():
        issues.append(
            _issue(
                ValidationControl.STRUCTURE,
                field=f"{field}.entry",
                message=f"Entry page {web.entry!r} does not exist or is not a regular file",
            )
        )
    else:
        entry_size = entry_path.stat().st_size
        if entry_size == 0:
            issues.append(
                _issue(
                    ValidationControl.STRUCTURE,
                    field=f"{field}.entry",
                    message=f"Entry page {web.entry!r} is empty (WEB-005)",
                )
            )
        elif entry_size > WEB_ENTRY_MAX_BYTES:
            issues.append(
                _issue(
                    ValidationControl.STRUCTURE,
                    field=f"{field}.entry",
                    message=(
                        f"Entry page {web.entry!r} is {entry_size} bytes, above the "
                        f"{WEB_ENTRY_MAX_BYTES}-byte limit (15-01 §5.8)"
                    ),
                )
            )
        try:
            entry_text = entry_path.read_text(encoding="utf-8", errors="replace")
        except OSError:  # pragma: no cover - defensive, checked above
            entry_text = ""
        occurrences = entry_text.count(BRIDGE_RUNTIME_SCRIPT)
        if occurrences != 1:
            logger.warning(
                "Plugin %s web view %r: entry page references %r %d time(s), expected "
                "exactly once (WEB-SESSION-005)",
                plugin_dir.name,
                item.id,
                BRIDGE_RUNTIME_SCRIPT,
                occurrences,
            )

    total_bytes = 0
    for path in regular_files:
        suffix = path.suffix.lower()
        if suffix not in WEB_ASSET_EXTENSIONS:
            issues.append(
                _issue(
                    ValidationControl.STRUCTURE,
                    field=f"{field}.assets",
                    message=(
                        f"Asset {str(path.relative_to(plugin_dir))!r} has extension "
                        f"{suffix or '(none)'!r} outside the served whitelist "
                        f"(15-01 §5.6)"
                    ),
                )
            )
        size = path.stat().st_size
        if size > WEB_ASSET_MAX_FILE_BYTES:
            issues.append(
                _issue(
                    ValidationControl.STRUCTURE,
                    field=f"{field}.assets",
                    message=(
                        f"Asset {str(path.relative_to(plugin_dir))!r} is {size} bytes, "
                        f"above the {WEB_ASSET_MAX_FILE_BYTES}-byte per-file limit"
                    ),
                )
            )
        total_bytes += size
    if len(regular_files) > WEB_ASSETS_MAX_FILES:
        issues.append(
            _issue(
                ValidationControl.STRUCTURE,
                field=f"{field}.assets",
                message=(
                    f"Asset tree holds {len(regular_files)} files, above the "
                    f"{WEB_ASSETS_MAX_FILES}-file quota (15-01 §5.8)"
                ),
            )
        )
    if total_bytes > WEB_ASSETS_MAX_BYTES:
        issues.append(
            _issue(
                ValidationControl.STRUCTURE,
                field=f"{field}.assets",
                message=(
                    f"Asset tree is {total_bytes} bytes, above the "
                    f"{WEB_ASSETS_MAX_BYTES}-byte quota (15-01 §5.8)"
                ),
            )
        )
    return issues


def _control_structure(plugin_dir: Path, manifest: PluginManifest) -> list[ManifestIssue]:
    """Control 4 — structure: mandatory files present, never imported."""
    issues: list[ManifestIssue] = []
    if not _entry_module_exists(plugin_dir, manifest.entry_module):
        issues.append(
            _issue(
                ValidationControl.STRUCTURE,
                field="entry.module",
                message=(
                    f"Entry module {manifest.entry_module!r} not found in the plugin "
                    f"directory (expected {manifest.entry_module}.py or "
                    f"{manifest.entry_module}/__init__.py)"
                ),
            )
        )
    if manifest.runtime.dependencies is not None:
        requirements = plugin_dir / manifest.runtime.dependencies
        if not requirements.is_file():
            issues.append(
                _issue(
                    ValidationControl.STRUCTURE,
                    field="runtime.dependencies",
                    message=(
                        f"Declared requirements file not found: {manifest.runtime.dependencies}"
                    ),
                )
            )
    if manifest.config_schema_path is not None:
        if not _contained_in_plugin_dir(plugin_dir, manifest.config_schema_path):
            issues.append(
                _issue(
                    ValidationControl.STRUCTURE,
                    field="config.schema",
                    message=(
                        f"Configuration schema path escapes the plugin directory: "
                        f"{manifest.config_schema_path}"
                    ),
                )
            )
        elif not (plugin_dir / manifest.config_schema_path).is_file():
            issues.append(
                _issue(
                    ValidationControl.STRUCTURE,
                    field="config.schema",
                    message=(f"Configuration schema file not found: {manifest.config_schema_path}"),
                )
            )
    if manifest.ui is not None:
        for index, item in enumerate(manifest.ui.navigation):
            issues.extend(_check_web_assets(plugin_dir, index, item))
    return issues


def _control_coherence(plugin_dir: Path, manifest: PluginManifest) -> list[ManifestIssue]:
    """Control 5 — coherence: internal references resolved."""
    issues: list[ManifestIssue] = []

    for index, capability in enumerate(manifest.capabilities):
        for attribute, manifest_key in (
            (capability.input_schema, "inputSchema"),
            (capability.contract, "contract"),
        ):
            if attribute is None:
                continue
            field = f"capabilities[{index}].{manifest_key}"
            if not _contained_in_plugin_dir(plugin_dir, attribute):
                issues.append(
                    _issue(
                        ValidationControl.COHERENCE,
                        field=field,
                        message=f"Capability schema path escapes the plugin directory: {attribute}",
                    )
                )
            elif not (plugin_dir / attribute).is_file():
                issues.append(
                    _issue(
                        ValidationControl.COHERENCE,
                        field=field,
                        message=f"Capability schema file does not exist: {attribute}",
                    )
                )

    _check_capability_refs(manifest.recommended_permissions, "permissions.recommended", issues)
    _check_capability_refs(manifest.recommended_tools, "recommends.tools", issues)

    if manifest.ui is not None:
        declared_routes = {item.route for item in manifest.ui.navigation}
        if manifest.ui.entry is not None and manifest.ui.entry.startswith("/"):
            declared_routes.add(manifest.ui.entry)
        for index, item in enumerate(manifest.ui.navigation):
            if item.icon is not None and item.icon not in KNOWN_STANDARD_ICONS:
                issues.append(
                    _issue(
                        ValidationControl.COHERENCE,
                        field=f"ui.navigation[{index}].icon",
                        message=(
                            f"Icon {item.icon!r} is not declared: it is neither part of the "
                            "standard icon dictionary (ICON-008) nor declarable in a v1 "
                            "manifest (arch. 05 §3)"
                        ),
                    )
                )
        for index, item in enumerate(manifest.ui.navigation):
            if item.web is None:
                continue
            try:
                validate_bridge_capabilities(item.web.bridge)
            except ValueError as error:
                issues.append(
                    _issue(
                        ValidationControl.COHERENCE,
                        field=f"ui.navigation[{index}].web.bridge",
                        message=str(error),
                    )
                )
            try:
                validate_bridge_version(item.web.bridge_version)
            except ValueError as error:
                issues.append(
                    _issue(
                        ValidationControl.COHERENCE,
                        field=f"ui.navigation[{index}].web.bridge_version",
                        message=str(error),
                    )
                )
        for index, notification in enumerate(manifest.ui.notifications):
            for target_index, target in enumerate(notification.targets):
                if target not in declared_routes:
                    issues.append(
                        _issue(
                            ValidationControl.COHERENCE,
                            field=f"ui.notifications[{index}].targets[{target_index}]",
                            message=(
                                f"Notification target {target!r} is not a route declared by "
                                "this plugin (CUI-1317)"
                            ),
                        )
                    )
    return issues


# --- Public API --------------------------------------------------------------


def validate_manifest(
    plugin_dir: Path,
    *,
    known_plugin_ids: Collection[str] = (),
    core_version: SemVer = DEFAULT_CORE_VERSION,
    sdk_version: SemVer = DEFAULT_SDK_VERSION,
    supported_api_versions: Sequence[int] = SUPPORTED_API_VERSIONS,
) -> ManifestValidation:
    """Validate the manifest of one plugin directory (arch. 05 §6).

    The five controls run successively; the first failing control produces
    the issues and stops the validation. No plugin code is imported
    (MANIFEST-005, INSTALL-001).

    Args:
        plugin_dir: Directory holding ``orbit.plugin.yaml``.
        known_plugin_ids: Plugin ids already registered/detected; a conflict
            fails control 2 (MANIFEST-002).
        core_version: Current Orbit Core version (overridable in tests).
        sdk_version: Current Orbit SDK version (overridable in tests).
        supported_api_versions: Manifest format versions this Core reads.

    Returns:
        A :class:`ManifestValidation` — never a raised exception for an
        invalid manifest; internal I/O problems (unreadable file) are
        reported as syntax issues too.
    """
    data, issues = _control_syntax(plugin_dir, supported_api_versions)
    if data is None:
        return _failure(*issues)

    # Control 2 — identity/unicity (MANIFEST-002). The schema already checked
    # the format; here only the unicity against the known ids.
    plugin_id: str = data["id"]
    if plugin_id in known_plugin_ids:
        return _failure(
            _issue(
                ValidationControl.IDENTITY,
                field="id",
                message=(
                    f"Plugin id {plugin_id!r} is already used by another plugin "
                    "(identifiant en conflit — MANIFEST-002)"
                ),
            )
        )

    try:
        manifest = PluginManifest.from_dict(data)
    except ValueError as exc:  # defensive: the schema already validated formats
        logger.warning("Manifest model construction failed for %s: %s", plugin_dir, exc)
        return _failure(
            _issue(
                ValidationControl.SYNTAX,
                field=None,
                message=f"Manifest cannot be normalised: {exc}",
            )
        )

    # Control 3 — compatibility (MANIFEST-003: orbit.max exclusive).
    if manifest.orbit_min > core_version:
        return _failure(
            _issue(
                ValidationControl.COMPATIBILITY,
                field="orbit.min",
                message=(
                    f"Plugin requires Orbit >= {manifest.orbit_min}, but the current "
                    f"Core version is {core_version}"
                ),
            )
        )
    if manifest.orbit_max is not None and core_version >= manifest.orbit_max:
        return _failure(
            _issue(
                ValidationControl.COMPATIBILITY,
                field="orbit.max",
                message=(
                    f"Plugin supports Orbit < {manifest.orbit_max} (exclusive), but the "
                    f"current Core version is {core_version}"
                ),
            )
        )
    if manifest.sdk_min > sdk_version:
        return _failure(
            _issue(
                ValidationControl.COMPATIBILITY,
                field="sdk.min",
                message=(
                    f"Plugin requires Orbit SDK >= {manifest.sdk_min}, but the Core "
                    f"provides SDK {sdk_version}"
                ),
            )
        )

    issues = _control_structure(plugin_dir, manifest)
    if issues:
        return _failure(*issues)

    issues = _control_coherence(plugin_dir, manifest)
    if issues:
        return _failure(*issues)

    return ManifestValidation(manifest=manifest, issues=())


def validate_plugin_directory(
    plugins_dir: Path,
    *,
    core_version: SemVer = DEFAULT_CORE_VERSION,
    sdk_version: SemVer = DEFAULT_SDK_VERSION,
    supported_api_versions: Sequence[int] = SUPPORTED_API_VERSIONS,
) -> dict[str, ManifestValidation]:
    """Validate every plugin directory of the plugins directory.

    Directories are visited in sorted order; an id already accepted by a
    previous directory makes the later directories fail control 2 with the
    cause "identifiant en conflit" (MANIFEST-002, arch. 08 §8: the first
    registered plugin wins). Directories without a manifest are ignored —
    they are the watcher's business (prompt 02-05), not the validator's.

    Returns:
        A mapping of plugin directory name to its validation result.
    """
    results: dict[str, ManifestValidation] = {}
    accepted_ids: set[str] = set()
    if not plugins_dir.is_dir():
        return results
    for subdirectory in sorted(plugins_dir.iterdir()):
        if not subdirectory.is_dir() or not (subdirectory / MANIFEST_FILE_NAME).is_file():
            continue
        validation = validate_manifest(
            subdirectory,
            known_plugin_ids=accepted_ids,
            core_version=core_version,
            sdk_version=sdk_version,
            supported_api_versions=supported_api_versions,
        )
        results[subdirectory.name] = validation
        if validation.ok and validation.manifest is not None:
            accepted_ids.add(validation.manifest.id)
    return results
