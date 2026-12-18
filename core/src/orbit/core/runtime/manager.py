"""RuntimeManager — owner of the satellite Host Agent processes (prompt 03-05,
arch. 03 §1 ``IRuntimeManager``, arch. 09 §3/§4, arch. 16 §2/§5/§6).

It does exactly three things: ``spawn`` a Host Agent in the plugin's prepared
venv with an authenticated ``orbit.ipc/1`` channel, ``terminate`` it with a
grace period then a process-group kill, and report ``status``. It never
resolves dependencies (DEC-V05), never imports plugin code and never drives a
lifecycle transition (LC-002): the LifecycleManager does that over IPC.

Unexpected exits are detected by a bounded polling task and published as the
structured ``plugin.<id>.process_killed`` incident (arch. 16 §9). No restart
policy is implemented here — the HealthMonitor of phase 10 owns that.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import secrets
import signal
import subprocess
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, BinaryIO, Final, cast

from orbit.core.config.manager import ConfigurationManager
from orbit.core.events.bus import EventBus
from orbit.core.logging.redaction import register_secret
from orbit.core.manifest.model import PluginManifest
from orbit.core.plugins.installation.venv import venv_python
from orbit.core.runtime.ipc_bridge import HostAgentBridge
from orbit.core.runtime.limits import apply_preexec_limits, build_preexec
from orbit.core.runtime.model import (
    PluginIdentity,
    ProcessExit,
    RuntimeLimits,
    SubprocessHandle,
    SubprocessStatus,
    TerminationReport,
)
from orbit.core.sdkhost.factory import SdkContextFactory
from orbit.core.services import Service, ServiceState
from orbit.ipc.connection import IpcConnection
from orbit.ipc.transport import StreamTransport
from orbit.sdk._host import SdkProviders

__all__ = [
    "RuntimeManager",
    "RuntimeManagerError",
    "RuntimeSpawnError",
    "VenvNotPreparedError",
]

logger = logging.getLogger("orbit.core.runtime.manager")

_SERVICE_NAME: Final[str] = "runtime-manager"
_VENV_STATE_FILE: Final[str] = "venv-state.json"
_DEFAULT_IPC_TIMEOUT_MS: Final[int] = 30_000
_EXIT_POLL_SECONDS: Final[float] = 0.05
_FORCE_WAIT_SECONDS: Final[float] = 1.0


class RuntimeManagerError(RuntimeError):
    """Base class of the RuntimeManager errors."""


class VenvNotPreparedError(RuntimeManagerError):
    """The plugin's ``.orbit/venv/`` is missing or incoherent: spawn refused.

    Prompt 03-05 §12: a missing venv must produce a clear error, never a
    mysterious spawn failure.
    """


class RuntimeSpawnError(RuntimeManagerError):
    """The Host Agent could not be started."""


class RuntimeManager(Service):
    """Owns the processes and their IPC channels (one per active plugin)."""

    def __init__(
        self,
        event_bus: EventBus,
        *,
        configuration: ConfigurationManager | None = None,
        context_factory: SdkContextFactory | None = None,
        limits: RuntimeLimits | None = None,
        ipc_timeout_ms: int = _DEFAULT_IPC_TIMEOUT_MS,
    ) -> None:
        super().__init__(_SERVICE_NAME, dependencies=("event_bus",))
        self._event_bus = event_bus
        self._configuration = configuration
        self._context_factory = context_factory
        self._limits = limits if limits is not None else RuntimeLimits()
        self._ipc_timeout_ms = ipc_timeout_ms
        self._producer = event_bus.create_producer(_SERVICE_NAME)
        self._handles: dict[str, SubprocessHandle] = {}
        self._watcher_task: asyncio.Task[None] | None = None
        self._stopping = False

    # ------------------------------------------------------------ service ---

    async def start(self) -> None:
        """Start the bounded exit-detection task."""
        self._stopping = False
        self._watcher_task = asyncio.create_task(
            self._watch_exits(), name="orbit-runtime-exit-watch"
        )

    async def stop(self) -> None:
        """Backstop shutdown: terminate any residual satellite quickly."""
        self._stopping = True
        if self._watcher_task is not None:
            self._watcher_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._watcher_task
            self._watcher_task = None
        for handle in list(self._handles.values()):
            try:
                await self.terminate(handle, grace=0.2)
            except Exception:  # pragma: no cover - shutdown must not block
                logger.exception("Residual process of %r could not be stopped", handle.plugin_id)

    # ------------------------------------------------------- public API -----

    async def spawn(
        self,
        manifest: PluginManifest,
        data_dir: Path,
        identity: PluginIdentity,
        *,
        limits: RuntimeLimits | None = None,
    ) -> SubprocessHandle:
        """Start ``python -m orbit.sdk.host`` with the plugin's venv interpreter.

        The venv coherence is checked first (ARCH-002/RT-002): no venv, no
        spawn. The identity token is generated by the caller or here and is
        carried by every IPC message (RT-003/DEC-P08).
        """
        if identity.plugin_id in self._handles:
            msg = f"A satellite is already running for plugin {identity.plugin_id!r}"
            raise RuntimeSpawnError(msg)
        python = self._verify_venv(identity)
        data_dir = Path(data_dir)
        data_dir.mkdir(parents=True, exist_ok=True)
        effective_limits = (
            limits
            if limits is not None
            else RuntimeLimits.from_configuration(identity.plugin_id, self._configuration)
        )
        applied, unavailable = apply_preexec_limits(effective_limits)
        preexec = build_preexec(effective_limits)
        token = identity.token or secrets.token_urlsafe(32)
        # The identity token crosses the process boundary; register it on the
        # redactor so no diagnostic log can ever print it in clear (SEC-004).
        register_secret(token)
        argv = [
            str(python),
            "-m",
            "orbit.sdk.host",
            "--manifest",
            str(identity.effective_manifest),
            "--data-dir",
            str(data_dir),
            "--token",
            token,
            "--session",
            identity.session or uuid.uuid4().hex,
            "--instance-id",
            identity.instance_id,
            "--timeout-ms",
            str(self._ipc_timeout_ms),
        ]
        popen_kwargs: dict[str, Any] = {
            "stdin": subprocess.PIPE,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "bufsize": 0,
            "cwd": identity.plugin_dir,
            "env": {
                **os.environ,
                "PYTHONUNBUFFERED": "1",
                "ORBIT_PLUGIN_ID": identity.plugin_id,
                "ORBIT_INSTANCE_ID": identity.instance_id,
                "ORBIT_IPC_TOKEN": token,
            },
        }
        if os.name == "posix":
            # Own the whole tree: a plugin worker must not survive Stop.
            popen_kwargs["start_new_session"] = True
            popen_kwargs["preexec_fn"] = preexec
        elif hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP"):  # pragma: no cover
            popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        try:
            process = subprocess.Popen(argv, **popen_kwargs)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            msg = f"Cannot spawn the Host Agent of {identity.plugin_id!r}: {error}"
            raise RuntimeSpawnError(msg) from error
        assert process.stdout is not None and process.stdin is not None
        connection = IpcConnection(
            StreamTransport(cast("BinaryIO", process.stdout), cast("BinaryIO", process.stdin)),
            role="core",
            token=identity.core_token,
            session=identity.session,
        )
        connection.start()
        providers = (
            self._context_factory.create_providers(
                plugin_id=identity.plugin_id,
                manifest=manifest,
                folder=identity.plugin_dir,
            )
            if self._context_factory is not None
            else SdkProviders()
        )
        handle = SubprocessHandle(
            plugin_id=identity.plugin_id,
            process=process,
            connection=connection,
            started_at=datetime.now(UTC),
            limits_applied=applied,
            limits_unavailable=unavailable,
        )
        bridge = HostAgentBridge(
            connection,
            plugin_id=identity.plugin_id,
            providers=providers,
            event_bus=self._event_bus,
            registration_observer=lambda params: self._observe_registration(handle, params),
            ipc_timeout_ms=self._ipc_timeout_ms,
        )
        handle.bridge = bridge
        bridge.watch_config()
        serve_thread = threading.Thread(
            target=self._serve,
            args=(handle,),
            name=f"orbit-runtime-ipc-{identity.plugin_id}",
            daemon=True,
        )
        handle._serve_thread = serve_thread
        serve_thread.start()
        self._handles[identity.plugin_id] = handle
        self._drain_stderr(handle)
        logger.info(
            "Spawned Host Agent of %r (pid=%d, venv=%s, limits=%s, unavailable=%s)",
            identity.plugin_id,
            handle.pid,
            python,
            applied,
            unavailable,
        )
        return handle

    async def terminate(self, handle: SubprocessHandle, grace: float) -> TerminationReport:
        """Close stdin, wait ``grace``, then SIGTERM/SIGKILL the process group.

        stdin is closed **before** any signal (arch. 09 §4): the Host Agent
        sees EOF and exits cleanly when its hooks cooperate. The group kill
        reaches plugin children in the same session; children that deliberately
        create their own session are beyond what POSIX groups can reach and
        are documented as such (ARCH-007).
        """
        started = time.monotonic()
        # A satellite that died *before* the caller initiated the stop is an
        # incident, even when the compensation path is the first to reap it.
        # Marking the exit expected here would silently swallow a crash during
        # Initialize/Start (arch. 16 §2/§9), so report it first. An intentional
        # stop already sets ``expected_exit`` before calling us and is spared.
        if not handle.expected_exit:
            code = handle.process.poll()
            if code is not None:
                self._report_unexpected_exit(
                    handle, self._exit_info(handle.plugin_id, handle.pid, code)
                )
        handle.expected_exit = True
        handle.terminated = True
        handle.close_stdin()
        graceful = handle.process.poll() is not None
        forced = False
        group_signalled = False
        if not graceful:
            try:
                await asyncio.to_thread(handle.process.wait, timeout=max(0.0, grace))
                graceful = True
            except subprocess.TimeoutExpired:
                logger.warning(
                    "Host Agent of %r ignored graceful shutdown after %.2fs: "
                    "signalling its process group",
                    handle.plugin_id,
                    grace,
                )
                group_signalled = self._signal_group(handle, signal.SIGTERM)
                try:
                    await asyncio.to_thread(handle.process.wait, timeout=_FORCE_WAIT_SECONDS)
                    graceful = True
                except subprocess.TimeoutExpired:
                    forced = True
                    group_signalled = self._signal_group(handle, signal.SIGKILL) or group_signalled
                    try:
                        await asyncio.to_thread(handle.process.wait, timeout=_FORCE_WAIT_SECONDS)
                    except subprocess.TimeoutExpired:  # pragma: no cover - OS anomaly
                        logger.error("Process %d could not be reaped after SIGKILL", handle.pid)
        code = handle.process.poll()
        termination_signal = None
        if code is not None and code < 0:
            termination_signal = -code
            code = None
        self._forget(handle.plugin_id)
        if handle.bridge is not None:
            handle.bridge.stop()
        handle.connection.close()
        report = TerminationReport(
            plugin_id=handle.plugin_id,
            pid=handle.pid,
            graceful=graceful and not forced,
            forced=forced,
            exit_code=code,
            signal=termination_signal,
            duration_seconds=time.monotonic() - started,
            process_group_signalled=group_signalled,
        )
        logger.info("Terminated Host Agent of %r: %s", handle.plugin_id, report)
        return report

    def status(self, plugin_id: str) -> SubprocessStatus | None:
        """Snapshot of one satellite (pid, RSS, CPU, uptime, limits)."""
        handle = self._handles.get(plugin_id)
        if handle is None:
            return None
        return SubprocessStatus(
            plugin_id=plugin_id,
            pid=handle.pid,
            alive=handle.alive,
            up_since=handle.started_at,
            rss_bytes=handle.rss_bytes(),
            cpu_percent=handle.cpu_percent(),
            limits_applied=handle.limits_applied,
            limits_unavailable=handle.limits_unavailable,
        )

    # ------------------------------------------------------------- helpers --

    def _verify_venv(self, identity: PluginIdentity) -> Path:
        venv_dir = identity.plugin_dir / ".orbit" / "venv"
        python = venv_python(venv_dir)
        state_path = identity.plugin_dir / ".orbit" / _VENV_STATE_FILE
        if not python.is_file() or not state_path.is_file():
            msg = (
                f"No coherent dedicated venv for plugin {identity.plugin_id!r}: "
                f"expected {python} and {state_path}. The installation pipeline "
                "must prepare it first (arch. 08 §5)"
            )
            raise VenvNotPreparedError(msg)
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            msg = f"Unreadable venv state for plugin {identity.plugin_id!r}: {error}"
            raise VenvNotPreparedError(msg) from error
        if state.get("plugin_id") != identity.plugin_id or state.get("mode") != "subprocess":
            msg = (
                f"Incoherent venv state for plugin {identity.plugin_id!r}: "
                "the marker belongs to another plugin or mode"
            )
            raise VenvNotPreparedError(msg)
        return python

    def _forget(self, plugin_id: str) -> None:
        handle = self._handles.pop(plugin_id, None)
        if handle is None:
            return
        thread = handle._serve_thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=0.2)

    @staticmethod
    def _observe_registration(
        handle: SubprocessHandle, params: dict[str, Any]
    ) -> dict[str, Any] | None:
        """Keep the handle's read-only registration view in sync."""
        registration_id = str(params["registration_id"])
        if not params.get("removed"):
            handle.registrations[registration_id] = str(params["kind"])
        else:
            handle.registrations.pop(registration_id, None)
        if handle.registration_observer is not None:
            outcome = handle.registration_observer(params)
            if isinstance(outcome, dict):
                return outcome
        return None

    def _serve(self, handle: SubprocessHandle) -> None:
        """Answer plugin→Core IPC requests on a dedicated thread."""
        if handle.bridge is None:  # pragma: no cover - always wired at spawn
            return
        try:
            handle.connection.serve(handle.bridge.handle)
        except Exception:  # pragma: no cover - the reader loop records the cause
            logger.exception("IPC serve loop failed for plugin %r", handle.plugin_id)

    def _drain_stderr(self, handle: SubprocessHandle) -> None:
        """Bounded drain so a chatty agent can never fill the OS pipe."""
        stderr = handle.process.stderr
        if stderr is None:
            return

        def _read() -> None:
            try:
                for line in stderr:
                    handle.stderr_buffer.append(line.decode("utf-8", "replace").strip())
            except (OSError, ValueError):  # pragma: no cover - closing pipe
                pass

        threading.Thread(
            target=_read, name=f"orbit-runtime-stderr-{handle.plugin_id}", daemon=True
        ).start()

    @staticmethod
    def _signal_group(handle: SubprocessHandle, sig: int) -> bool:
        """Signal the whole process group; fall back to the direct child."""
        if os.name == "posix" and hasattr(os, "killpg"):
            try:
                os.killpg(handle.pid, sig)
                return True
            except ProcessLookupError:
                return False
            except PermissionError:  # pragma: no cover - exotic platforms
                pass
        try:
            if sig == signal.SIGTERM:
                handle.process.terminate()
            else:
                handle.process.kill()
        except ProcessLookupError:
            return False
        return False

    async def _watch_exits(self) -> None:
        """Detect unexpected exits and publish the structured incident."""
        try:
            while not self._stopping:
                await asyncio.sleep(_EXIT_POLL_SECONDS)
                for plugin_id, handle in list(self._handles.items()):
                    code = handle.process.poll()
                    if code is None:
                        continue
                    if handle.expected_exit:
                        self._forget(plugin_id)
                        continue
                    self._report_unexpected_exit(
                        handle, self._exit_info(plugin_id, handle.pid, code)
                    )
                    self._forget(plugin_id)
        except asyncio.CancelledError:
            return

    @staticmethod
    def _exit_info(plugin_id: str, pid: int, code: int) -> ProcessExit:
        if code < 0:
            return ProcessExit(plugin_id, pid, None, -code, "signal")
        if code == 0:
            return ProcessExit(plugin_id, pid, 0, None, "clean")
        return ProcessExit(plugin_id, pid, code, None, "exit")

    def _report_unexpected_exit(self, handle: SubprocessHandle, exit_info: ProcessExit) -> None:
        """Publish the incident and notify the LifecycleManager's observer."""
        self._publish_incident(exit_info, handle)
        if handle.exit_observer is not None:
            try:
                handle.exit_observer(exit_info)
            except Exception:  # pragma: no cover - observer isolation
                logger.exception("Exit observer failed for plugin %r", handle.plugin_id)

    def _publish_incident(self, exit_info: ProcessExit, handle: SubprocessHandle) -> None:
        """Publish ``plugin.<id>.process_killed`` on the EventBus."""
        details = exit_info.to_details()
        details["stderr"] = list(handle.stderr_buffer)[-3:]
        try:
            self._event_bus.publish(
                f"plugin.{exit_info.plugin_id}.process_killed",
                {
                    "plugin_id": exit_info.plugin_id,
                    "pid": exit_info.pid,
                    "exit_code": exit_info.exit_code,
                    "signal": exit_info.signal,
                    "reason": exit_info.reason,
                    "graceful": False,
                    "details": details,
                },
                producer=self._producer,
            )
        except Exception:  # pragma: no cover - bus is best-effort (CORE-005)
            logger.exception(
                "Cannot publish the process_killed incident of %r", exit_info.plugin_id
            )
        else:
            logger.error(
                "Subprocess incident of plugin %r: %s (pid=%d)",
                exit_info.plugin_id,
                exit_info.description,
                exit_info.pid,
            )

    @property
    def active_plugin_ids(self) -> tuple[str, ...]:
        """Read-only view of the currently owned satellites."""
        return tuple(sorted(self._handles))

    @property
    def state(self) -> ServiceState:
        """Service state (kept explicit for shutdown diagnostics)."""
        return self._state
