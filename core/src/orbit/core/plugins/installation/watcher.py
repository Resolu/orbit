"""InstallationWatcher — detection, normalisation and deferral of the plugin
folder changes (prompt 02-05, arch. 08 §2, arch. 06 §7).

Responsibilities (arch. 08 §2.1):

- **watch** the plugins directory (``<orbit-home>/plugins`` or
  ``ORBIT_PLUGINS_DIR``; a single directory in v1, arch. 08 §4) with two
  interchangeable backends producing the **same normalised events**:
  ``dir.appeared``, ``dir.disappeared``, ``dir.modified``, ``dir.replaced``.
  The default backend uses ``watchdog`` (filesystem events); a **polling
  fallback** (scrutation périodique) covers filesystems without events
  (network mounts) — ``backend="watchdog"|"polling"|"auto"``, and the polling
  mode runs the *same* scenarios (the integration tests replay them on both
  modes);
- **anti-rebond (INSTALL-002)**: an event is only handed over after the
  folder stabilised (:mod:`orbit.core.plugins.installation.debounce`) — a
  folder being copied is never processed;
- **LC-009 deferral**: a change concerning a plugin **in transition** is
  deferred until the transition ends (the gate is the LifecycleManager's
  ``is_transition_in_progress``, prompt 02-04); the deferred changes are then
  re-evaluated — an obsolete event is recomputed against the current folder
  state — and processed in order. A *disappearance* during a transition is
  given priority (arch. 06 §6: the watcher wins over the transition): it is
  processed as soon as the transition ends instead of being silently lost.

The watcher owns **no** installation logic: it hands the normalised changes
to its handler (the installation pipeline, prompt 02-05) and exposes, for the
initial inventory (arch. 02 §4.1: the watcher triggers the inventory of the
folders present at startup), the same path — a synthetic change per folder,
processed exactly like a filesystem one.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Final

from watchdog.events import (
    FileSystemEvent,
    FileSystemMovedEvent,
    PatternMatchingEventHandler,
)
from watchdog.observers import Observer

from orbit.core.plugins.installation.debounce import (
    folder_fingerprint,
    wait_until_folder_stable,
)
from orbit.core.services import Service

__all__ = [
    "DEFAULT_POLL_INTERVAL_SECONDS",
    "DEFAULT_PROBE_INTERVAL_SECONDS",
    "DEFAULT_RECHECK_INTERVAL_SECONDS",
    "DEFAULT_REPLACE_WINDOW_SECONDS",
    "DEFAULT_STABILITY_SECONDS",
    "InstallationWatcher",
    "NormalizedChange",
    "NormalizedChangeType",
    "WatchdogUnavailableError",
]

logger = logging.getLogger("orbit.core.plugins.installation.watcher")

_SERVICE_NAME: Final[str] = "installation-watcher"

#: Anti-rebond stability window (arch. 08 §2.1: 2 s without modification).
DEFAULT_STABILITY_SECONDS: Final[float] = 2.0
#: Delay between two stability probes (anti-rebond granularity).
DEFAULT_PROBE_INTERVAL_SECONDS: Final[float] = 0.1
#: Polling-fallback scan period (scrutation périodique, arch. 08 §2.1).
DEFAULT_POLL_INTERVAL_SECONDS: Final[float] = 1.0
#: Window inside which a deletion followed by a re-creation of the same
#: folder name is normalised as ``dir.replaced`` (arch. 08 §2.2).
DEFAULT_REPLACE_WINDOW_SECONDS: Final[float] = 2.0
#: Period at which deferred (LC-009) changes are re-checked against the
#: transition gate.
DEFAULT_RECHECK_INTERVAL_SECONDS: Final[float] = 0.5


class WatchdogUnavailableError(RuntimeError):
    """The watchdog backend was explicitly requested but is unavailable."""


class NormalizedChangeType(StrEnum):
    """The normalised folder changes of arch. 08 §2.1."""

    DIR_APPEARED = "dir.appeared"
    DIR_DISAPPEARED = "dir.disappeared"
    DIR_MODIFIED = "dir.modified"
    DIR_REPLACED = "dir.replaced"


@dataclass(frozen=True)
class NormalizedChange:
    """One normalised folder change handed to the installation pipeline.

    Attributes:
        change_type: The normalised change type.
        folder_name: Name of the plugin folder inside the plugins directory.
        folder_path: Absolute path of the folder (may no longer exist for a
            disappearance).
        detected_at: Monotonic-loop timestamp of the detection (ordering).
    """

    change_type: NormalizedChangeType
    folder_name: str
    folder_path: Path
    detected_at: float


Handler = Callable[[NormalizedChange], Awaitable[Any]]
TransitionGate = Callable[[str], bool]


def _is_hidden(relative: Path) -> bool:
    """Whether any component of ``relative`` is hidden (dot-prefixed) —
    hidden entries (``.orbit/``, temporary copies) are never events."""
    return any(part.startswith(".") for part in relative.parts)


class _FolderWorker:
    """Serialises the processing of the changes of one folder (later changes
    queue behind the one being processed)."""

    __slots__ = ("changes", "task")

    def __init__(self) -> None:
        self.changes: list[NormalizedChange] = []
        self.task: asyncio.Task[None] | None = None

    @property
    def busy(self) -> bool:
        return self.task is not None and not self.task.done()


class _WatchdogHandler(PatternMatchingEventHandler):
    """Translates the watchdog events of the plugins directory into raw feeds
    on the watcher (thread-safe marshalling onto the Core asyncio loop).

    Only the *top-level* entries of the plugins directory are plugin folders
    (v1, arch. 08 §4): a directory event at depth 1 is an appearance or a
    disappearance; any deeper file/directory event is attributed to its
    top-level plugin folder as a content modification. Hidden entries
    (``.orbit/`` markers, dot-prefixed temporary copies) are filtered out —
    the Core must not observe its own INSTALL-003 writes.
    """

    def __init__(self, watcher: InstallationWatcher) -> None:
        super().__init__(ignore_directories=False, case_sensitive=True)
        self._watcher = watcher

    def dispatch(self, event: FileSystemEvent) -> None:
        """Filter and feed (watchdog emitter thread → Core loop)."""
        try:
            relative = self._relative(event)
        except ValueError:
            return
        if relative is None or _is_hidden(relative) or not relative.parts:
            return
        loop = self._watcher.loop
        if loop is None or loop.is_closed():
            return
        loop.call_soon_threadsafe(self._feed, event, relative)

    def _feed(self, event: FileSystemEvent, relative: Path) -> None:
        try:
            folder_name = relative.parts[0]
            if len(relative.parts) == 1 and event.is_directory:
                if event.event_type == "created":
                    self._watcher.feed_created(folder_name)
                elif event.event_type == "deleted":
                    self._watcher.feed_deleted(folder_name)
                elif event.event_type == "moved":
                    assert isinstance(event, FileSystemMovedEvent)
                    self._watcher.feed_deleted(Path(str(event.src_path)).name)
                    self._watcher.feed_created(Path(str(event.dest_path)).name)
            elif event.event_type in ("modified", "created"):
                # A file-level change inside the plugin folder.
                self._watcher.feed_modified(folder_name)
        except Exception:  # pragma: no cover - never kill the emitter thread
            logger.exception("Watchdog event translation failed for %s", event)

    @staticmethod
    def _relative(event: FileSystemEvent) -> Path | None:
        """Relative path of the event inside the watched plugins directory
        (``None`` for the directory itself)."""
        source = str(getattr(event, "dest_path", "") or event.src_path)
        if not source:
            return None
        path = Path(source)
        if path == _watched_root[0]:
            return None
        return path.relative_to(_watched_root[0])


#: The single watched root (arch. 08 §4: one plugins directory in v1),
#: shared with the handler — watchdog callbacks carry absolute paths only.
_watched_root: list[Path] = [Path("/nonexistent-orbit-plugins")]


class InstallationWatcher(Service):
    """Watches the plugins directory and hands normalised, debounced,
    LC-009-deferred folder changes to the installation pipeline.

    As a Core component it registers on the service registry (name
    ``installation-watcher``) **after** the ``lifecycle-manager`` (prompt
    02-05 task 9, startup order arch. 02 §4.1): the watcher starts last and
    triggers the initial inventory of the folders present.
    """

    def __init__(
        self,
        plugins_dir: Path,
        handler: Handler,
        *,
        transition_gate: TransitionGate | None = None,
        backend: str = "auto",
        stability_seconds: float = DEFAULT_STABILITY_SECONDS,
        probe_interval_seconds: float = DEFAULT_PROBE_INTERVAL_SECONDS,
        poll_interval_seconds: float = DEFAULT_POLL_INTERVAL_SECONDS,
        replace_window_seconds: float = DEFAULT_REPLACE_WINDOW_SECONDS,
        recheck_interval_seconds: float = DEFAULT_RECHECK_INTERVAL_SECONDS,
        startup_scan: Callable[[], Awaitable[Any]] | None = None,
    ) -> None:
        """Wire the watcher.

        Args:
            plugins_dir: The plugins directory (single directory in v1,
                arch. 08 §4).
            handler: Async callback receiving every normalised, debounced,
                released change (the installation pipeline).
            transition_gate: LC-009 gate — ``plugin_id -> transition in
                progress?`` (wired from ``LifecycleManager.
                is_transition_in_progress``); ``None`` defers nothing.
            backend: ``"watchdog"`` (filesystem events), ``"polling"``
                (scrutation) or ``"auto"`` (watchdog, with a logged fallback
                to polling when the library/backend is unavailable).
            stability_seconds: INSTALL-002 anti-rebond quiet period (2 s in
                production; the tests configure much shorter values).
            probe_interval_seconds: Granularity of the stability probes.
            poll_interval_seconds: Scan period of the polling fallback.
            replace_window_seconds: Delete→recreate window normalised as
                ``dir.replaced``.
            recheck_interval_seconds: Re-check period of the deferred
                (LC-009) changes.
            startup_scan: Optional async hook run once in the background at
                start, alongside the synthetic inventory changes — the
                pipeline's reconciliation of the registry rows whose folder
                disappeared while Orbit was off (prompt 02-05 task 9).
        """
        super().__init__(name=_SERVICE_NAME, dependencies=("lifecycle-manager",))
        if backend not in ("auto", "watchdog", "polling"):
            msg = f"Unknown watcher backend {backend!r} (auto, watchdog, polling)"
            raise ValueError(msg)
        self._plugins_dir = plugins_dir
        self._handler = handler
        self._transition_gate = transition_gate
        self._backend = backend
        self._stability_seconds = stability_seconds
        self._probe_interval = probe_interval_seconds
        self._poll_interval = poll_interval_seconds
        self._replace_window = replace_window_seconds
        self._recheck_interval = recheck_interval_seconds
        self._workers: dict[str, _FolderWorker] = {}
        self._pending_disappearances: dict[str, asyncio.Task[None]] = {}
        self._deferred: dict[str, list[NormalizedChange]] = {}
        self._deferred_tasks: dict[str, asyncio.Task[None]] = {}
        self._poll_task: asyncio.Task[None] | None = None
        self._observer: Any | None = None  # watchdog.observers.Observer
        self._effective_backend = backend
        self.loop: asyncio.AbstractEventLoop | None = None
        self._previous_fingerprints: dict[str, str] = {}
        self._stopping = False
        self._startup_scan = startup_scan
        self._startup_scan_task: asyncio.Task[None] | None = None

    # ------------------------------------------------------------ service ---

    async def start(self) -> None:
        """Start the watcher: launch the backend (watchdog or polling) and
        trigger the initial inventory (arch. 02 §4.1) — the inventory runs in
        the background so Orbit stays responsive before the plugins are
        active (GLOB-004)."""
        self._stopping = False
        self.loop = asyncio.get_running_loop()
        _watched_root[0] = self._plugins_dir
        self._effective_backend = self._resolve_backend()
        if self._effective_backend == "watchdog":
            self._start_watchdog()
        else:
            # Seed the fingerprints synchronously, *before* the scan loop:
            # everything appearing after start() is then a real event (a
            # folder created right after start is never swallowed by the
            # initial seed).
            self._poll_once(seed_only=True)
            self._poll_task = asyncio.create_task(
                self._poll_loop(), name="orbit-installation-polling"
            )
            if self._backend == "auto":
                logger.info(
                    "Installation watcher: watchdog unavailable, polling fallback "
                    "(scrutation, arch. 08 §2.1)"
                )
        logger.info(
            "Installation watcher started on %s (backend=%s, stability=%.2fs, poll=%.2fs)",
            self._plugins_dir,
            self._effective_backend,
            self._stability_seconds,
            self._poll_interval,
        )
        # Initial inventory: same pipeline, synthetic appeared changes, no
        # filesystem event (prompt 02-05 task 9, arch. 02 §4.1). It runs in
        # the background: Orbit stays responsive before the plugins are
        # active (GLOB-004).
        self._submit_all(self._inventory_changes())
        if self._startup_scan is not None:
            self._startup_scan_task = asyncio.create_task(self._run_startup_scan())

    async def _run_startup_scan(self) -> None:
        """Run the startup reconciliation hook without ever delaying the
        Core startup (a failure is journalised, never fatal — GLOB-004)."""
        assert self._startup_scan is not None
        try:
            await self._startup_scan()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Startup scan of the installation watcher failed")

    async def stop(self) -> None:
        """Stop the watcher: cancel the polling/inventory/deferred tasks and
        the per-folder workers, stop the watchdog observer."""
        self._stopping = True
        if self._startup_scan_task is not None:
            self._startup_scan_task.cancel()
            self._startup_scan_task = None
        for task in self._pending_disappearances.values():
            task.cancel()
        self._pending_disappearances.clear()
        for task in self._deferred_tasks.values():
            task.cancel()
        self._deferred_tasks.clear()
        if self._poll_task is not None:
            self._poll_task.cancel()
            self._poll_task = None
        for worker in self._workers.values():
            if worker.task is not None:
                worker.task.cancel()
        self._workers.clear()
        if self._observer is not None:
            self._observer.unschedule_all()
            self._observer.stop()
            self._observer = None
        logger.info("Installation watcher stopped")

    # ---------------------------------------------------------- backends ----

    def _resolve_backend(self) -> str:
        """Resolve ``auto``: watchdog when usable, else the polling fallback
        (filesystems without events, arch. 08 §2.1)."""
        if self._backend != "auto":
            return self._backend
        try:
            observer = Observer()
            observer.stop()
        except Exception as error:  # pragma: no cover - platform-dependent
            logger.warning(
                "watchdog unavailable (%s): the installation watcher falls back "
                "to the periodic polling mode (arch. 08 §2.1)",
                error,
            )
            return "polling"
        return "watchdog"

    def _start_watchdog(self) -> None:
        observer = Observer()
        observer.schedule(_WatchdogHandler(self), str(self._plugins_dir), recursive=True)
        observer.daemon = True
        observer.start()
        self._observer = observer

    async def _poll_loop(self) -> None:
        """Polling fallback: scan the plugins directory periodically and feed
        the same raw interface from the scan diff (same scenarios, same
        results — prompt 02-05 task 1). The seed scan already ran in
        :meth:`start`."""
        while True:
            await asyncio.sleep(self._poll_interval)
            if self._stopping:
                return
            try:
                self._poll_once(seed_only=False)
            except asyncio.CancelledError:
                raise
            except Exception:  # pragma: no cover - defensive, never die
                logger.exception("Polling scan of %s failed", self._plugins_dir)

    def _poll_once(self, *, seed_only: bool) -> None:
        """One scan: diff the folder fingerprints against the previous scan
        and feed the raw interface (created/deleted/modified)."""
        current: dict[str, str] = {}
        if self._plugins_dir.is_dir():
            for entry in sorted(self._plugins_dir.iterdir()):
                if entry.name.startswith(".") or not entry.is_dir():
                    continue
                current[entry.name] = folder_fingerprint(entry)
        if seed_only:
            self._previous_fingerprints = current
            return
        for name in sorted(set(self._previous_fingerprints) | set(current)):
            existed = name in self._previous_fingerprints
            exists = name in current
            if existed and not exists:
                self.feed_deleted(name)
            elif not existed and exists:
                self.feed_created(name)
            elif existed and exists and current[name] != self._previous_fingerprints[name]:
                self.feed_modified(name)
        self._previous_fingerprints = current

    # ------------------------------------------------------------- raw feed --

    def feed_created(self, folder_name: str) -> None:
        """Raw feed: the folder ``folder_name`` appeared (watchdog or
        polling). A re-creation inside the replace window is normalised as
        ``dir.replaced`` (arch. 08 §2.2)."""
        if self._stopping:
            return
        pending = self._pending_disappearances.pop(folder_name, None)
        if pending is not None:
            pending.cancel()
        change_type = (
            NormalizedChangeType.DIR_REPLACED
            if pending is not None
            else NormalizedChangeType.DIR_APPEARED
        )
        self._submit(
            NormalizedChange(
                change_type=change_type,
                folder_name=folder_name,
                folder_path=self._path_of(folder_name),
                detected_at=self._now(),
            )
        )

    def feed_deleted(self, folder_name: str) -> None:
        """Raw feed: the folder ``folder_name`` disappeared. The event is
        held for the replace window — a quick re-creation of the same name
        becomes a ``dir.replaced`` instead of a disappearance + appearance
        pair."""
        if self._stopping:
            return
        if folder_name in self._pending_disappearances:
            return
        self._pending_disappearances[folder_name] = asyncio.create_task(
            self._release_disappearance(folder_name),
            name=f"orbit-install-disappeared-{folder_name}",
        )

    def feed_modified(self, folder_name: str) -> None:
        """Raw feed: content inside the folder ``folder_name`` changed."""
        if self._stopping:
            return
        self._submit(
            NormalizedChange(
                change_type=NormalizedChangeType.DIR_MODIFIED,
                folder_name=folder_name,
                folder_path=self._path_of(folder_name),
                detected_at=self._now(),
            )
        )

    async def _release_disappearance(self, folder_name: str) -> None:
        """Emit the disappearance once the replace window elapsed without a
        re-creation of the same folder name."""
        try:
            await asyncio.sleep(self._replace_window)
        except asyncio.CancelledError:
            return
        self._pending_disappearances.pop(folder_name, None)
        if self._stopping:
            return
        self._submit(
            NormalizedChange(
                change_type=NormalizedChangeType.DIR_DISAPPEARED,
                folder_name=folder_name,
                folder_path=self._path_of(folder_name),
                detected_at=self._now(),
            )
        )

    # ---------------------------------------------------- worker pipeline ----

    def _submit(self, change: NormalizedChange) -> None:
        """Submit a normalised change to its folder worker (serialised,
        ordered processing per folder)."""
        worker = self._workers.get(change.folder_name)
        if worker is None:
            worker = _FolderWorker()
            self._workers[change.folder_name] = worker
        worker.changes.append(change)
        if not worker.busy:
            worker.task = asyncio.create_task(
                self._drain_worker(worker), name=f"orbit-install-{change.folder_name}"
            )

    def _submit_all(self, changes: list[NormalizedChange]) -> None:
        for change in changes:
            self._submit(change)

    async def _drain_worker(self, worker: _FolderWorker) -> None:
        """Process the queued changes of one folder, one at a time."""
        while worker.changes:
            change = worker.changes.pop(0)
            try:
                await self._process(change)
            except asyncio.CancelledError:
                raise
            except Exception:  # a failed change never kills the watcher
                logger.exception(
                    "Processing of the %s change of folder %r failed",
                    change.change_type.value,
                    change.folder_name,
                )

    async def _process(self, change: NormalizedChange) -> None:
        """One change: anti-rebond (INSTALL-002) → re-evaluation → LC-009
        deferral → handover to the pipeline handler."""
        present = await wait_until_folder_stable(
            change.folder_path,
            stability_seconds=self._stability_seconds,
            probe_interval=self._probe_interval,
        )
        evaluated = self._reevaluate(change, present)
        if evaluated is None:
            return
        plugin_id = self._resolve_plugin_id(evaluated)
        if (
            plugin_id is not None
            and self._transition_gate is not None
            and self._transition_gate(plugin_id)
        ):
            # LC-009: the plugin is in transition — defer, then re-check
            # until the transition ends; the change is re-evaluated again at
            # release time (an obsolete event is recomputed).
            self._defer(plugin_id, evaluated)
            return
        await self._handler(evaluated)

    @staticmethod
    def _reevaluate(change: NormalizedChange, present: bool) -> NormalizedChange | None:
        """Recompute a change against the current folder state (arch. 08
        §2.2): an obsolete event is converted — an appearance/modification
        whose folder vanished becomes a disappearance, and vice versa."""
        if change.change_type is NormalizedChangeType.DIR_DISAPPEARED:
            if present:
                return None  # already back: the created feed will handle it
            return change
        if present:
            if change.change_type is NormalizedChangeType.DIR_APPEARED:
                return change
            return NormalizedChange(
                change_type=NormalizedChangeType.DIR_MODIFIED,
                folder_name=change.folder_name,
                folder_path=change.folder_path,
                detected_at=change.detected_at,
            )
        return NormalizedChange(
            change_type=NormalizedChangeType.DIR_DISAPPEARED,
            folder_name=change.folder_name,
            folder_path=change.folder_path,
            detected_at=change.detected_at,
        )

    # ------------------------------------------------------------- LC-009 ----

    def _defer(self, plugin_id: str, change: NormalizedChange) -> None:
        """Defer a change concerning a plugin in transition (LC-009); the
        deferred changes are processed in order once the transition ended."""
        queue = self._deferred.setdefault(plugin_id, [])
        queue.append(change)
        logger.info(
            "LC-009: change %s of folder %r deferred (plugin %r is in transition)",
            change.change_type.value,
            change.folder_name,
            plugin_id,
        )
        if plugin_id not in self._deferred_tasks:
            self._deferred_tasks[plugin_id] = asyncio.create_task(
                self._release_deferred(plugin_id), name=f"orbit-install-deferred-{plugin_id}"
            )

    async def _release_deferred(self, plugin_id: str) -> None:
        """Wait for the end of the transition, then re-submit the deferred
        changes **in order**, re-evaluated against the current reality."""
        try:
            while (
                self._transition_gate is not None
                and self._transition_gate(plugin_id)
                and not self._stopping
            ):
                await asyncio.sleep(self._recheck_interval)
        except asyncio.CancelledError:
            return
        self._deferred_tasks.pop(plugin_id, None)
        queue = self._deferred.pop(plugin_id, [])
        for change in queue:
            if self._stopping:
                return
            present = change.folder_path.is_dir()
            released = self._reevaluate(change, present)
            if released is not None:
                logger.info(
                    "LC-009: deferred change of folder %r released (%s)",
                    change.folder_name,
                    released.change_type.value,
                )
                self._submit(released)

    def deferred_count(self, plugin_id: str | None = None) -> int:
        """Diagnostic: number of currently deferred changes (all plugins, or
        one plugin)."""
        if plugin_id is not None:
            return len(self._deferred.get(plugin_id, ()))
        return sum(len(queue) for queue in self._deferred.values())

    async def wait_for_inventory(self, timeout: float = 30.0) -> bool:
        """Wait for the end of the initial inventory and of the in-flight
        folder work (branch point for the validation CLI of prompt 02-06:
        ``orbit plugins list`` must reflect the registry right after a core
        start, while the inventory runs in the background for GLOB-004).

        A pure **join** over the watcher's own tasks — no mutation, no
        installation logic: the startup scan, the pending disappearances
        (replace window), the deferred (LC-009) changes and the busy folder
        workers are awaited until quiescent or ``timeout``.

        Returns:
            ``True`` when the watcher reached a quiescent state (nothing left
            to process), ``False`` when ``timeout`` elapsed first.
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while not self._stopping:
            tasks = [
                task
                for task in (
                    self._startup_scan_task,
                    *self._pending_disappearances.values(),
                    *self._deferred_tasks.values(),
                    *(worker.task for worker in self._workers.values()),
                )
                if task is not None and not task.done()
            ]
            if not tasks:
                return True
            if loop.time() >= deadline:
                return False
            await asyncio.wait(tasks, timeout=min(timeout, deadline - loop.time()))
        return False

    # ------------------------------------------------------------ helpers ----

    def _inventory_changes(self) -> list[NormalizedChange]:
        """Synthetic ``dir.appeared`` changes for every folder present at
        startup (initial inventory — same pipeline, no FS event)."""
        changes: list[NormalizedChange] = []
        if not self._plugins_dir.is_dir():
            return changes
        for entry in sorted(self._plugins_dir.iterdir()):
            if entry.name.startswith(".") or not entry.is_dir():
                continue
            changes.append(
                NormalizedChange(
                    change_type=NormalizedChangeType.DIR_APPEARED,
                    folder_name=entry.name,
                    folder_path=entry,
                    detected_at=self._now(),
                )
            )
        return changes

    def _path_of(self, folder_name: str) -> Path:
        return self._plugins_dir / folder_name

    def _now(self) -> float:
        return asyncio.get_running_loop().time()

    def _resolve_plugin_id(self, change: NormalizedChange) -> str | None:
        """LC-009 needs the *plugin id* (not the folder name): read it from
        the manifest when the folder exists. For a disappearance the id is
        unknown from disk — the key falls back to the folder name (a folder
        without a manifest is never in transition)."""
        from orbit.core.manifest.parser import ManifestParseError, parse_manifest_text

        if change.change_type is not NormalizedChangeType.DIR_DISAPPEARED:
            manifest_path = change.folder_path / "orbit.plugin.yaml"
            if manifest_path.is_file():
                try:
                    data = parse_manifest_text(manifest_path.read_text(encoding="utf-8"))
                except (OSError, ManifestParseError):
                    data = None
                identifier = data.get("id") if isinstance(data, dict) else None
                if isinstance(identifier, str):
                    return identifier
        return f"folder:{change.folder_name}"
