"""Installation pipeline (prompt 02-05, arch. 08 §3 to §7).

The pipeline turns a normalised, debounced folder change (``InstallationWatcher``)
into registry and lifecycle state, following the arch. 08 §3 flow:

    folder detected → manifest validation (prompt 02-01) → id unicity
    (prompt 02-02) → orbit/sdk compatibility → dependency resolution (§5)
    → registration (``Installed`` or ``InstalledInvalid`` with the cause)
    → auto-activation (default on, overridable per plugin through the
    configuration of prompt 01-04) or manual-activation wait.

Rules implemented here:

- **INSTALL-001** — no plugin code runs before the validation *and* the
  dependency preparation are complete (the loader of prompt 02-03 enforces
  the same order inside ``load``);
- **INSTALL-002** — the watcher only hands over stabilised folders
  (:mod:`~orbit.core.plugins.installation.debounce`);
- **INSTALL-003** — the Core writes inside a plugin folder under ``.orbit/``
  only (the install marker; the future venv will live in ``.orbit/venv/``);
- **RT-005** — a shared-environment dependency conflict blocks the
  installation with an explicit report (see ``dependencies.py``); the
  effective package installation is the deferred, user-driven extension
  point (SEC-005, phase 04);
- **LC-008 / DATA-001** — an uninstallation keeps the plugin data space
  (``data/plugins/<id>/`` untouched, state ``UninstalledData``); the purge is
  an explicit, separate action through the StorageManager (prompt 01-06);
- **LC-009** — changes concerning a plugin in transition never reach the
  pipeline: the watcher defers them (arch. 06 §7);
- **arch. 06 §6** — a folder disappearance wins over a running transition:
  the pipeline waits for the end of the in-flight transition and immediately
  applies the uninstallation.

The initial inventory (arch. 02 §4.1) runs the *same* pipeline without a
filesystem event: the watcher submits a synthetic ``dir.appeared`` per folder
present at startup, and :meth:`reconcile_missing_folders` applies the
uninstallation semantics to the registry rows whose folder vanished while
Orbit was off (the filesystem is the source of truth of the *presence*, the
internal base that of the *states*).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from orbit.core.config.manager import ConfigurationManager
from orbit.core.manifest.model import PluginManifest
from orbit.core.manifest.validation import InstalledInvalidCause, validate_manifest
from orbit.core.permissions.audit import AuditAction, AuditLog
from orbit.core.plugins.installation.archive import (
    InstallPreflightReport,
    PackageInfo,
    extract_archive_to_staging,
    inspect_archive,
)
from orbit.core.plugins.installation.debounce import (
    InstallMarker,
    InstallMarkerError,
    folder_fingerprint,
    utc_now_iso,
    write_install_marker,
)
from orbit.core.plugins.installation.dependencies import (
    DependencyReport,
    PackageIndex,
    SharedEnvDependencyChecker,
    SharedEnvPackageInstaller,
    VenvPreparationStep,
)
from orbit.core.plugins.installation.update import PluginUpdater, UpdateOutcome
from orbit.core.plugins.installation.venv import SubprocessVenvPreparationStep
from orbit.core.plugins.lifecycle.manager import LifecycleManager, LifecycleTransitionFailed
from orbit.core.plugins.loader.folder import PluginFolder, RawFolderState
from orbit.core.plugins.loader.loader import PluginLoader
from orbit.core.plugins.registry.registry import (
    PIPELINE_AUTHORITY,
    PluginErrorCause,
    PluginIdConflictError,
    PluginRegistry,
)
from orbit.core.plugins.registry.states import PluginState
from orbit.core.storage.errors import StoragePurgeNotConfirmedError
from orbit.core.storage.manager import StorageManager

__all__ = ["InstallationPipeline", "PipelineOutcome", "packages_fingerprint"]

logger = logging.getLogger("orbit.core.plugins.installation.pipeline")

#: Outcome kinds of the pipeline (administration view, prompt 02-06).
KIND_INSTALLED: Final[str] = "installed"
KIND_REJECTED: Final[str] = "rejected"
KIND_BLOCKED: Final[str] = "blocked"
KIND_REVALIDATED: Final[str] = "revalidated"
KIND_UPDATED: Final[str] = "updated"
KIND_UNINSTALLED: Final[str] = "uninstalled"
KIND_PURGED: Final[str] = "purged"
KIND_NOOP: Final[str] = "noop"
KIND_FAILED: Final[str] = "failed"

_CAUSE_KIND_DEPENDENCIES: Final[str] = "dependencies"
_CAUSE_KIND_INSTALLATION: Final[str] = "installation"
_CAUSE_KIND_VENV: Final[str] = "runtime"

# Seconds between two polls of an in-flight transition (arch. 06 §6: the
# watcher wins over a transition — the disappearance is applied as soon as
# the transition ends).
_TRANSITION_POLL_SECONDS: Final[float] = 0.05

_ = (PackageIndex, SharedEnvPackageInstaller)  # re-exported injection types


@dataclass(frozen=True)
class PipelineOutcome:
    """One processed folder change, as reported by the pipeline.

    Attributes:
        kind: ``installed`` (registered + maybe activated), ``rejected``
            (identifier conflict — the first registration wins), ``blocked``
            (``InstalledInvalid``: manifest, compatibility or dependency
            cause), ``revalidated`` (no reload), ``updated`` (replacement),
            ``uninstalled`` (data kept), ``purged``, ``noop`` (nothing to
            do), ``failed`` (the sequence failed; a stable state remains).
        plugin_id: Plugin concerned (``None`` for an unidentifiable folder).
        folder_name: Plugin folder name.
        resulting_state: Registry state after the change (``None`` when
            unchanged/absent).
        activated: The plugin was (re)activated by this change.
        message: Readable summary (cause/report included).
        details: Structured extras (dependency conflicts, validation issues,
            update measurements).
    """

    kind: str
    plugin_id: str | None = None
    folder_name: str | None = None
    resulting_state: str | None = None
    activated: bool = False
    message: str = ""
    details: dict[str, Any] = field(default_factory=dict)


class InstallationPipeline:
    """The installation pipeline of arch. 08 §3 to §7 (prompt 02-05).

    Not a :class:`~orbit.core.services.Service`: it owns no background work —
    it is the handler of the :class:`~orbit.core.plugins.installation.watcher.
    InstallationWatcher` (which *is* the registered component, started after
    the lifecycle manager) and the programmatic API the PluginManager
    (prompt 02-06) will expose for explicit installs/uninstalls/purges.

    Args:
        registry: The PluginRegistry (prompt 02-02).
        loader: The PluginLoader (prompt 02-03) — validation and load/unload
            mechanics; the LifecycleManager (prompt 02-04) alone drives the
            transitions.
        lifecycle: The LifecycleManager.
        storage: The StorageManager (prompt 01-06) — data-space provisioning
            (DEC-V17) and the explicit purge (DATA-001).
        configuration: Optional ConfigurationManager (prompt 01-04) — the
            ``[plugins] auto_activate`` default and the per-plugin
            ``[plugins.overrides.<id>] auto_activate`` override.
        dependency_checker: Shared-environment checker (injection point for
            tests; default: ``importlib.metadata`` introspection).
        package_installer: The SEC-005 extension point (v1: refuses
            everything; the pipeline never calls it automatically).
        venv_step: The subprocess venv step, executed here at installation
            time (prompt 03-05): ``SubprocessVenvPreparationStep`` by default.
    """

    def __init__(
        self,
        *,
        registry: PluginRegistry,
        loader: PluginLoader,
        lifecycle: LifecycleManager,
        storage: StorageManager,
        plugins_dir: Path,
        configuration: ConfigurationManager | None = None,
        dependency_checker: SharedEnvDependencyChecker | None = None,
        package_installer: SharedEnvPackageInstaller | None = None,
        venv_step: VenvPreparationStep | None = None,
        audit_log: AuditLog | None = None,
    ) -> None:
        self._registry = registry
        self._loader = loader
        self._lifecycle = lifecycle
        self._storage = storage
        self._plugins_dir = plugins_dir
        self._configuration = configuration
        #: OQ-04(b)/DEC-V22: the append-only journal receiving the installation
        #: fingerprint (folder content + declared packages). ``None`` keeps the
        #: pipeline usable without a permission layer (unit stacks); the
        #: bootstrap always wires it.
        self._audit_log = audit_log
        self._dependency_checker = (
            dependency_checker if dependency_checker is not None else SharedEnvDependencyChecker()
        )
        self._package_installer = (
            package_installer if package_installer is not None else SharedEnvPackageInstaller()
        )
        self._venv_step = venv_step if venv_step is not None else SubprocessVenvPreparationStep()
        self._grant_suspension_hook: Any = None
        self._updater = PluginUpdater(self)

    # ------------------------------------------------------- watcher handler --

    async def handle_change(self, change: Any) -> PipelineOutcome:
        """Handle one normalised, debounced watcher change (arch. 08 §2.2
        table). Imported lazily-typed: the watcher is the producer.

        Args:
            change: A :class:`~orbit.core.plugins.installation.watcher.
                NormalizedChange`.
        """
        from orbit.core.plugins.installation.watcher import NormalizedChangeType

        if change.change_type is NormalizedChangeType.DIR_DISAPPEARED:
            return await self._handle_disappearance(change.folder_path, change.folder_name)
        return await self._handle_present_folder(change.folder_path, change.folder_name)

    # ------------------------------------------------------------ public API --

    async def install_folder(self, folder: Path) -> PipelineOutcome:
        """Install (or re-reconcile) one plugin folder explicitly — the
        programmatic twin of a watcher ``dir.appeared`` (prompt 02-06 will
        expose it to the administration).

        Note:
            The caller is responsible for the folder stability (the watcher
            guarantees INSTALL-002 on its own path); the initial inventory
            goes through the watcher's synthetic changes for that reason.
        """
        return await self._handle_present_folder(folder, folder.name)

    async def uninstall(self, plugin_id: str) -> PipelineOutcome:
        """Explicit uninstallation (arch. 08 §6): stop if running, unload,
        remove the folder, withdraw from the registry, keep the data space
        (state ``UninstalledData``, LC-008/DATA-001).

        The authorisation grants are *suspended*, not deleted (arch. 08 §6) —
        the grant structure arrives with the AuthorizationRegistry (phase 05):
        the suspension is anchored here through the
        ``grant_suspension_hook`` of the wiring.
        """
        return await self._uninstall_registered(plugin_id, remove_folder=True)

    async def purge_data(self, plugin_id: str, *, confirmed: bool = False) -> PipelineOutcome:
        """Explicit, irreversible purge of the plugin data space (LC-008,
        DATA-001) — a **separate** action, never part of the uninstallation
        automatism; it requires the explicit ``confirmed=True`` decision of
        the calling code (the double UX confirmation arrives with the Core
        UI, phase 04)."""
        try:
            self._storage.purge(plugin_id, confirmed=confirmed)
        except StoragePurgeNotConfirmedError:
            raise
        except Exception as error:
            logger.error("Purge of the data space of %r failed: %s", plugin_id, error)
            return PipelineOutcome(
                kind=KIND_FAILED, plugin_id=plugin_id, message=f"Data purge failed: {error}"
            )
        record = self._registry.get(plugin_id)
        if record is not None and record.state is PluginState.UNINSTALLED_DATA:
            self._registry.unregister(plugin_id)
        logger.warning(
            "DATA-001: data space of plugin %r purged (explicit, confirmed action)",
            plugin_id,
        )
        return PipelineOutcome(
            kind=KIND_PURGED,
            plugin_id=plugin_id,
            message=f"Data space of plugin {plugin_id!r} purged (irreversible)",
        )

    # --------------------------------------------------- archive intake -----

    def preflight_archive(self, data: bytes) -> InstallPreflightReport:
        """SEC-005 report of an archive installation, **before acceptance**
        (UI 05 §2.3, CUI-505 — the extension point announced by prompt
        02-05). The archive is extracted to a temporary staging directory
        only: the plugins directory, the registry and the lifecycle are
        never touched.

        The report carries the manifest identity, the declared pip packages,
        the recommended permissions (suggestions, DEC-V11), the tools, the
        result of the five validation controls and the RT-005 dependency
        report. ``blocking`` is ``True`` when the installation must be
        refused (invalid manifest, RT-005 conflict) — never a partial
        installation (CUI-505).

        Raises:
            ArchiveError family: Unreadable, oversized or hostile archive;
            ManifestParseError: Manifest not normalisable (readable cause).
        """
        inspection = inspect_archive(data)
        manifest = inspection.manifest
        with tempfile.TemporaryDirectory(prefix="orbit-install-") as tmp:
            folder = extract_archive_to_staging(data, Path(tmp) / "staging")
            validation = validate_manifest(
                folder,
                known_plugin_ids=frozenset(
                    summary.plugin_id for summary in self._registry.list_summaries()
                ),
            )
            dependency = self.check_dependencies(manifest)

        packages = tuple(
            PackageInfo(name=package.name, version=package.version, optional=package.optional)
            for package in manifest.dependencies_packages
        )
        tools = tuple(
            capability.name for capability in manifest.capabilities if capability.kind == "tool"
        )
        capabilities = tuple(
            f"{capability.kind}:{capability.name}" for capability in manifest.capabilities
        )
        blocking = not validation.ok or not dependency.ok
        blocked_reason = ""
        if not validation.ok:
            blocked_reason = "; ".join(issue.message for issue in validation.issues)
        elif not dependency.ok:
            blocked_reason = dependency.warning or (
                dependency.conflicts[0].message() if dependency.conflicts else "dependency conflict"
            )
        return InstallPreflightReport(
            plugin_id=manifest.id,
            name=manifest.name,
            version=str(manifest.version),
            description=manifest.description,
            author=manifest.author,
            license=manifest.license,
            execution_mode=manifest.runtime.mode,
            sha256=inspection.sha256,
            packages=packages,
            recommended_permissions=manifest.recommended_permissions,
            recommended_tools=manifest.recommended_tools,
            tools=tools,
            capabilities=capabilities,
            manifest_valid=validation.ok,
            manifest_issues=tuple(issue.message for issue in validation.issues),
            dependencies_ok=dependency.ok,
            dependency_conflicts=tuple(conflict.message() for conflict in dependency.conflicts),
            packages_checked=dependency.packages_checked,
            dependency_warning=dependency.warning,
            blocking=blocking,
            blocked_reason=blocked_reason,
        )

    async def install_archive(self, data: bytes) -> PipelineOutcome:
        """Install a plugin from an archive (DEC-V21: raw folder + zip
        import v1) through the **same** pipeline as a folder drop (same
        validation, same RT-005 report, same auto-activation policy).

        Sequence: preflight checks (archive intake + full validation +
        dependencies) on a temporary staging directory → move the validated
        folder into the plugins directory → ``install_folder`` (registration
        + maybe activation). Any blocking check aborts **before** the move:
        never a partial installation (CUI-505, RT-005).
        """
        try:
            report = self.preflight_archive(data)
        except Exception as error:  # archive intake, manifest parse, staging I/O
            logger.warning("Archive installation refused: %s", error)
            return PipelineOutcome(kind=KIND_REJECTED, message=str(error))
        if report.blocking:
            return PipelineOutcome(
                kind=KIND_BLOCKED,
                plugin_id=report.plugin_id,
                resulting_state=PluginState.INSTALLED_INVALID.value,
                message=f"Installation blocked: {report.blocked_reason}",
                details={
                    "conflicts": list(report.dependency_conflicts),
                    "manifest_issues": list(report.manifest_issues),
                    "sha256": report.sha256,
                },
            )
        destination = self._plugins_dir / report.plugin_id
        if destination.exists():
            return PipelineOutcome(
                kind=KIND_REJECTED,
                plugin_id=report.plugin_id,
                message=(
                    f"A folder named {report.plugin_id!r} already exists in the "
                    "plugins directory (identifier conflict — MANIFEST-002)."
                ),
            )
        with tempfile.TemporaryDirectory(prefix="orbit-install-") as tmp:
            staging = Path(tmp) / "staging"
            folder = extract_archive_to_staging(data, staging)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(folder), destination)
        logger.info(
            "Archive installed: plugin=%s sha256=%s (DEC-V22 fingerprint)",
            report.plugin_id,
            report.sha256,
        )
        return await self._handle_present_folder(
            destination, destination.name, source="archive", archive_sha256=report.sha256
        )

    async def run_initial_inventory(self) -> list[PipelineOutcome]:
        """Initial inventory of the folders present at startup (arch. 02
        §4.1, prompt 02-05 task 9): the *same* pipeline on synthetic
        changes — no filesystem event — plus the reconciliation of the
        registry rows whose folder disappeared while Orbit was off."""
        outcomes = await self.reconcile_missing_folders()
        if self._plugins_dir.is_dir():
            for entry in sorted(self._plugins_dir.iterdir()):
                if entry.name.startswith(".") or not entry.is_dir():
                    continue
                outcomes.append(await self._handle_present_folder(entry, entry.name))
        return outcomes

    async def reconcile_missing_folders(self) -> list[PipelineOutcome]:
        """Apply the uninstallation semantics to the registered plugins whose
        folder is gone (presence is owned by the filesystem, arch. 08 §1)."""
        outcomes: list[PipelineOutcome] = []
        for summary in self._registry.list_summaries():
            if summary.folder_path is None or summary.state == PluginState.UNINSTALLED_DATA.value:
                continue
            folder = Path(summary.folder_path)
            if not folder.is_dir():
                outcomes.append(await self._handle_disappearance(folder, summary.plugin_id))
        return outcomes

    # ------------------------------------------------------------ internals ----

    @property
    def plugins_dir(self) -> Path:
        """The plugins directory watched by the pipeline (single root,
        arch. 08 §4)."""
        return self._plugins_dir

    @property
    def registry(self) -> PluginRegistry:
        """The wired PluginRegistry (updater/02-06 access)."""
        return self._registry

    @property
    def lifecycle(self) -> LifecycleManager:
        """The wired LifecycleManager (updater/02-06 access)."""
        return self._lifecycle

    @property
    def loader(self) -> PluginLoader:
        """The wired PluginLoader (updater/02-06 access)."""
        return self._loader

    # ------------------------------------------------- present-folder path --

    async def _handle_present_folder(
        self,
        folder: Path,
        folder_name: str,
        *,
        source: str = "folder",
        archive_sha256: str | None = None,
    ) -> PipelineOutcome:
        """A present (stable) folder: fresh install, reconciliation of an
        existing registration, or tombstone clearing + reinstall."""
        if not folder.is_dir():
            return PipelineOutcome(
                kind=KIND_NOOP,
                folder_name=folder_name,
                message=f"Folder {folder_name!r} vanished before processing",
            )
        record = self._find_record(folder)
        if record is None:
            return await self._install_new(folder, source=source, archive_sha256=archive_sha256)
        if record.state is PluginState.UNINSTALLED_DATA:
            # Reinstallation over the tombstone (arch. 06 §5): the id is the
            # plugin's own — it must not count as a MANIFEST-002 conflict.
            return await self._install_new(
                folder,
                exclude_id=record.plugin_id,
                source=source,
                archive_sha256=archive_sha256,
            )
        registered_path = record.folder_path
        if (
            registered_path is not None
            and Path(registered_path) != folder
            and Path(registered_path).is_dir()
        ):
            # Duplicate identifier: the registered plugin still owns its own
            # folder — this one is rejected, the first registration wins
            # (arch. 08 §8).
            message = (
                f"Folder {folder.name!r} declares the identifier {record.plugin_id!r} "
                f"already registered from {registered_path!r}: rejected (the first "
                "registration wins)"
            )
            logger.warning("%s", message)
            return PipelineOutcome(
                kind=KIND_REJECTED,
                plugin_id=record.plugin_id,
                folder_name=folder.name,
                message=message,
            )
        return await self._reconcile(record, folder)

    async def _install_new(
        self,
        folder: Path,
        *,
        exclude_id: str | None = None,
        source: str = "folder",
        archive_sha256: str | None = None,
    ) -> PipelineOutcome:
        """Fresh installation of an unknown folder (arch. 08 §3 flow).

        ``exclude_id`` excludes the plugin's own id from the MANIFEST-002
        unicity check (reinstallation over a tombstone)."""
        validation = self._loader.validate_manifest(
            self._folder_view(folder), exclude_id=exclude_id
        )
        if not validation.ok or validation.manifest is None:
            return self._register_invalid_folder(folder, validation)
        manifest = validation.manifest
        return await self._register_and_maybe_activate(
            manifest,
            folder,
            fresh=True,
            source=source,
            archive_sha256=archive_sha256,
        )

    async def _register_and_maybe_activate(
        self,
        manifest: PluginManifest,
        folder: Path,
        *,
        fresh: bool,
        source: str = "folder",
        archive_sha256: str | None = None,
    ) -> PipelineOutcome:
        """Tail of the arch. 08 §3 flow: dependencies → registration →
        auto-activation."""
        plugin_id = manifest.id
        mode = manifest.runtime.mode

        # Tombstone clearing: reinstalling over UninstalledData re-uses the
        # identifier (arch. 06 §5); the old data space is re-adopted by the
        # StorageManager (idempotent provisioning).
        existing = self._registry.get(plugin_id)
        if existing is not None and existing.state is PluginState.UNINSTALLED_DATA:
            self._registry.unregister(plugin_id)

        venv_fingerprint: str | None = None
        if mode == "subprocess":
            # arch. 08 §5 subprocess row: dedicated venv, prepared here at
            # installation time (never by a permanent Core component), and
            # replayable. No shared-environment verification applies.
            result = await self._venv_step.prepare(manifest, folder)
            logger.info("Plugin %r (subprocess): venv step: %s", plugin_id, result.message)
            if not result.wired or not result.ok:
                return self._block_on_venv(manifest, folder, result, fresh=fresh)
            venv_fingerprint = result.fingerprint
        else:
            report = self.check_dependencies(manifest)
            if not report.ok:
                return self._block_on_dependencies(manifest, folder, report, fresh=fresh)

        fingerprint = folder_fingerprint(folder)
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
            logger.error("Installation of %r aborted: %s", plugin_id, error)
            return PipelineOutcome(
                kind=KIND_FAILED,
                plugin_id=plugin_id,
                folder_name=folder.name,
                message=f"Install marker could not be written: {error}",
            )
        try:
            self.provision_data_space(plugin_id)
        except Exception as error:
            logger.error("Installation of %r aborted: %s", plugin_id, error)
            return PipelineOutcome(
                kind=KIND_FAILED,
                plugin_id=plugin_id,
                folder_name=folder.name,
                message=f"Data space provisioning failed: {error}",
            )
        try:
            summary = self._registry.register_installed(
                plugin_id=plugin_id,
                name=manifest.name,
                version=str(manifest.version),
                execution_mode=mode,
                folder_path=str(folder),
                folder_fingerprint=fingerprint,
            )
        except PluginIdConflictError as error:
            # arch. 08 §8: two folders, same id — the first registration
            # wins, the second is rejected with the explicit cause.
            logger.warning("Folder %r rejected: %s", folder.name, error)
            return PipelineOutcome(
                kind=KIND_REJECTED,
                plugin_id=plugin_id,
                folder_name=folder.name,
                message=str(error),
            )

        activated = False
        message = f"Plugin {plugin_id!r} installed ({summary.state})"
        if mode == "subprocess" and self._auto_activate_for(plugin_id):
            if await self._activate_plugin(plugin_id):
                activated = True
                message = f"Plugin {plugin_id!r} installed and activated (subprocess)"
            else:
                message = (
                    f"Plugin {plugin_id!r} installed; subprocess activation failed "
                    "(see the plugin failure cause)"
                )
        elif self._auto_activate_for(plugin_id):
            if await self._activate_plugin(plugin_id):
                activated = True
                message = f"Plugin {plugin_id!r} installed and activated"
            else:
                message = (
                    f"Plugin {plugin_id!r} installed; activation failed "
                    "(see the plugin failure cause)"
                )
        else:
            message = f"Plugin {plugin_id!r} installed (waiting for a manual activation)"
        final_record = self._registry.get(plugin_id)
        self._audit_installation(
            manifest=manifest,
            folder=folder,
            folder_digest=fingerprint,
            state=final_record.state.value if final_record is not None else None,
            activated=activated,
            source=source,
            archive_sha256=archive_sha256,
            venv_fingerprint=venv_fingerprint,
        )
        return PipelineOutcome(
            kind=KIND_INSTALLED,
            plugin_id=plugin_id,
            folder_name=folder.name,
            resulting_state=final_record.state.value if final_record is not None else None,
            activated=activated,
            message=message,
        )

    def _audit_installation(
        self,
        *,
        manifest: PluginManifest,
        folder: Path,
        folder_digest: str,
        state: str | None,
        activated: bool,
        source: str,
        archive_sha256: str | None,
        venv_fingerprint: str | None,
    ) -> None:
        """Journal the installation fingerprint (OQ-04(b), DEC-V22, 17 §6).

        The entry records **what was installed**: the SHA-256 of the installed
        folder content, the digest of the declared pip package set (and, for a
        subprocess plugin, the venv requirements fingerprint), the archive
        digest when the installation came from an archive. This is
        **traceability, not authenticity**: a fingerprint detects a change
        after the fact; it proves nothing about the publisher (editor
        signatures are the v2 decision).

        An audit write failure is logged and never rolls back a completed
        installation (the folder and the registry row are already the
        truth); the failure is visible in the Core logs.
        """
        audit = self._audit_log
        if audit is None:
            logger.debug(
                "Installation of %r: no AuditLog wired, fingerprint not journalised",
                manifest.id,
            )
            return
        packages = tuple(
            (package.name, package.version, bool(package.optional))
            for package in manifest.dependencies_packages
        )
        details: dict[str, Any] = {
            "version": str(manifest.version),
            "execution_mode": manifest.runtime.mode,
            "source": source,
            "state": state,
            "activated": activated,
            "folder_fingerprint": folder_digest,
            "packages_fingerprint": packages_fingerprint(packages),
            "packages": [
                f"{name}{(' ' + version) if version else ''}" + (" (optional)" if optional else "")
                for name, version, optional in packages
            ],
            "package_count": len(packages),
            "venv_fingerprint": venv_fingerprint,
            "archive_sha256": archive_sha256,
            "provenance": "sha256-fingerprint-only (OQ-04/DEC-V22): traceability, not authenticity",
        }
        try:
            audit.append(
                principal="core",
                object=f"plugin:{manifest.id}",
                action=AuditAction.PLUGIN_INSTALLED,
                result="installed",
                details=details,
            )
        except Exception:
            logger.exception(
                "Cannot journal the installation fingerprint of %r (DEC-V22)",
                manifest.id,
            )

    def _register_invalid_folder(self, folder: Path, validation: Any) -> PipelineOutcome:
        """Register an invalid folder ``InstalledInvalid`` with the displayed
        cause (arch. 08 §3 first branch); an id already registered rejects
        the folder outright (arch. 08 §8 — the first one wins)."""
        cause = validation.installed_invalid_cause()
        plugin_id, name, version, mode = self._probe_identity(folder)
        try:
            self._registry.register_installed_invalid(
                plugin_id=plugin_id,
                name=name,
                version=version,
                execution_mode=mode,
                folder_path=str(folder),
                folder_fingerprint=None,
                cause=cause,
            )
        except PluginIdConflictError as error:
            logger.warning("Folder %r rejected: %s", folder.name, error)
            return PipelineOutcome(
                kind=KIND_REJECTED,
                plugin_id=plugin_id,
                folder_name=folder.name,
                message=str(error),
            )
        message = (
            f"Folder {folder.name!r} registered invalid: "
            f"{cause.message if cause else 'unknown cause'}"
        )
        logger.warning("%s", message)
        return PipelineOutcome(
            kind=KIND_BLOCKED,
            plugin_id=plugin_id,
            folder_name=folder.name,
            resulting_state=PluginState.INSTALLED_INVALID.value,
            message=message,
            details={"cause": cause.model_dump(mode="json") if cause else {}},
        )

    def _block_on_venv(
        self,
        manifest: PluginManifest,
        folder: Path,
        result: Any,
        *,
        fresh: bool,
    ) -> PipelineOutcome:
        """INSTALL-001/08 §8: a failed venv preparation blocks installation.

        The plugin is registered ``InstalledInvalid`` with a **runtime** cause
        and no plugin code is imported or executed. Only the ``.orbit/`` space
        of the plugin folder may have been touched (INSTALL-003).
        """
        plugin_id = manifest.id
        message = result.message or "Dedicated venv preparation failed"
        cause = InstalledInvalidCause(
            control=_CAUSE_KIND_VENV,
            field="runtime.mode",
            message=message,
            details={
                "mode": manifest.runtime.mode,
                "cause": result.cause,
                "venv_path": result.venv_path,
                "wired": result.wired,
            },
            detected_at=utc_now_iso(),
        )
        if fresh:
            try:
                self._registry.register_installed_invalid(
                    plugin_id=plugin_id,
                    name=manifest.name,
                    version=str(manifest.version),
                    execution_mode=manifest.runtime.mode,
                    folder_path=str(folder),
                    folder_fingerprint=None,
                    cause=cause,
                )
            except PluginIdConflictError as error:
                logger.warning("Folder %r rejected: %s", folder.name, error)
                return PipelineOutcome(
                    kind=KIND_REJECTED,
                    plugin_id=plugin_id,
                    folder_name=folder.name,
                    message=str(error),
                )
        else:
            try:
                self._registry.record_invalidated(
                    plugin_id, authority=PIPELINE_AUTHORITY, cause=cause
                )
            except Exception:  # pragma: no cover - defensive
                logger.error("Cannot persist the venv block of %r: %s", plugin_id, message)
        logger.error("Installation of %r blocked (runtime): %s", plugin_id, message)
        return PipelineOutcome(
            kind=KIND_BLOCKED,
            plugin_id=plugin_id,
            folder_name=folder.name,
            resulting_state=PluginState.INSTALLED_INVALID.value,
            message=f"Installation blocked (runtime venv): {message}",
            details={"cause": cause.model_dump(mode="json")},
        )

    def _block_on_dependencies(
        self,
        manifest: PluginManifest,
        folder: Path,
        report: DependencyReport,
        *,
        fresh: bool,
    ) -> PipelineOutcome:
        """RT-005: a shared-environment dependency conflict blocks the
        installation with an explicit report (package, requirement, installed
        version, plugin). The packages are **never installed here**: the
        user-driven installation is the SEC-005 extension point (phase 04)."""
        plugin_id = manifest.id
        first = report.conflicts[0].message() if report.conflicts else "dependency conflict"
        cause = InstalledInvalidCause(
            control=_CAUSE_KIND_DEPENDENCIES,
            field="dependencies.packages",
            message=first,
            details={
                "conflicts": [conflict.message() for conflict in report.conflicts],
                "packages_checked": list(report.packages_checked),
                "extension_point": SharedEnvPackageInstaller.NOT_WIRED,
            },
            detected_at=utc_now_iso(),
        )
        if fresh:
            try:
                self._registry.register_installed_invalid(
                    plugin_id=plugin_id,
                    name=manifest.name,
                    version=str(manifest.version),
                    execution_mode=manifest.runtime.mode,
                    folder_path=str(folder),
                    folder_fingerprint=None,
                    cause=cause,
                )
            except PluginIdConflictError as error:
                logger.warning("Folder %r rejected: %s", folder.name, error)
                return PipelineOutcome(
                    kind=KIND_REJECTED,
                    plugin_id=plugin_id,
                    folder_name=folder.name,
                    message=str(error),
                )
        else:
            try:
                self._registry.record_invalidated(
                    plugin_id, authority=PIPELINE_AUTHORITY, cause=cause
                )
            except Exception as error:  # pragma: no cover - defensive
                logger.error("Cannot persist the dependency block of %r: %s", plugin_id, error)
        logger.error("Installation of %r blocked (RT-005): %s", plugin_id, first)
        return PipelineOutcome(
            kind=KIND_BLOCKED,
            plugin_id=plugin_id,
            folder_name=folder.name,
            resulting_state=PluginState.INSTALLED_INVALID.value,
            message=f"Installation blocked (RT-005): {first}",
            details={
                "conflicts": [conflict.message() for conflict in report.conflicts],
                "extension_point": SharedEnvPackageInstaller.NOT_WIRED,
            },
        )

    # ------------------------------------------------------ reconciliation --

    async def _reconcile(self, record: Any, folder: Path) -> PipelineOutcome:
        """A change on the folder of a registered plugin: re-validation, and
        an update by replacement when the content effectively changed
        (delegated to :mod:`orbit.core.plugins.installation.update`)."""
        fingerprint = folder_fingerprint(folder)
        validation = self._loader.validate_manifest(
            self._folder_view(folder), exclude_id=record.plugin_id
        )
        outcome = await self._updater.apply_folder_change(
            record, folder, validation, fingerprint=fingerprint
        )
        kind_map = {
            "updated": KIND_UPDATED,
            "revalidated": KIND_REVALIDATED,
            "invalid": KIND_BLOCKED,
            "failed": KIND_FAILED,
        }
        resulting_state = self._registry.get(record.plugin_id)
        activated = outcome.reactivated
        message = outcome.message
        if (
            resulting_state is not None
            and resulting_state.state is PluginState.ACTIVE
            and self._loader.get_loaded(record.plugin_id) is None
            and not self._lifecycle.is_transition_in_progress(record.plugin_id)
        ):
            # Post-restart ghost (prompt 02-06 task 5, arch. 06 §7): the
            # registry persisted 'active' across an Orbit restart but
            # nothing is loaded — reconcile to the documented "re-activated
            # according to the auto-activation policy" behaviour instead of
            # leaving a ghost active plugin.
            restart_activated, restart_message = await self._reactivate_after_restart(
                record.plugin_id
            )
            activated = activated or restart_activated
            message = f"{outcome.message}; {restart_message}"
            resulting_state = self._registry.get(record.plugin_id)
        return PipelineOutcome(
            kind=kind_map.get(outcome.status, KIND_FAILED),
            plugin_id=outcome.plugin_id,
            folder_name=folder.name,
            resulting_state=(resulting_state.state.value if resulting_state is not None else None),
            activated=activated,
            message=message,
            details={**outcome.details, "update": _update_outcome_dict(outcome)},
        )

    async def _reactivate_after_restart(self, plugin_id: str) -> tuple[bool, str]:
        """Reconcile a post-restart ``Active`` registry row whose code is not
        loaded (arch. 06 §7): the truthful ``Installed`` state is restored
        first (the only LifecycleManager-driven Active → Installed edge), then
        the plugin is re-activated when the auto-activation policy allows it
        — the same policy as at installation (install ≠ activation, DEC-V10).
        """
        if not await self._stop_plugin(plugin_id):
            return False, (
                f"Plugin {plugin_id!r} was persisted 'active' across a restart but "
                "could not be reconciled (see the journalised cause)"
            )
        if not self._auto_activate_for(plugin_id):
            logger.info(
                "Plugin %r was persisted 'active' across a restart; the auto-activation "
                "policy is off: left 'installed' (activate manually)",
                plugin_id,
            )
            return False, (
                f"Plugin {plugin_id!r} was persisted 'active' but the auto-activation "
                "policy is off: left 'installed' (activate manually)"
            )
        if await self._activate_plugin(plugin_id):
            logger.info("Plugin %r re-activated at startup (auto-activation policy)", plugin_id)
            return True, f"Plugin {plugin_id!r} re-activated at startup (auto-activation policy)"
        return False, (
            f"Plugin {plugin_id!r} failed to re-activate at startup (see the plugin failure cause)"
        )

    # ------------------------------------------------------- disappearance --

    async def _handle_disappearance(self, folder: Path, folder_name: str) -> PipelineOutcome:
        """Folder removed (watcher) — the implicit uninstallation of arch. 08
        §6: stop if running, withdraw from the registry, keep the data."""
        record = self._find_record(folder)
        if record is None:
            return PipelineOutcome(
                kind=KIND_NOOP,
                folder_name=folder_name,
                message=f"Removed folder {folder_name!r} was not registered",
            )
        if record.state is PluginState.UNINSTALLED_DATA:
            return PipelineOutcome(
                kind=KIND_NOOP,
                plugin_id=record.plugin_id,
                folder_name=folder_name,
                message="Plugin already uninstalled (data kept)",
            )
        return await self._uninstall_registered(record.plugin_id, remove_folder=False)

    async def _uninstall_registered(
        self, plugin_id: str, *, remove_folder: bool
    ) -> PipelineOutcome:
        """Common uninstallation sequence (arch. 08 §6): wait for any
        in-flight transition (arch. 06 §6 — the watcher wins), stop if
        running, remove the folder when explicit, withdraw from the registry,
        keep the data (``UninstalledData``)."""
        record = self._registry.get(plugin_id)
        if record is None:
            return PipelineOutcome(
                kind=KIND_NOOP,
                plugin_id=plugin_id,
                message=f"Unknown plugin {plugin_id!r}: nothing to uninstall",
            )
        if record.state is PluginState.UNINSTALLED_DATA and not remove_folder:
            return PipelineOutcome(
                kind=KIND_NOOP,
                plugin_id=plugin_id,
                message="Plugin already uninstalled (data kept)",
            )
        folder = Path(record.folder_path) if record.folder_path else None

        # arch. 06 §6: a removal during a transition has priority — the
        # transition is awaited to its end, then the uninstallation applies
        # immediately (the data/grants end in the documented state).
        await self._wait_transition_end(plugin_id)
        # Re-read the record: the awaited transition may have changed the
        # state (e.g. an activation completed 'active' while the removal was
        # pending — the plugin must then be stopped, never left loaded).
        record = self._registry.get(plugin_id)
        if record is None:
            return PipelineOutcome(
                kind=KIND_NOOP,
                plugin_id=plugin_id,
                message=f"Plugin {plugin_id!r} left the registry during the transition",
            )
        if record.state in (PluginState.ACTIVE, PluginState.PAUSED):
            await self._stop_plugin(plugin_id)

        if remove_folder and folder is not None and folder.is_dir():
            try:
                shutil.rmtree(folder)
            except OSError as error:
                logger.error("Cannot remove the folder of plugin %r: %s", plugin_id, error)
                return PipelineOutcome(
                    kind=KIND_FAILED,
                    plugin_id=plugin_id,
                    message=f"Folder removal failed: {error}",
                )

        # Grants: suspended, not deleted (arch. 08 §6) — the structure
        # arrives with the AuthorizationRegistry (phase 05); the hook is the
        # anchoring point, wired by prompt 02-06.
        if self._grant_suspension_hook is not None:
            self._grant_suspension_hook(plugin_id)
        else:
            logger.debug(
                "Grants of plugin %r: suspension anchored (AuthorizationRegistry, "
                "phase 05 — no grant structure yet)",
                plugin_id,
            )
        self._registry.unregister(plugin_id)
        cause = PluginErrorCause(
            kind=_CAUSE_KIND_INSTALLATION,
            message=(
                f"Plugin {plugin_id!r} uninstalled: folder removed, data space "
                "kept (data/plugins/<id>/ — LC-008/DATA-001); the explicit purge "
                "is a separate action (StorageManager)"
            ),
            details={"removed_folder": remove_folder},
            detected_at=utc_now_iso(),
        )
        self._registry.register_uninstalled_data(
            plugin_id=plugin_id,
            name=record.name,
            version=record.version,
            execution_mode=record.execution_mode,
            cause=cause,
            authority=PIPELINE_AUTHORITY,
        )
        logger.info(
            "Plugin %r uninstalled (folder removed=%s, data kept: %s)",
            plugin_id,
            remove_folder,
            self._storage.paths.plugins_data_dir / plugin_id,
        )
        return PipelineOutcome(
            kind=KIND_UNINSTALLED,
            plugin_id=plugin_id,
            folder_name=folder.name if folder is not None else None,
            resulting_state=PluginState.UNINSTALLED_DATA.value,
            message=(
                f"Plugin {plugin_id!r} uninstalled — data space kept "
                "(purge is a separate, explicit action)"
            ),
        )

    # -------------------------------------------------------------- helpers --

    @property
    def grant_suspension_hook(self) -> Any:
        """The phase-05 anchoring callback for the grant suspension at
        uninstallation (``None`` until wired)."""
        return self._grant_suspension_hook

    @grant_suspension_hook.setter
    def grant_suspension_hook(self, hook: Any) -> None:
        self._grant_suspension_hook = hook

    async def _wait_transition_end(self, plugin_id: str) -> None:
        """Wait for the end of an in-flight transition (arch. 06 §6: the
        watcher wins over the transition — the change applies right after)."""
        while self._lifecycle.is_transition_in_progress(plugin_id):
            await asyncio.sleep(_TRANSITION_POLL_SECONDS)

    async def _stop_plugin(self, plugin_id: str) -> bool:
        """Graceful stop through the LifecycleManager (the only transition
        driver, LC-002). Returns ``True`` when the plugin reached a stopped
        state; a failed stop leaves the documented ``Failed`` state."""
        try:
            await self._lifecycle.request_transition(plugin_id, PluginState.INSTALLED).result()
            return True
        except LifecycleTransitionFailed as error:
            logger.warning(
                "Stop of plugin %r failed during a pipeline operation: %s", plugin_id, error
            )
            return False

    async def _activate_plugin(self, plugin_id: str) -> bool:
        """Activation through the LifecycleManager (auto-activation or
        update re-activation). A failure leaves the plugin in the documented
        stable ``Failed`` state (prompt 02-04) — reported, never swallowed."""
        try:
            await self._lifecycle.request_transition(plugin_id, PluginState.ACTIVE).result()
            return True
        except LifecycleTransitionFailed as error:
            logger.warning("Activation of plugin %r failed: %s", plugin_id, error)
            return False

    def check_dependencies(self, manifest: PluginManifest) -> DependencyReport:
        """Shared-environment verification of ``dependencies.packages``
        (in-process plugins; introspection only — never an installation)."""
        return self._dependency_checker.check(manifest)

    def provision_data_space(self, plugin_id: str) -> Any:
        """Provision (or adopt) the durable data space of the plugin
        (STOR-001, DEC-V17: the data exist as soon as the plugin is
        installed and survive the folder removal)."""
        return self._storage.provision(plugin_id)

    def _auto_activate_for(self, plugin_id: str) -> bool:
        """Auto-activation policy (arch. 06 §7): the global ``[plugins]
        auto_activate`` default, overridden per plugin by the Core-reserved
        ``[plugins.overrides.<id>] auto_activate`` (mechanism of 01-04)."""
        if self._configuration is None:
            return True
        config = self._configuration.get_global()
        override = config.plugins.overrides.get(plugin_id)
        if override is not None and override.auto_activate is not None:
            return override.auto_activate
        return config.plugins.auto_activate

    def _find_record(self, folder: Path) -> Any:
        """The registered plugin owning ``folder`` (manifest identity first,
        then the folder reference for a folder whose manifest is unreadable
        or whose id differs from the registration). A tombstone row
        (``UninstalledData``) is returned as-is: the caller decides —
        reinstallation for a present folder, no-op for a disappearance."""
        plugin_id = self._probe_identity(folder)[0]
        record = self._registry.get(plugin_id)
        if record is not None:
            return record
        for summary in self._registry.list_summaries():
            if summary.folder_path is not None and Path(summary.folder_path) == folder:
                return self._registry.get(summary.plugin_id)
        return None

    def _probe_identity(self, folder: Path) -> tuple[str, str | None, str | None, str]:
        """Best-effort identity of a folder: manifest ``id``/``name``/
        ``version``/``mode`` when parseable, folder-derived fallbacks
        otherwise (an invalid manifest is still registrable
        ``InstalledInvalid`` with a readable cause)."""
        from orbit.core.manifest.parser import ManifestParseError, parse_manifest_text

        fallback = folder.name
        manifest_path = folder / "orbit.plugin.yaml"
        if not manifest_path.is_file():
            return fallback, None, None, "in-process"
        try:
            data = parse_manifest_text(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ManifestParseError):
            return fallback, None, None, "in-process"
        if not isinstance(data, dict):
            return fallback, None, None, "in-process"
        raw_id = data.get("id")
        plugin_id = raw_id if isinstance(raw_id, str) else fallback
        raw_name = data.get("name")
        name = raw_name if isinstance(raw_name, str) else None
        raw_version = data.get("version")
        version = raw_version if isinstance(raw_version, str) else None
        runtime = data.get("runtime")
        raw_mode = runtime.get("mode", "in-process") if isinstance(runtime, dict) else None
        mode = raw_mode if isinstance(raw_mode, str) else "in-process"
        return plugin_id, name, version, mode

    @staticmethod
    def _folder_view(folder: Path) -> PluginFolder:
        """Wrap a folder into the scanned-folder view (loader mechanics)."""
        return PluginFolder(
            path=folder,
            name=folder.name,
            manifest_present=(folder / "orbit.plugin.yaml").is_file(),
            install_marker_present=(folder / ".orbit" / "install-state.json").is_file(),
            raw_state=RawFolderState.READY,
            execution_mode=None,
            cause=None,
        )


def packages_fingerprint(packages: tuple[tuple[str, str | None, bool], ...]) -> str:
    """SHA-256 of a declared package set (OQ-04(b), DEC-V22).

    The digest covers the package names, their declared version specs and the
    optional flag, in a stable canonical order: it identifies **the declared
    dependency set**, not the downloaded wheels (a wheel hash would require
    the package installation step, deferred to the SEC-005 user decision).
    """
    payload = json.dumps(
        [[name, version, optional] for name, version, optional in sorted(packages)],
        separators=(",", ":"),
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _update_outcome_dict(outcome: UpdateOutcome) -> dict[str, Any]:
    """JSON-ready projection of an update outcome (diagnostics, 02-06)."""
    return {
        "status": outcome.status,
        "old_version": outcome.old_version,
        "new_version": outcome.new_version,
        "downgrade": outcome.downgrade,
        "stopped": outcome.stopped,
        "reactivated": outcome.reactivated,
        "unavailable_seconds": outcome.unavailable_seconds,
    }
