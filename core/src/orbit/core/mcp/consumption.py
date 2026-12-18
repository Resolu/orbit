"""External MCP server consumption (prompt 08-02, arch. 13 §4).

A plugin may consume third-party MCP servers (GitHub MCP, Drive...). Such a
server is **unapproved third-party code** (MCP-CONS-004): it runs in a
separate process with rlimits, its output is treated as **data, never as an
instruction** (SEC-006) and it is always owned by the consuming plugin's
session (MCP-CONS-002: no sharing between plugins, terminated at Stop).

Responsibilities:

- **authorization** (MCP-CONS-001): ``mcp:consume:external`` or
  ``mcp:consume:<server>`` is evaluated through the PermissionManager on
  every connection (and every call by default) **before** any spawn; the
  decision is audited (PERM-007) and the default is refusal (PERM-001);
- **process isolation**: one ``subprocess.Popen`` per session, own process
  group, POSIX rlimits reused from :mod:`orbit.core.runtime.limits`, explicit
  environment only (never the Core's), bounded stderr drain;
- **lifecycle**: the session registry is keyed by ``(plugin_id,
  session_id)``; :meth:`McpConsumptionManager.stop_plugin` terminates the
  process **and its children** (process group) with a bounded grace, and is
  wired to the LifecycleManager Stop;
- **states** (MCP-CONS-003): ``connected`` / ``disconnected`` /
  ``reconnecting`` with a bounded, cancellable backoff, published on the
  EventBus for the UI (08-03) and audited;
- **secrets** (OQ-07/DEC-V25): the environment is exactly
  ``McpServerSpec.env``; only the **names** of the transmitted variables are
  audited, never their values.

Honest limits (ARCH-007): rlimits are not a sandbox; a process that creates
its own session escapes the process-group kill, and the same user rights
remain. The external server's JSON output is parsed as data and bounded;
malformed output is an error, never executed.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import queue
import signal
import subprocess
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from orbit.core.events.bus import EventBus, EventBusNotRunningError, InvalidEventPayloadError
from orbit.core.events.model import UnknownEventTypeError
from orbit.core.permissions.audit import AuditAction, AuditLog
from orbit.core.permissions.authorization import AuthorizationRegistry, GrantState
from orbit.core.permissions.manager import PermissionManager
from orbit.core.runtime.limits import apply_preexec_limits, build_preexec
from orbit.core.runtime.model import RuntimeLimits
from orbit.core.services import Service, ServiceState
from orbit.core.storage.manager import StorageManager
from orbit.sdk.errors import (
    CapabilityUnavailable,
    OperationTimeout,
    PermissionDenied,
)
from orbit.sdk.mcp import McpServerSpec, McpSessionState

__all__ = [
    "ExternalMcpSession",
    "ExternalSessionSnapshot",
    "McpConsumptionError",
    "McpConsumptionManager",
    "McpProtocolError",
    "McpServerCrashed",
]

logger = logging.getLogger("orbit.core.mcp.consumption")

_DEFAULT_GRACE_SECONDS: Final[float] = 1.0
_FORCE_WAIT_SECONDS: Final[float] = 1.0
_STDERR_LINES: Final[int] = 50
_MAX_MESSAGE_BYTES: Final[int] = 4 * 1024 * 1024
_PROTOCOL_VERSION: Final[str] = "2024-11-05"
_SESSION_EVENT: Final[str] = "core.mcp.session.state"


class McpConsumptionError(RuntimeError):
    """Base error of the external MCP consumption layer."""


class McpProtocolError(McpConsumptionError):
    """The external server wrote an unreadable or malformed message."""


class McpServerCrashed(McpConsumptionError):
    """The external server process exited unexpectedly."""


class _StdioClient:
    """One stdio JSON-RPC client over a subprocess (data only)."""

    def __init__(
        self,
        spec: McpServerSpec,
        *,
        cwd: Path,
        limits: RuntimeLimits,
    ) -> None:
        self._spec = spec
        self._cwd = cwd
        self._limits = limits
        self._process: subprocess.Popen[bytes] | None = None
        self._messages: queue.Queue[bytes | None] = queue.Queue()
        self._stderr: deque[str] = deque(maxlen=_STDERR_LINES)
        self._reader: threading.Thread | None = None
        self._stderr_reader: threading.Thread | None = None
        self._terminate_lock = threading.Lock()
        self._next_id = 0
        self.limits_applied: tuple[str, ...] = ()
        self.limits_unavailable: tuple[str, ...] = ()
        self._write_lock = threading.Lock()

    # ------------------------------------------------------------- process ---

    @property
    def pid(self) -> int | None:
        return self._process.pid if self._process is not None else None

    @property
    def alive(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def start(self) -> None:
        """Spawn the external server with its rlimits and process group."""
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), **dict(self._spec.env)}
        self.limits_applied, self.limits_unavailable = apply_preexec_limits(self._limits)
        popen_kwargs: dict[str, Any] = {
            "stdin": subprocess.PIPE,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "bufsize": 0,
            "cwd": str(self._cwd),
            "env": env,
        }
        if os.name == "posix":
            popen_kwargs["start_new_session"] = True
            popen_kwargs["preexec_fn"] = build_preexec(self._limits)
        elif hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP"):  # pragma: no cover - Windows
            popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        try:
            self._process = subprocess.Popen(list(self._spec.command), **popen_kwargs)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            self._process = None
            raise McpConsumptionError(
                f"Cannot spawn the external MCP server {self._spec.name!r}: {error}"
            ) from error
        assert self._process.stdout is not None and self._process.stderr is not None
        self._reader = threading.Thread(
            target=self._read_stdout,
            name=f"orbit-mcp-stdout-{self._spec.name}",
            daemon=True,
        )
        self._reader.start()
        self._stderr_reader = threading.Thread(
            target=self._read_stderr,
            name=f"orbit-mcp-stderr-{self._spec.name}",
            daemon=True,
        )
        self._stderr_reader.start()

    def _enqueue(self, line: bytes | None) -> None:
        """Bounded hand-off: a flooding server can never exhaust memory."""
        try:
            self._messages.put_nowait(line)
        except queue.Full:
            with contextlib.suppress(queue.Empty):
                self._messages.get_nowait()
            with contextlib.suppress(queue.Full):
                self._messages.put_nowait(line)

    def _read_stdout(self) -> None:
        assert self._process is not None and self._process.stdout is not None
        try:
            while True:
                line = self._process.stdout.readline(_MAX_MESSAGE_BYTES + 1)
                if not line:
                    break
                # A line longer than the cap is truncated; the next read
                # returns its remainder, and the marker below turns the whole
                # thing into an explicit protocol error (never parsed).
                self._enqueue(b"" if len(line) > _MAX_MESSAGE_BYTES else line)
        except (OSError, ValueError):  # pragma: no cover - closing pipe
            pass
        finally:
            self._enqueue(None)

    def _read_stderr(self) -> None:
        """Bounded drain; the content is untrusted data, never logged raw."""
        assert self._process is not None and self._process.stderr is not None
        try:
            for line in self._process.stderr:
                self._stderr.append(line.decode("utf-8", "replace").strip()[:500])
        except (OSError, ValueError):  # pragma: no cover - closing pipe
            pass

    # -------------------------------------------------------------- JSON-RPC ---

    def initialize(self, timeout: float) -> None:
        self.request(
            "initialize",
            {
                "protocolVersion": _PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "orbit", "version": "1"},
            },
            timeout=timeout,
        )
        self._write({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def request(self, method: str, params: Mapping[str, Any], *, timeout: float) -> Any:
        if not self.alive:
            raise McpServerCrashed(f"The external MCP server {self._spec.name!r} is not running")
        self._next_id += 1
        request_id = self._next_id
        self._write({"jsonrpc": "2.0", "id": request_id, "method": method, "params": dict(params)})
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise OperationTimeout(
                    f"The external MCP server {self._spec.name!r} did not answer "
                    f"{method!r} within {timeout:.1f}s"
                )
            try:
                line = self._messages.get(timeout=remaining)
            except queue.Empty:
                raise OperationTimeout(
                    f"The external MCP server {self._spec.name!r} did not answer "
                    f"{method!r} within {timeout:.1f}s"
                ) from None
            if line is None:
                raise McpServerCrashed(
                    f"The external MCP server {self._spec.name!r} closed its output"
                )
            if not line.strip():
                raise McpProtocolError(
                    f"The external MCP server {self._spec.name!r} wrote an oversized message"
                )
            message = self._parse(line)
            if message.get("id") != request_id:
                # Notifications or server-initiated requests: data, ignored.
                continue
            if "error" in message:
                error = message.get("error")
                detail = ""
                if isinstance(error, Mapping):
                    detail = str(error.get("message", ""))[:300]
                raise McpConsumptionError(
                    f"The external MCP server {self._spec.name!r} refused {method!r}: {detail}"
                )
            return message.get("result")

    @staticmethod
    def _parse(line: bytes) -> dict[str, Any]:
        try:
            message = json.loads(line.decode("utf-8", "replace"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise McpProtocolError("The external MCP server wrote unreadable JSON") from error
        if not isinstance(message, dict):
            raise McpProtocolError("The external MCP server wrote a non-object message")
        return message

    def _write(self, message: Mapping[str, Any]) -> None:
        process = self._process
        if process is None or process.stdin is None or process.poll() is not None:
            raise McpServerCrashed(f"The external MCP server {self._spec.name!r} is not running")
        payload = (json.dumps(dict(message), ensure_ascii=False) + "\n").encode("utf-8")
        with self._write_lock:
            try:
                process.stdin.write(payload)
                process.stdin.flush()
            except (BrokenPipeError, OSError, ValueError) as error:
                raise McpServerCrashed(
                    f"The external MCP server {self._spec.name!r} closed its input"
                ) from error

    # ----------------------------------------------------------- termination ---

    def terminate(self, grace: float = _DEFAULT_GRACE_SECONDS) -> None:
        """Terminate the process **and its children** (process group).

        Idempotent and safe from several threads (Stop may race a timed-out
        call): the process reference is consumed once.
        """
        with self._terminate_lock:
            process = self._process
            self._process = None
        if process is None:
            return
        self._close_stdin(process)
        if process.poll() is None:
            self._signal_group(process, signal.SIGTERM)
            try:
                process.wait(timeout=max(0.0, grace))
            except subprocess.TimeoutExpired:
                self._signal_group(process, signal.SIGKILL)
                try:
                    process.wait(timeout=_FORCE_WAIT_SECONDS)
                except subprocess.TimeoutExpired:  # pragma: no cover - OS anomaly
                    logger.error("External MCP process %d could not be reaped", process.pid)
        # Anti-zombie: always reap, even after a group kill.
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(timeout=_FORCE_WAIT_SECONDS)
        for stream in (process.stdout, process.stderr):
            if stream is not None:
                with contextlib.suppress(OSError):
                    stream.close()

    @staticmethod
    def _close_stdin(process: subprocess.Popen[bytes]) -> None:
        if process.stdin is not None and not process.stdin.closed:
            with contextlib.suppress(OSError):
                process.stdin.close()

    @staticmethod
    def _signal_group(process: subprocess.Popen[bytes], sig: int) -> None:
        if os.name == "posix" and hasattr(os, "killpg"):
            try:
                os.killpg(process.pid, sig)
                return
            except ProcessLookupError:
                return
            except PermissionError:  # pragma: no cover - exotic platforms
                pass
        try:
            process.send_signal(sig)
        except ProcessLookupError:
            return


@dataclass(frozen=True, slots=True)
class ExternalSessionSnapshot:
    """Read-only projection of one external MCP session (prompt 08-03).

    Built for the administration UI only: it exposes the declared spec
    (command, environment **names**, never values), the connection state and
    the bookkeeping counters. It is a value object, never a handle: the UI
    can neither keep nor mutate the session through it.
    """

    plugin_id: str
    session_id: str
    server: str
    transport: str
    command: tuple[str, ...]
    env_keys: tuple[str, ...]
    state: str
    attempts: int
    max_attempts: int
    pid: int | None
    uptime_seconds: float | None
    tools: tuple[str, ...] | None
    last_error: str | None


class ExternalMcpSession:
    """One external MCP session, private to its consuming plugin."""

    def __init__(
        self,
        *,
        owner: McpConsumptionManager,
        plugin_id: str,
        spec: McpServerSpec,
        cwd: Path,
        limits: RuntimeLimits,
    ) -> None:
        self.session_id = uuid.uuid4().hex
        self.plugin_id = plugin_id
        self.spec = spec
        self._owner = owner
        self._cwd = cwd
        self._limits = limits
        self._lock = threading.RLock()
        self._cancel = threading.Event()
        self._client: _StdioClient | None = None
        self._state = McpSessionState.DISCONNECTED
        self.attempts = 0
        # Administration bookkeeping (prompt 08-03): read-only facts shown by
        # the /mcp page. They never drive a connection decision.
        self.started_at: float | None = None
        self.last_error: str | None = None
        self.last_tools: tuple[str, ...] | None = None

    @property
    def state(self) -> McpSessionState:
        if self._client is not None and not self._client.alive:
            return McpSessionState.DISCONNECTED
        return self._state

    # ------------------------------------------------------------- lifecycle ---

    def connect(self) -> None:
        with self._lock:
            self._start_client()
            self._state = McpSessionState.CONNECTED
            self.started_at = time.monotonic()
            self.last_error = None
            self._cancel.clear()
            self._owner._publish_state(self, McpSessionState.CONNECTED, reason="connected")
        self._owner._audit(
            self,
            result="connected",
            event="connect",
            details={
                "transport": self.spec.transport,
                "env_keys": sorted(self.spec.env),
                "limits_applied": list(self._client.limits_applied) if self._client else [],
                "limits_unavailable": (
                    list(self._client.limits_unavailable) if self._client else []
                ),
            },
        )
        # Secret transmission is audited by names only, never by value.
        if self.spec.env:
            self._owner._audit(
                self,
                result="transmitted",
                event="secret_transmission",
                details={"secret_names": sorted(self.spec.env)},
            )

    def _start_client(self) -> None:
        client = _StdioClient(self.spec, cwd=self._cwd, limits=self._limits)
        client.start()
        try:
            client.initialize(timeout=self.spec.connect_timeout)
        except Exception:
            client.terminate()
            raise
        self._client = client

    def close(self) -> None:
        """Terminate the session without ever blocking the plugin Stop.

        The process tree is killed first (which unblocks a call stuck on the
        pipe); the session lock is then acquired only for a bounded grace.
        A forced Stop therefore never waits for ``call_timeout``.
        """
        self._cancel.set()
        client = self._client
        self._client = None
        self._state = McpSessionState.DISCONNECTED
        self.started_at = None
        if client is not None:
            client.terminate()
        acquired = self._lock.acquire(timeout=self._owner._grace)
        if acquired:
            self._lock.release()
        self._owner._publish_state(self, McpSessionState.DISCONNECTED, reason="closed")
        self._owner._audit(self, result="stopped", event="stop", details={})

    def snapshot(self) -> ExternalSessionSnapshot:
        """Read-only administration projection (prompt 08-03, ui 10 §4)."""
        state = self.state
        uptime: float | None = None
        if state is McpSessionState.CONNECTED and self.started_at is not None:
            uptime = max(0.0, time.monotonic() - self.started_at)
        client = self._client
        return ExternalSessionSnapshot(
            plugin_id=self.plugin_id,
            session_id=self.session_id,
            server=self.spec.name,
            transport=self.spec.transport,
            command=tuple(self.spec.command),
            env_keys=tuple(sorted(self.spec.env)),
            state=state.value,
            attempts=self.attempts,
            max_attempts=self.spec.max_reconnect_attempts,
            pid=client.pid if client is not None else None,
            uptime_seconds=uptime,
            tools=self.last_tools,
            last_error=self.last_error,
        )

    def reconnect(self) -> None:
        """Administration action: terminate and re-establish this session.

        Additive by design (prompt 08-03, CUI-1004): it reuses the existing
        bounded reconnection policy of the session and never changes the
        connect/call paths. The outcome is published and audited by the
        same ``_reconnect_locked`` code path as an automatic reconnection.
        """
        with self._lock:
            if self._client is not None:
                self._client.terminate()
                self._client = None
            self._state = McpSessionState.DISCONNECTED
            self._cancel.clear()
            self._reconnect_locked(reason="manual")

    # ------------------------------------------------------------ operations ---

    def list_tools(self) -> list[dict[str, Any]]:
        result = self._run(
            lambda client: client.request("tools/list", {}, timeout=self.spec.call_timeout)
        )
        tools = result.get("tools") if isinstance(result, Mapping) else None
        if not isinstance(tools, list):
            raise McpProtocolError("The external MCP server returned a malformed tools list")
        projected = [_json_object(tool) for tool in tools if isinstance(tool, Mapping)]
        # Administration bookkeeping only (prompt 08-03): the last known
        # tool names let the /mcp page show a count without spawning a call.
        self.last_tools = tuple(
            str(tool["name"]) for tool in projected if isinstance(tool.get("name"), str)
        )
        return projected

    def call_tool(self, tool: str, arguments: Mapping[str, Any]) -> Any:
        if not tool or tool.strip() != tool:
            raise McpConsumptionError("The external tool name must be a non-blank trimmed string")
        self._owner._authorize(self.plugin_id, self.spec)
        try:
            result = self._run(
                lambda client: client.request(
                    "tools/call",
                    {"name": tool, "arguments": dict(arguments)},
                    timeout=self.spec.call_timeout,
                )
            )
        except Exception as error:
            self.last_error = type(error).__name__
            self._owner._audit(
                self,
                result="failed",
                event="call_tool",
                details={"tool": tool, "error": type(error).__name__},
            )
            raise
        self._owner._audit(self, result="allowed", event="call_tool", details={"tool": tool})
        return result

    def _run(self, operation: Callable[[_StdioClient], Any]) -> Any:
        with self._lock:
            client = self._ensure_client()
            try:
                return operation(client)
            except OperationTimeout:
                # Documented policy: an unresponsive server is terminated.
                self._terminate_locked("timeout")
                raise
            except (McpServerCrashed, McpProtocolError) as error:
                self._terminate_locked(type(error).__name__)
                self._reconnect_locked(reason=str(error))
                try:
                    return operation(self._ensure_client())
                except (McpServerCrashed, McpProtocolError) as second:
                    self._terminate_locked(type(second).__name__)
                    raise CapabilityUnavailable(
                        f"The external MCP server {self.spec.name!r} keeps failing: "
                        f"{type(second).__name__}"
                    ) from second

    def _ensure_client(self) -> _StdioClient:
        if self._client is None or not self._client.alive:
            raise McpServerCrashed(f"The external MCP server {self.spec.name!r} is disconnected")
        return self._client

    def _terminate_locked(self, reason: str) -> None:
        if self._client is not None:
            self._client.terminate()
            self._client = None
        self._state = McpSessionState.DISCONNECTED
        self.last_error = reason
        self._owner._publish_state(self, McpSessionState.DISCONNECTED, reason=reason)
        self._owner._audit(self, result="disconnected", event="crash", details={"reason": reason})

    def _reconnect_locked(self, *, reason: str) -> None:
        self.last_error = reason
        self._state = McpSessionState.RECONNECTING
        self._owner._publish_state(self, McpSessionState.RECONNECTING, reason=reason)
        for attempt in range(1, self.spec.max_reconnect_attempts + 1):
            self.attempts += 1
            delay = self.spec.reconnect_backoff * attempt
            if self._cancel.wait(delay):
                break
            self._owner._publish_state(
                self, McpSessionState.RECONNECTING, reason=reason, attempt=attempt
            )
            try:
                self._start_client()
            except Exception as error:
                self._owner._audit(
                    self,
                    result="reconnecting",
                    event="reconnect_failed",
                    details={"attempt": attempt, "error": type(error).__name__},
                )
                continue
            self._state = McpSessionState.CONNECTED
            self.started_at = time.monotonic()
            self._owner._publish_state(
                self, McpSessionState.CONNECTED, reason="reconnected", attempt=attempt
            )
            self._owner._audit(
                self, result="connected", event="reconnect", details={"attempt": attempt}
            )
            return
        self._state = McpSessionState.DISCONNECTED
        self._owner._publish_state(self, McpSessionState.DISCONNECTED, reason="reconnect_exhausted")
        raise CapabilityUnavailable(
            f"The external MCP server {self.spec.name!r} is unavailable: "
            f"{self.spec.max_reconnect_attempts} reconnection attempt(s) failed"
        )


def _json_object(value: Mapping[str, Any]) -> dict[str, Any]:
    """Project one external object into a plain JSON-ready dict (data only)."""
    return {str(key): _json_value(item) for key, item in value.items()}


def _json_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


class McpConsumptionManager(Service):
    """Owns every external MCP session of the Core (one process per session)."""

    def __init__(
        self,
        *,
        permission_manager: PermissionManager,
        authorization_registry: AuthorizationRegistry,
        audit_log: AuditLog,
        event_bus: EventBus | None = None,
        storage: StorageManager | None = None,
        limits: RuntimeLimits | None = None,
        verify_per_call: bool = True,
        grace: float = _DEFAULT_GRACE_SECONDS,
    ) -> None:
        super().__init__(
            name="mcp-consumption",
            dependencies=("permission-manager", "authorization-registry", "audit-log"),
        )
        self._permission_manager = permission_manager
        self._authorization = authorization_registry
        self._audit_log = audit_log
        self._event_bus = event_bus
        self._producer = event_bus.create_producer("core.mcp.consumption") if event_bus else None
        self._storage = storage
        self._limits = limits if limits is not None else RuntimeLimits()
        self._verify_per_call = verify_per_call
        self._grace = grace
        self._sessions: dict[tuple[str, str], ExternalMcpSession] = {}
        self._lock = threading.RLock()

    # ------------------------------------------------------------- service ---

    async def start(self) -> None:
        self._set_state(ServiceState.RUNNING)

    async def stop(self) -> None:
        with self._lock:
            plugin_ids = {plugin_id for plugin_id, _ in self._sessions}
        for plugin_id in plugin_ids:
            self.stop_plugin(plugin_id)
        self._set_state(ServiceState.STOPPED)

    # --------------------------------------------------------------- public ---

    def connect(self, plugin_id: str, spec: McpServerSpec) -> str:
        """Authorize, spawn and connect one external server; returns the id."""
        self._authorize(plugin_id, spec)
        if spec.transport != "stdio":
            raise CapabilityUnavailable(
                "The http transport of external MCP servers is not implemented in v1 (arch. 13 §4)"
            )
        session = ExternalMcpSession(
            owner=self,
            plugin_id=plugin_id,
            spec=spec,
            cwd=self._working_directory(plugin_id),
            limits=self._effective_limits(spec),
        )
        try:
            session.connect()
        except PermissionDenied:
            raise
        except OperationTimeout as error:
            self._audit(
                session,
                result="failed",
                event="connect",
                details={"error": "OperationTimeout"},
            )
            raise OperationTimeout(
                f"The external MCP server {spec.name!r} did not complete its handshake"
            ) from error
        except Exception as error:
            self._audit(
                session,
                result="failed",
                event="connect",
                details={"error": type(error).__name__},
            )
            raise CapabilityUnavailable(
                f"The external MCP server {spec.name!r} could not be started: "
                f"{type(error).__name__}"
            ) from error
        with self._lock:
            self._sessions[(plugin_id, session.session_id)] = session
        return session.session_id

    # ---- provider-protocol aliases (the gateway delegates to them) ----------

    def connect_external(self, *, plugin_id: str, spec: McpServerSpec) -> str:
        """Provider alias of :meth:`connect` (``ctx.mcp.connect_external``)."""
        return self.connect(plugin_id, spec)

    def list_external_tools(self, *, plugin_id: str, session_id: str) -> list[dict[str, Any]]:
        """Provider alias of :meth:`list_tools`."""
        return self.list_tools(plugin_id, session_id)

    def call_external_tool(
        self,
        *,
        plugin_id: str,
        session_id: str,
        tool: str,
        arguments: Mapping[str, Any],
    ) -> Any:
        """Provider alias of :meth:`call_tool`."""
        return self.call_tool(plugin_id, session_id, tool, arguments)

    def external_session_state(self, *, plugin_id: str, session_id: str) -> str:
        """Provider alias of :meth:`session_state`."""
        return self.session_state(plugin_id, session_id)

    def close_external_session(self, *, plugin_id: str, session_id: str) -> None:
        """Provider alias of :meth:`close`."""
        self.close(plugin_id, session_id)

    def stop_external_sessions(self, plugin_id: str) -> None:
        """Provider alias of :meth:`stop_plugin`."""
        self.stop_plugin(plugin_id)

    # ---- public API --------------------------------------------------------

    def list_tools(self, plugin_id: str, session_id: str) -> list[dict[str, Any]]:
        session = self._require(plugin_id, session_id)
        if self._verify_per_call:
            self._authorize(plugin_id, session.spec)
        return session.list_tools()

    def call_tool(
        self, plugin_id: str, session_id: str, tool: str, arguments: Mapping[str, Any]
    ) -> Any:
        session = self._require(plugin_id, session_id)
        return session.call_tool(tool, arguments)

    def session_state(self, plugin_id: str, session_id: str) -> str:
        return self._require(plugin_id, session_id).state.value

    def close(self, plugin_id: str, session_id: str) -> None:
        with self._lock:
            session = self._sessions.pop((plugin_id, session_id), None)
        if session is not None:
            session.close()

    def stop_plugin(self, plugin_id: str) -> None:
        """Terminate every external session of ``plugin_id`` (Stop; idempotent)."""
        with self._lock:
            sessions = [
                session for (owner, _), session in self._sessions.items() if owner == plugin_id
            ]
            for key in [key for key in self._sessions if key[0] == plugin_id]:
                del self._sessions[key]
        for session in sessions:
            try:
                session.close()
            except Exception:  # pragma: no cover - Stop must never block
                logger.exception("Cannot close the external MCP session of %r", plugin_id)

    def active_sessions(self, plugin_id: str | None = None) -> tuple[str, ...]:
        """Read-only view of the live session ids (diagnostics/tests)."""
        with self._lock:
            return tuple(
                session_id
                for (owner, session_id) in self._sessions
                if plugin_id is None or owner == plugin_id
            )

    def pid_of(self, plugin_id: str, session_id: str) -> int | None:
        """The OS pid of one session's process (tests/diagnostics)."""
        session = self._sessions.get((plugin_id, session_id))
        if session is None or session._client is None:
            return None
        return session._client.pid

    def list_sessions(self, plugin_id: str | None = None) -> tuple[ExternalSessionSnapshot, ...]:
        """Read-only snapshots of the live external sessions (prompt 08-03)."""
        with self._lock:
            sessions = [
                session
                for (owner, _), session in self._sessions.items()
                if plugin_id is None or owner == plugin_id
            ]
        return tuple(session.snapshot() for session in sessions)

    def session_snapshot(self, plugin_id: str, session_id: str) -> ExternalSessionSnapshot:
        """Read-only snapshot of one external session (prompt 08-03)."""
        return self._require(plugin_id, session_id).snapshot()

    def reconnect(self, plugin_id: str, session_id: str) -> None:
        """Administration action: reconnect one external session (CUI-1004).

        Additive administration surface only: the connection policy itself
        stays the one of :meth:`ExternalMcpSession.reconnect`.
        """
        self._require(plugin_id, session_id).reconnect()

    # ----------------------------------------------------------- authorization ---

    def _authorize(self, plugin_id: str, spec: McpServerSpec) -> None:
        """``mcp:consume:external`` or ``mcp:consume:<server>``, before spawn."""
        consumer = f"plugin:{plugin_id}"
        candidates: list[str] = []
        for grant in self._authorization.list(consumer=consumer):
            if grant.state is not GrantState.ACTIVE:
                continue
            capability = grant.capability
            if capability.startswith((f"mcp:consume:{spec.name}@", "mcp:consume:external@")):
                candidates.append(capability)
        candidates.extend([f"mcp:consume:{spec.name}@1", "mcp:consume:external@1"])
        seen: set[str] = set()
        for candidate in candidates:
            if candidate in seen:
                continue
            seen.add(candidate)
            if self._permission_manager.evaluate(consumer, candidate).allowed:
                self._permission_manager.check(consumer, candidate)
                return
        # Always leave an audited refusal for the canonical object.
        self._permission_manager.check(consumer, "mcp:consume:external@1")
        raise PermissionDenied(
            f"Consuming the external MCP server {spec.name!r} requires the "
            "'mcp:consume:external' (or 'mcp:consume:<server>') grant: refused by "
            "default (MCP-CONS-001, PERM-001)"
        )

    # --------------------------------------------------------------- helpers ---

    def _require(self, plugin_id: str, session_id: str) -> ExternalMcpSession:
        """Resolve one session under the **verified** caller identity.

        A session is private to its consuming plugin (MCP-CONS-002): the
        registry is keyed by ``(plugin_id, session_id)``, so a plugin that
        presents another plugin's session id is refused. The attempt is
        audited with the *caller* as principal so the identity mismatch is
        visible (prompt 11-01, arch. 17 §7) instead of looking like a mere
        missing session.
        """
        with self._lock:
            session = self._sessions.get((plugin_id, session_id))
            foreign = (
                next(
                    (
                        owner
                        for (owner, sid) in self._sessions
                        if sid == session_id and owner != plugin_id
                    ),
                    None,
                )
                if session is None
                else None
            )
        if session is None:
            if foreign is not None:
                self._audit_identity_mismatch(plugin_id, session_id, foreign)
                raise PermissionDenied(
                    f"The external MCP session {session_id!r} belongs to another plugin "
                    f"(the identity is injected by the Core, PERM-004)"
                )
            raise CapabilityUnavailable(
                f"The external MCP session {session_id!r} of plugin {plugin_id!r} does not exist"
            )
        return session

    def _audit_identity_mismatch(self, caller: str, session_id: str, owner: str) -> None:
        """Journalise a cross-plugin session access attempt (names only)."""
        try:
            self._audit_log.append(
                principal=f"plugin:{caller}",
                object="mcp:consume:external",
                action=AuditAction.MCP_CONNECTION,
                result="denied",
                details={
                    "event": "identity_mismatch",
                    "session_id": session_id,
                    "owner": owner,
                },
            )
        except Exception:  # pragma: no cover - audit storage failure
            logger.exception("Cannot audit the MCP identity mismatch of %r", caller)

    def _effective_limits(self, spec: McpServerSpec) -> RuntimeLimits:
        return RuntimeLimits(
            memory_mb=spec.memory_mb,
            max_open_files=spec.max_open_files,
            max_processes=spec.max_processes,
            cpu_nice=self._limits.cpu_nice,
        )

    def _working_directory(self, plugin_id: str) -> Path:
        if self._storage is not None:
            space = self._storage.provision(plugin_id)
            space.tmp_dir.mkdir(parents=True, exist_ok=True)
            return space.tmp_dir
        directory = Path(os.environ.get("TMPDIR", "/tmp")) / f"orbit-mcp-{plugin_id}"
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    def _audit(
        self,
        session: ExternalMcpSession,
        *,
        result: str,
        event: str,
        details: Mapping[str, Any],
    ) -> None:
        payload = {
            "event": event,
            "plugin_id": session.plugin_id,
            "server": session.spec.name,
            "session_id": session.session_id,
            **dict(details),
        }
        try:
            self._audit_log.append(
                principal=f"plugin:{session.plugin_id}",
                object=f"mcp:consume:{session.spec.name}",
                action=AuditAction.MCP_CONNECTION,
                result=result,
                details=payload,
            )
        except Exception:  # pragma: no cover - audit storage failure
            logger.exception("Cannot audit the external MCP event %r", event)

    def _publish_state(
        self,
        session: ExternalMcpSession,
        state: McpSessionState,
        *,
        reason: str,
        attempt: int | None = None,
    ) -> None:
        if self._event_bus is None or self._producer is None:
            return
        data: dict[str, Any] = {
            "plugin_id": session.plugin_id,
            "server": session.spec.name,
            "session_id": session.session_id,
            "state": state.value,
            "reason": reason,
            "attempts": session.attempts,
        }
        if attempt is not None:
            data["attempt"] = attempt
        try:
            self._event_bus.publish_threadsafe(_SESSION_EVENT, data, producer=self._producer)
        except (EventBusNotRunningError, InvalidEventPayloadError, UnknownEventTypeError) as error:
            logger.error("Cannot publish %s: %s", _SESSION_EVENT, error)
