"""PluginLoader — controlled loading of plugin code (prompt 02-03, arch. 03
§1 ``IPluginLoader``, arch. 06 §3.1 Load step).

The loader detects, validates, imports and instantiates the plugins; it
**never starts their logic** (LifecycleManager, prompt 02-04) and never
knows their business content (CORE-001). Responsibilities and bounds:

- **scan** (arch. 08 §4): :meth:`PluginLoader.scan_directory` lists the
  plugin folders of the plugins directory with their raw state and causes;
- **validation before anything else** (INSTALL-001): :meth:`PluginLoader.
  validate_manifest` runs the five controls of prompt 02-01; ``load``
  re-runs them and refuses to import when they fail — a trap module that
  raises or writes at import is never imported for an invalid manifest;
- **controlled import** (prompt 02-03 §5.3): the entry module is imported
  in an isolated per-plugin/per-version namespace (see the sibling module
  ``orbit.core.plugins.loader.import``), with PLUGIN-CLS-005 side-effect
  detection (diagnostic, SHOULD: import continues, signal journalised);
- **single factory call** (PLUGIN-CLS-001): the factory symbol is resolved
  then called exactly once per living plugin; a second ``load`` of an
  already-loaded plugin is refused with a structured cause;
- **unload** (arch. 06 §3.2): the plugin's ``sys.modules`` entries are
  removed and the loader's references invalidated; residual references
  (alive threads inventoried at import, untracked plugin modules) mark the
  unload **partial** and journalise an incident recommending an Orbit
  restart or the subprocess mode — the documented Python limitation is
  implemented as-is, never worked around.

State mutations (CORE-002, LC-002) are **not** performed here: the loader
reports structured causes and results; persisting the plugin states into
the :class:`~orbit.core.plugins.registry.registry.PluginRegistry` and
running the lifecycle transitions belong to the installation pipeline
(prompt 02-05) and the LifecycleManager (prompt 02-04), the only holder of
the registry's mutation authority. The loader only reads the registry
(known plugin ids for the unicity control) when one is wired.

Module note: the sibling module is named ``import.py`` (prompt 02-03 §7
layout); ``import`` being a Python keyword, it is loaded below through
``importlib.import_module`` — an ``import``/``from`` statement cannot name
it.
"""

from __future__ import annotations

import importlib
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from orbit.core.manifest.model import PluginManifest
from orbit.core.manifest.validation import (
    DEFAULT_CORE_VERSION,
    DEFAULT_SDK_VERSION,
    ManifestValidation,
    validate_manifest,
)
from orbit.core.plugins.loader.folder import PluginFolder, RawFolderState, scan_plugin_folders
from orbit.core.plugins.loader.loaded import (
    LoadedPlugin,
    LoadedState,
    LoadFailureCause,
    LoadFailureKind,
)
from orbit.core.plugins.registry.registry import PluginRegistry
from orbit.core.services import Service
from orbit.core.ui.version import ORBIT_UI_MAJOR, ORBIT_UI_VERSION

#: The keyword-named sibling module, reachable only dynamically.
_import_api: Final[Any] = importlib.import_module("orbit.core.plugins.loader.import")

logger = logging.getLogger("orbit.core.plugins.loader")

_SERVICE_NAME: Final[str] = "plugin-loader"

#: Explicit cause of a load attempt for a subprocess-mode plugin (prompt
#: 02-03 §12: a cause, never a crash — the RuntimeManager owns it in 03-05).
CAUSE_SUBPROCESS_MODE: Final[str] = (
    "subprocess-mode plugins are never loaded in-process (RT-002): the Core "
    "delegates their execution to the RuntimeManager and the SDK Host Agent "
    "over orbit.ipc/1"
)


# --- Errors -------------------------------------------------------------------


class PluginLoaderError(RuntimeError):
    """Base class of the PluginLoader errors."""


class PluginLoadError(PluginLoaderError):
    """A load failed; carries the structured :class:`LoadFailureCause`.

    The underlying exception (import error, factory exception) is kept as
    ``__cause__`` for logging, never propagated raw (prompt 02-03 §5.3/§5.5).
    """

    def __init__(self, cause: LoadFailureCause) -> None:
        super().__init__(cause.message)
        self.cause = cause


class PluginAlreadyLoadedError(PluginLoadError):
    """A second ``load()`` was attempted for a plugin with a living instance
    (PLUGIN-CLS-001)."""


class PluginNotLoadedError(PluginLoaderError):
    """``unload()`` was called for a plugin the loader does not hold."""


# --- Unload result --------------------------------------------------------------


@dataclass(frozen=True)
class UnloadResult:
    """Result of :meth:`PluginLoader.unload`.

    Attributes:
        plugin_id: Identifier of the unloaded plugin.
        partial: ``True`` when residual references remain (arch. 06 §3.2):
            the incident is journalised and an Orbit restart or the
            subprocess mode is recommended.
        removed_modules: Names removed from ``sys.modules``.
        residual_modules: Untracked plugin modules still in ``sys.modules``.
        residual_threads: Plugin threads still alive after the unload.
        message: Readable summary/recommendation (empty when complete).
    """

    plugin_id: str
    partial: bool
    removed_modules: tuple[str, ...]
    residual_modules: tuple[str, ...]
    residual_threads: tuple[str, ...]
    message: str = ""


# --- Loader ----------------------------------------------------------------------


class PluginLoader(Service):
    """Detects, validates, imports and instantiates the plugins (arch. 03 §1).

    As a Core component it registers on the service registry of prompt 01-02
    (name ``plugin-loader``, declared dependent on ``plugin-registry`` when
    wired with one). It holds no lifecycle authority: ``load``/``unload``
    are mechanics offered to the LifecycleManager (prompt 02-04), which
    alone mutates the plugin states (CORE-002, LC-002).
    """

    def __init__(
        self,
        plugins_dir: Path,
        registry: PluginRegistry | None = None,
        *,
        core_version: Any = DEFAULT_CORE_VERSION,
        sdk_version: Any = DEFAULT_SDK_VERSION,
    ) -> None:
        """Wire the loader.

        Args:
            plugins_dir: The plugins directory (``<orbit-home>/plugins`` or
                ``ORBIT_PLUGINS_DIR``, arch. 08 §4).
            registry: The PluginRegistry (prompt 02-02), read for the known
                plugin ids of the unicity control; optional so the loader
                stays testable, provided by the real wiring.
            core_version: Current Core version for the compatibility control
                (overridable in tests, like prompt 02-01).
            sdk_version: SDK version shipped by the Core (same).
        """
        super().__init__(
            name=_SERVICE_NAME,
            dependencies=("plugin-registry",) if registry is not None else (),
        )
        self._plugins_dir = plugins_dir
        self._registry = registry
        self._core_version = core_version
        self._sdk_version = sdk_version
        self._loaded: dict[str, LoadedPlugin] = {}
        self._unloaded: dict[str, LoadedPlugin] = {}

    # ------------------------------------------------------------ service ---

    async def start(self) -> None:
        """Start the loader (no background work: loads are explicit calls)."""

    async def stop(self) -> None:
        """Stop the loader.

        Deliberately does **not** unload the plugins (arch. 03 §1: the
        loader never drives the lifecycle; the Core-shutdown unloads are
        LifecycleManager transitions, prompt 02-04).
        """

    # ------------------------------------------------------------- scan -----

    def scan_directory(self) -> list[PluginFolder]:
        """List the plugin folders of the plugins directory with their raw
        state and causes (arch. 08 §4); no plugin code is ever imported.
        """
        return scan_plugin_folders(self._plugins_dir)

    # -------------------------------------------------------- validation ----

    def validate_manifest(
        self, folder: PluginFolder, *, exclude_id: str | None = None
    ) -> ManifestValidation:
        """Run the five manifest-validation controls of prompt 02-01
        (arch. 05 §6) — file and structure checks only, never an import.

        Known plugin ids come from the PluginRegistry when wired (persistent
        unicity, MANIFEST-002); without a registry the check runs against an
        empty set (unit-test mode).

        Args:
            folder: The plugin folder to validate.
            exclude_id: Plugin id to **exclude** from the unicity check —
                at load time the plugin is already registered by the
                installation pipeline (prompt 02-05); its own id must not
                count as a conflict, MANIFEST-002 is about other plugins.
        """
        known_ids = (
            frozenset(summary.plugin_id for summary in self._registry.list_summaries())
            if self._registry is not None
            else frozenset[str]()
        )
        if exclude_id is not None:
            known_ids = known_ids - {exclude_id}
        return validate_manifest(
            folder.path,
            known_plugin_ids=known_ids,
            core_version=self._core_version,
            sdk_version=self._sdk_version,
        )

    # ------------------------------------------------------------- load -----

    def load(self, manifest: PluginManifest, folder: Path) -> LoadedPlugin:
        """Validate, import and instantiate one plugin (arch. 06 §3.1 Load).

        The order is the INSTALL-001 guarantee: full validation first, then
        — and only then — the controlled import and the single factory call.

        Args:
            manifest: The manifest to load (re-validated against the disk
                content; a stale manifest is refused).
            folder: The plugin source folder.

        Returns:
            The :class:`LoadedPlugin` (instance, validated manifest, identity,
            source folder reference, PLUGIN-CLS-005 diagnostics).

        Raises:
            PluginAlreadyLoadedError: The plugin already has a living
                instance (PLUGIN-CLS-001).
            PluginLoadError: Validation, execution-mode, import or factory
                failure — the structured cause is in ``.cause``; no raw
                exception propagates and no partial state is left (the
                imported modules are removed on failure).
        """
        plugin_id = manifest.id
        if plugin_id in self._loaded:
            existing = self._loaded[plugin_id]
            raise PluginAlreadyLoadedError(
                LoadFailureCause.create(
                    LoadFailureKind.ALREADY_LOADED,
                    f"Plugin {plugin_id!r} is already loaded with a living instance: "
                    "a plugin is instantiated exactly once (PLUGIN-CLS-001); "
                    "unload it before loading again",
                    details={"plugin_id": plugin_id, "namespace_root": existing.namespace_root},
                )
            )

        if manifest.runtime.mode != "in-process":
            raise PluginLoadError(
                LoadFailureCause.create(
                    LoadFailureKind.UNSUPPORTED_MODE,
                    CAUSE_SUBPROCESS_MODE,
                    details={"plugin_id": plugin_id, "mode": manifest.runtime.mode},
                )
            )

        validation = self.validate_manifest(self._as_folder(manifest, folder), exclude_id=plugin_id)
        if not validation.ok or validation.manifest is None:
            issues = [issue.to_dict() for issue in validation.issues]
            raise PluginLoadError(
                LoadFailureCause.create(
                    LoadFailureKind.VALIDATION,
                    f"Manifest validation failed for plugin {plugin_id!r}: "
                    f"{validation.issues[0].message}",
                    details={"plugin_id": plugin_id, "issues": issues},
                )
            )
        validated = validation.manifest
        declared_ui_version = validated.ui.version if validated.ui is not None else None
        if declared_ui_version is not None and declared_ui_version.major != ORBIT_UI_MAJOR:
            raise PluginLoadError(
                LoadFailureCause.create(
                    LoadFailureKind.UI_COMPATIBILITY,
                    f"Plugin {plugin_id!r} requires orbit.ui {declared_ui_version}, but "
                    f"this Core provides orbit.ui {ORBIT_UI_VERSION}; incompatible "
                    "major versions are refused (PLUGIN-API-003)",
                    details={
                        "plugin_id": plugin_id,
                        "required": str(declared_ui_version),
                        "provided": ORBIT_UI_VERSION,
                    },
                )
            )
        if (validated.id, str(validated.version)) != (manifest.id, str(manifest.version)):
            raise PluginLoadError(
                LoadFailureCause.create(
                    LoadFailureKind.VALIDATION,
                    f"The manifest passed to load() is stale for plugin {plugin_id!r}: "
                    f"the folder now validates as {validated.id!r} {validated.version}",
                    details={"plugin_id": plugin_id},
                )
            )

        namespace_root = _import_api.generate_namespace_root(validated.id, str(validated.version))
        try:
            imported = _import_api.import_entry_module(
                folder, validated.entry_module, namespace_root
            )
        except BaseException as error:
            # The controlled import already cleaned its modules; convert the
            # failure into the loader's typed error with the structured cause
            # (never a raw exception propagated — prompt 02-03 §5.3).
            cause = getattr(error, "cause", None)
            if cause is None:
                cause = LoadFailureCause.create(
                    LoadFailureKind.IMPORT,
                    f"Import of the entry module {validated.entry_module!r} failed "
                    f"unexpectedly: {type(error).__name__}: {error}",
                    exception_type=type(error).__name__,
                    details={"plugin_id": plugin_id, "entry_module": validated.entry_module},
                )
            raise PluginLoadError(cause) from error
        if imported.side_effects:
            logger.warning(
                "Plugin %r import raised %d side-effect signal(s) (PLUGIN-CLS-005): %s",
                plugin_id,
                len(imported.side_effects),
                "; ".join(effect.detail for effect in imported.side_effects),
            )

        try:
            factory = self._resolve_factory(imported.module, validated.entry_factory)
        except PluginLoadError:
            self._cleanup_failed_load(imported, plugin_dir=folder, plugin_id=plugin_id)
            raise

        try:
            instance = factory()
        except Exception as error:
            self._cleanup_failed_load(imported, plugin_dir=folder, plugin_id=plugin_id)
            raise PluginLoadError(
                LoadFailureCause.create(
                    LoadFailureKind.FACTORY_ERROR,
                    f"The plugin factory {validated.entry_factory!r} of plugin "
                    f"{plugin_id!r} raised: {type(error).__name__}: {error}",
                    exception_type=type(error).__name__,
                    details={"plugin_id": plugin_id, "factory": validated.entry_factory},
                )
            ) from error

        loaded = LoadedPlugin(
            instance=instance,
            manifest=validated,
            folder=folder,
            namespace_root=namespace_root,
            side_effects=imported.side_effects,
            namespace_modules=imported.namespace_modules,
            foreign_modules=imported.foreign_modules,
            threads=imported.threads,
        )
        self._loaded[plugin_id] = loaded
        logger.info(
            "Plugin %r loaded (namespace %r, version %s, %d import side-effect signal(s))",
            plugin_id,
            namespace_root,
            loaded.version,
            len(imported.side_effects),
        )
        return loaded

    # ----------------------------------------------------------- unload -----

    def unload(self, plugin_id: str) -> UnloadResult:
        """Remove a loaded plugin's modules from the interpreter
        (arch. 06 §3.2 Unload step).

        The namespace root, the entry module, the submodules imported under
        the plugin's namespace and the foreign (real-name) modules
        originating from the plugin folder are removed from ``sys.modules``;
        the loader's references are invalidated (the ``sys.path`` entry was
        already removed at import time). Residual references — alive threads
        inventoried at import, untracked plugin modules still present — mark
        the unload **partial**: an incident is journalised and the
        documented recommendation (restart Orbit, or subprocess mode for this
        plugin) is carried in the result. The Python unload limitation is
        assumed and surfaced, never hidden nor worked around.

        Args:
            plugin_id: Identifier of the loaded plugin.

        Returns:
            The :class:`UnloadResult` (partial marker, residuals, message).

        Raises:
            PluginNotLoadedError: The plugin is not currently loaded.
        """
        loaded = self._loaded.pop(plugin_id, None)
        if loaded is None:
            msg = f"Plugin {plugin_id!r} is not loaded by this loader"
            raise PluginNotLoadedError(msg)

        outcome = _import_api.remove_plugin_modules(
            loaded.namespace_root,
            loaded.namespace_modules,
            loaded.foreign_modules,
            loaded.folder,
        )
        alive_threads = loaded.threads.alive()
        residual_thread_names = tuple(thread.name for thread in alive_threads)
        partial = bool(outcome.residual) or bool(residual_thread_names)
        if not partial:
            self._unloaded[plugin_id] = loaded.with_state(LoadedState.UNLOADED)
            logger.info(
                "Plugin %r unloaded: %d module(s) removed from sys.modules",
                plugin_id,
                len(outcome.removed),
            )
            return UnloadResult(
                plugin_id=plugin_id,
                partial=False,
                removed_modules=outcome.removed,
                residual_modules=(),
                residual_threads=(),
            )
        message = (
            f"Partial unload of plugin {plugin_id!r} (arch. 06 §3.2): residual "
            f"references remain — modules: {list(outcome.residual)}, threads: "
            f"{list(residual_thread_names)}. Restart Orbit, or run this plugin in "
            "subprocess mode (prompt 03-05) where unloading is trivial."
        )
        self._unloaded[plugin_id] = loaded.with_state(LoadedState.PARTIALLY_UNLOADED)
        logger.error("Unload incident: %s", message)
        return UnloadResult(
            plugin_id=plugin_id,
            partial=True,
            removed_modules=outcome.removed,
            residual_modules=outcome.residual,
            residual_threads=residual_thread_names,
            message=message,
        )

    # --------------------------------------------------------- queries ------

    def get_loaded(self, plugin_id: str) -> LoadedPlugin | None:
        """The living :class:`LoadedPlugin` of a plugin, or ``None``."""
        return self._loaded.get(plugin_id)

    def get_unloaded(self, plugin_id: str) -> LoadedPlugin | None:
        """The unload record of an already-unloaded plugin, or ``None``.

        Branch point for the PluginManager's diagnostics (prompt 02-06, task
        3): a pure accessor over the loader's unload bookkeeping — the
        :class:`LoadedPlugin` carries the load state (``unloaded`` or
        ``partially-unloaded``, arch. 06 §3.2 marker) and the PLUGIN-CLS-005
        side effects observed at import. Read-only: no mutation, no
        lifecycle logic.
        """
        return self._unloaded.get(plugin_id)

    def loaded_ids(self) -> tuple[str, ...]:
        """Identifiers of the currently loaded plugins, sorted."""
        return tuple(sorted(self._loaded))

    # -------------------------------------------------------- internals -----

    @staticmethod
    def _as_folder(manifest: PluginManifest, folder: Path) -> PluginFolder:
        """Wrap a load target into the scanned-folder view the validator takes.

        The load re-runs the same validation as the scan would; the folder
        is known to hold a readable manifest at this point (the loader read
        nothing yet, but ``validate_manifest`` would fail otherwise).
        """
        return PluginFolder(
            path=folder,
            name=folder.name,
            manifest_present=True,
            install_marker_present=(folder / ".orbit" / "install-state.json").is_file(),
            raw_state=RawFolderState.READY,
            execution_mode=manifest.runtime.mode,
            cause=None,
        )

    @staticmethod
    def _resolve_factory(module: Any, factory_name: str) -> Any:
        """Resolve the factory symbol in the imported entry module.

        Raises:
            PluginLoadError: The symbol is absent or not callable (structured
                cause *factory-absent*).
        """
        factory = getattr(module, factory_name, None)
        if factory is None or not callable(factory):
            raise PluginLoadError(
                LoadFailureCause.create(
                    LoadFailureKind.FACTORY_ABSENT,
                    f"Factory absent: the entry module does not define the callable "
                    f"symbol {factory_name!r} declared by the manifest (entry.factory)",
                    details={"factory": factory_name},
                )
            )
        return factory

    def _cleanup_failed_load(self, imported: Any, *, plugin_dir: Path, plugin_id: str) -> None:
        """Remove every module of a failed load (no partial state left)."""
        try:
            _import_api.remove_plugin_modules(
                imported.namespace_root,
                imported.namespace_modules,
                imported.foreign_modules,
                plugin_dir,
            )
        except Exception:  # pragma: no cover - defensive: never mask the cause
            logger.exception(
                "Cleanup of the failed load of plugin %r raised (best effort)", plugin_id
            )
