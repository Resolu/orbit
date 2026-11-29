"""Update by folder replacement (prompt 02-05, arch. 08 §7, UPDATE-001/002).

A replaced folder (same plugin id, new content) is modelled as an **update**:
re-validation of the new manifest, graceful stop of the running version (the
graceful-stop grace is the configurable ``stop`` timeout of the
LifecycleManager, prompt 02-04), unload, refresh of the registry identity,
re-activation of the new version.

- **UPDATE-001 (MUST)** — atomic from the consumers' point of view: the old
  capabilities leave the registries *before* ``on_stop`` (LC-006, prompt
  02-04) and the new ones appear only with the new activation; in between,
  the consumers see the capability *unavailable* — never a half-state. The
  outcome reports the measured unavailability window.
- **UPDATE-002 (MUST)** — a downgrade is allowed but journalised
  (``warning``) and reported in the outcome summary.
- **UPDATE-003 (SHOULD)** — data migrations are the plugin's responsibility
  (manifest hooks in v2; nothing to do here in v1).

A folder modification **without an effective content change** (same
fingerprint as the install marker) is *not* an update: the pipeline runs a
simple re-validation and never reloads the code (arch. 08 §2.2/§7).
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

from orbit.core.manifest.validation import ManifestValidation
from orbit.core.plugins.installation.debounce import (
    InstallMarker,
    InstallMarkerError,
    read_install_marker,
    utc_now_iso,
    write_install_marker,
)
from orbit.core.plugins.registry.registry import (
    PIPELINE_AUTHORITY,
    PipelineIdentity,
    PluginRecord,
)
from orbit.core.plugins.registry.states import PluginState

if TYPE_CHECKING:
    from orbit.core.plugins.installation.pipeline import InstallationPipeline

__all__ = ["PluginUpdater", "UpdateOutcome"]

logger = logging.getLogger("orbit.core.plugins.installation.update")

#: Outcome statuses of an update.
_STATUS_UPDATED: Final[str] = "updated"
_STATUS_REVALIDATED: Final[str] = "revalidated"
_STATUS_INVALID: Final[str] = "invalid"
_STATUS_FAILED: Final[str] = "failed"


@dataclass(frozen=True)
class UpdateOutcome:
    """Result of one folder replacement/modification handling.

    Attributes:
        plugin_id: Concerned plugin.
        status: ``updated`` (new version re-activated or refreshed),
            ``revalidated`` (no effective content change — simple
            re-validation, no reload), ``invalid`` (the new content is
            invalid — the old version was stopped first, arch. 08 §8),
            ``failed`` (the update sequence failed; the plugin is left in a
            documented stable state).
        old_version / new_version: Versions before/after (``None`` unknown).
        downgrade: UPDATE-002 — the new version is lower than the previous.
        stopped: The running version was stopped during the update.
        reactivated: The new version was activated.
        unavailable_seconds: UPDATE-001 — measured stop→(re)activation window
            during which the capabilities are unavailable (``None`` when the
            plugin was not running).
        message: Readable summary (downgrade notice included).
    """

    plugin_id: str
    status: str
    old_version: str | None = None
    new_version: str | None = None
    downgrade: bool = False
    stopped: bool = False
    reactivated: bool = False
    unavailable_seconds: float | None = None
    message: str = ""
    details: dict[str, Any] = field(default_factory=dict)


class PluginUpdater:
    """Applies a folder replacement/modification to a registered plugin
    (arch. 08 §7). Instantiated by the installation pipeline, which provides
    the collaborators (registry, loader, lifecycle, dependency checker)."""

    def __init__(self, pipeline: InstallationPipeline) -> None:
        self._pipeline = pipeline

    async def apply_folder_change(
        self,
        record: PluginRecord,
        folder: Path,
        validation: ManifestValidation,
        *,
        fingerprint: str,
    ) -> UpdateOutcome:
        """Apply a content change of an already-registered plugin's folder.

        Args:
            record: The current registry record of the plugin.
            folder: The (stable) plugin folder.
            validation: Re-validation of the folder (identity control
                excluding the plugin's own id).
            fingerprint: Current folder fingerprint (``.orbit/`` excluded).

        Returns:
            The :class:`UpdateOutcome` (never raises for a plugin-level
            failure; the registry/lifecycle states carry the result).
        """
        plugin_id = record.plugin_id
        marker = read_install_marker(folder)
        content_changed = marker is None or marker.folder_fingerprint != fingerprint

        if not validation.ok or validation.manifest is None:
            return await self._apply_invalid(record, folder, validation)

        manifest = validation.manifest
        old_version = record.version
        new_version = str(manifest.version)
        downgrade = _is_downgrade(old_version, new_version)
        if downgrade:
            # UPDATE-002: a downgrade is allowed but journalised and visible.
            logger.warning(
                "UPDATE-002: downgrade detected for plugin %r (%s -> %s): "
                "allowed, journalised and reported",
                plugin_id,
                old_version,
                new_version,
            )

        if not content_changed and new_version == old_version:
            # No effective content change: simple re-validation, no reload.
            return self._revalidate_only(record, folder, manifest, fingerprint)

        return await self._apply_update(
            record, folder, manifest, fingerprint, old_version, new_version, downgrade
        )

    # ----------------------------------------------------------- branches ----

    def _revalidate_only(
        self,
        record: PluginRecord,
        folder: Path,
        manifest: Any,
        fingerprint: str,
    ) -> UpdateOutcome:
        """``dir.modified`` without an effective content change: re-validation
        only, no reload (arch. 08 §2.2). A corrected invalid folder is
        promoted back ``InstalledInvalid`` → ``Installed`` (arch. 08 §8)."""
        plugin_id = record.plugin_id
        if record.state is PluginState.INSTALLED_INVALID:
            self._pipeline.registry.record_revalidated(
                plugin_id,
                name=manifest.name,
                version=str(manifest.version),
                execution_mode=manifest.runtime.mode,
                folder_path=str(folder),
                folder_fingerprint=fingerprint,
            )
            logger.info(
                "Plugin %r corrected: installed_invalid -> installed (no reload)", plugin_id
            )
        if marker_missing(folder):
            self._write_marker(plugin_id, folder, manifest, fingerprint)
        return UpdateOutcome(
            plugin_id=plugin_id,
            status=_STATUS_REVALIDATED,
            old_version=record.version,
            new_version=str(manifest.version),
            downgrade=False,
            message="Folder re-validated without effective content change (no reload)",
        )

    async def _apply_invalid(
        self, record: PluginRecord, folder: Path, validation: ManifestValidation
    ) -> UpdateOutcome:
        """The new content is invalid (arch. 08 §8): a running version is
        stopped first, then the plugin lands ``InstalledInvalid`` with the
        displayed cause — the user sees why."""
        plugin_id = record.plugin_id
        cause = validation.installed_invalid_cause()
        if record.state is PluginState.INSTALLED_INVALID:
            # Already invalid (e.g. the startup inventory re-reads a folder
            # that was invalid before the restart): keep the persisted cause,
            # no registry mutation.
            return UpdateOutcome(
                plugin_id=plugin_id,
                status=_STATUS_INVALID,
                old_version=record.version,
                message="Folder is still invalid; the persisted cause is kept",
                details={"cause": cause.model_dump(mode="json") if cause else {}},
            )
        stopped = False
        if record.state in (PluginState.ACTIVE, PluginState.PAUSED):
            await self._pipeline._stop_plugin(plugin_id)
            stopped = True
        if cause is not None:
            try:
                self._pipeline.registry.record_invalidated(
                    plugin_id, authority=PIPELINE_AUTHORITY, cause=cause
                )
            except Exception as error:
                logger.error("Cannot persist the invalidation of plugin %r: %s", plugin_id, error)
                return UpdateOutcome(
                    plugin_id=plugin_id,
                    status=_STATUS_FAILED,
                    old_version=record.version,
                    stopped=stopped,
                    message=f"Registry invalidation failed: {error}",
                )
        message = f"Replaced folder is invalid: {cause.message if cause else 'unknown cause'}"
        logger.warning("Plugin %r: %s", plugin_id, message)
        return UpdateOutcome(
            plugin_id=plugin_id,
            status=_STATUS_INVALID,
            old_version=record.version,
            stopped=stopped,
            message=message,
            details={"cause": cause.model_dump(mode="json") if cause else {}},
        )

    async def _apply_update(
        self,
        record: PluginRecord,
        folder: Path,
        manifest: Any,
        fingerprint: str,
        old_version: str | None,
        new_version: str,
        downgrade: bool,
    ) -> UpdateOutcome:
        """Effective content change (arch. 08 §7 sequence): re-validation
        (done), dependencies, graceful stop of the running version (UPDATE-001
        — capabilities unavailable), identity refresh, re-activation."""
        plugin_id = record.plugin_id
        stopped = False
        unavailable: float | None = None

        dependency_report = self._pipeline.check_dependencies(manifest)
        if not dependency_report.ok:
            # RT-005: the update is blocked; the installed version stays
            # installed (its folder is gone, though — the update of the
            # registry identity is refused and the cause is journalised).
            message = (
                f"Update blocked for plugin {plugin_id!r} (RT-005): {dependency_report.warning}"
            )
            logger.error("%s", message)
            return UpdateOutcome(
                plugin_id=plugin_id,
                status=_STATUS_FAILED,
                old_version=old_version,
                new_version=new_version,
                downgrade=downgrade,
                message=message,
                details={"conflicts": [c.message() for c in dependency_report.conflicts]},
            )

        was_running = record.state in (PluginState.ACTIVE, PluginState.PAUSED)
        if was_running:
            loop = asyncio.get_running_loop()
            stop_started = loop.time()
            await self._pipeline._stop_plugin(plugin_id)
            stopped = True
            unavailable = loop.time() - stop_started
            # UPDATE-001: from here the capabilities are unavailable (they
            # already left the registries at Stopping, LC-006); the new
            # version registers only with the re-activation below — no
            # half-state is ever observable.
        elif record.state is PluginState.FAILED:
            # A replaced folder resets a Failed plugin back to Installed
            # (arch. 06 §2 reset edge) so the identity refresh can apply; the
            # new version activates only per the auto-activation policy.
            try:
                await self._pipeline.lifecycle.request_transition(
                    plugin_id, PluginState.INSTALLED
                ).result()
            except Exception as error:  # pragma: no cover - reset is edge-only
                logger.warning("Reset of the failed plugin %r refused: %s", plugin_id, error)

        execution_mode = manifest.runtime.mode
        try:
            if record.state is PluginState.INSTALLED_INVALID:
                # A corrected folder promotes the plugin back to Installed
                # (arch. 08 §8: installed_invalid -> installed).
                self._pipeline.registry.record_revalidated(
                    plugin_id,
                    name=manifest.name,
                    version=new_version,
                    execution_mode=execution_mode,
                    folder_path=str(folder),
                    folder_fingerprint=fingerprint,
                )
            else:
                self._pipeline.registry.record_refreshed(
                    plugin_id,
                    authority=PIPELINE_AUTHORITY,
                    identity=PipelineIdentity(
                        name=manifest.name,
                        version=new_version,
                        execution_mode=execution_mode,
                        folder_path=str(folder),
                        folder_fingerprint=fingerprint,
                    ),
                )
        except Exception as error:
            logger.error("Cannot refresh the identity of plugin %r: %s", plugin_id, error)
            return UpdateOutcome(
                plugin_id=plugin_id,
                status=_STATUS_FAILED,
                old_version=old_version,
                new_version=new_version,
                downgrade=downgrade,
                stopped=stopped,
                unavailable_seconds=unavailable,
                message=f"Registry identity refresh failed: {error}",
            )
        self._write_marker(plugin_id, folder, manifest, fingerprint)
        self._pipeline.provision_data_space(plugin_id)

        reactivated = False
        if was_running and execution_mode == "in-process":
            await self._pipeline._activate_plugin(plugin_id)
            reactivated = True
        elif was_running:
            logger.warning(
                "Plugin %r updated to a subprocess-mode version: the re-activation "
                "is skipped (subprocess mode arrives with prompt 03-05)",
                plugin_id,
            )

        message = f"Plugin {plugin_id!r} updated to {new_version}"
        if downgrade:
            message += f" (downgrade from {old_version}, UPDATE-002)"
        logger.info("%s", message)
        return UpdateOutcome(
            plugin_id=plugin_id,
            status=_STATUS_UPDATED,
            old_version=old_version,
            new_version=new_version,
            downgrade=downgrade,
            stopped=stopped,
            reactivated=reactivated,
            unavailable_seconds=unavailable,
            message=message,
        )

    # ----------------------------------------------------------- helpers ----

    def _write_marker(self, plugin_id: str, folder: Path, manifest: Any, fingerprint: str) -> None:
        """Refresh the install marker (INSTALL-003: the only Core write in
        the plugin folder, under ``.orbit/``)."""
        try:
            write_install_marker(
                folder,
                InstallMarker(
                    plugin_id=plugin_id,
                    version=str(manifest.version),
                    folder_fingerprint=fingerprint,
                    installed_at=utc_now_iso(),
                ),
            )
        except InstallMarkerError as error:
            logger.error("Cannot refresh the install marker of %r: %s", plugin_id, error)


def marker_missing(folder: Path) -> bool:
    """Whether the install marker of ``folder`` is absent."""
    return read_install_marker(folder) is None


def _is_downgrade(old_version: str | None, new_version: str) -> bool:
    """SemVer comparison for UPDATE-002 (a ``None`` old version is not a
    downgrade)."""
    from orbit.core.manifest.model import SemVer

    if old_version is None:
        return False
    try:
        return SemVer.parse(new_version) < SemVer.parse(old_version)
    except ValueError:  # pragma: no cover - versions are schema-validated
        return False
