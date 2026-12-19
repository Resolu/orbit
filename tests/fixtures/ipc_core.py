"""Minimal in-memory Core side of ``orbit.ipc/1`` for prompt 03-04 tests.

This is a test double only: it speaks the real wire protocol through
:class:`~orbit.ipc.connection.IpcConnection` but keeps its state in memory.
The shipped Core is deliberately untouched.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import select
import socket
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any

from orbit.ipc.connection import IpcConnection, RpcMessage
from orbit.ipc.framing import ContentLengthFramer, encode_frame
from orbit.ipc.messages import RpcError
from orbit.ipc.transport import StreamTransport


class FakeCoreHost:
    """Answers plugin→Core messages and records what the plugin sent."""

    def __init__(
        self,
        *,
        token: str = "test-token",
        session: str = "test-session",
        config: Mapping[str, Any] | None = None,
        connection: IpcConnection | None = None,
    ) -> None:
        self.connection = connection or IpcConnection(
            StreamTransport(*_socket_pair()[0]), role="core", token=token, session=session
        )
        self.token = token
        self.session = session
        self.config: dict[str, Any] = dict(config or {})
        self.storage: dict[tuple[str, str], dict[str, Any]] = {}
        self.registrations: list[dict[str, Any]] = []
        self.published_views: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []
        self.logs: list[dict[str, Any]] = []
        self.incidents: list[dict[str, Any]] = []
        self._ids = itertools.count(1)
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Start reading and handling plugin messages (once)."""
        self.connection.start()
        self._thread = threading.Thread(
            target=self.connection.serve,
            kwargs={"handler": self._handle, "on_notification": self._notify},
            name="fake-core-serve",
            daemon=True,
        )
        self._thread.start()

    def close(self) -> None:
        """Close the channel and join the serving thread."""
        self.connection.close()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def wait_for(self, predicate: Callable[[], bool], timeout: float = 5.0) -> None:
        """Poll ``predicate`` until true or ``timeout`` expires."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            threading.Event().wait(0.01)
        msg = "FakeCoreHost condition was not met before timeout"
        raise AssertionError(msg)

    # ------------------------------------------------------------- handlers ---

    def _handle(self, message: RpcMessage) -> Any:
        method = message.method
        params = message.params
        if method.startswith("registry/register"):
            entry = dict(params)
            self.registrations.append(entry)
            return {"id": str(params["registration_id"])}
        if method == "registry/unregister":
            identifier = str(params["registration_id"])
            self.registrations = [
                r for r in self.registrations if r["registration_id"] != identifier
            ]
            return {"removed": True}
        if method == "sdk/ui.publishView":
            descriptor = dict(params["descriptor"])
            self.published_views.append(descriptor)
            return {
                "view_id": f"ipc-publish.{params['view_id']}",
                "revision": len(self.published_views),
            }
        if method == "sdk/storage.get":
            return {"document": self.storage.get((str(params["collection"]), str(params["key"])))}
        if method == "sdk/storage.set":
            self.storage[(str(params["collection"]), str(params["key"]))] = dict(params["document"])
            return {"ok": True}
        if method == "sdk/storage.delete":
            removed = self.storage.pop((str(params["collection"]), str(params["key"])), None)
            return {"deleted": removed is not None}
        if method == "sdk/storage.query":
            return {"items": list(self.storage.values()), "next_cursor": None}
        if method == "sdk/storage.stop":
            return {"ok": True}
        if method == "sdk/config.values":
            return {"values": dict(self.config)}
        if method == "sdk/config.get":
            return {"value": self.config.get(str(params["key"]), params.get("default"))}
        if method == "sdk/config.revision":
            return {"revision": self._config_revision()}
        if method == "sdk/config.save":
            patch = dict(params["patch"])
            if params.get("if_revision") not in (None, self._config_revision()):
                raise RpcError("InvalidParams", "conflict: stale revision")
            self.config.update(patch)
            return {"revision": self._config_revision(), "config": dict(self.config)}
        if method == "sdk/events.publish":
            event = {
                "type": str(params["event_type"]),
                "payload": dict(params["payload"]),
                "event_id": uuid.uuid4().hex,
                "timestamp": datetime.now(UTC).isoformat(),
                "producer": f"plugin.{params.get('token', 'unknown')}",
            }
            self.events.append(event)
            return {"event": event}
        if method in {"sdk/events.subscribe", "sdk/events.unsubscribe"}:
            return {"ok": True}
        if method == "sdk/resource.read_bytes":
            return {"data_b64": ""}
        if method == "sdk/resource.read_text":
            return {"text": ""}
        if method == "sdk/resource.exists":
            return {"exists": False}
        if method == "sdk/resource.stamp":
            return {"stamp": None}
        if method == "health/heartbeat":
            return {"ok": True}
        msg = f"FakeCoreHost cannot handle method {method!r}"
        raise RpcError("InvalidRequest", msg)

    def _notify(self, message: RpcMessage) -> None:
        if message.method == "log/emit":
            self.logs.append(dict(message.params))
        elif message.method == "health/report":
            self.incidents.append(dict(message.params))

    def emit_config_change(self, path: str, old: Any, new: Any) -> None:
        """Send one Core-stamped ``sdk/config.changed`` notification."""
        self.connection.notify("sdk/config.changed", {"path": path, "old": old, "new": new})

    def _config_revision(self) -> str:
        canonical = json.dumps(self.config, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _socket_pair() -> tuple[
    tuple[StreamTransport, StreamTransport], tuple[socket.socket, socket.socket]
]:
    """Return two transports and their sockets (kept alive by the caller)."""
    left, right = socket.socketpair()
    return (
        StreamTransport(left.makefile("rb"), left.makefile("wb")),
        StreamTransport(right.makefile("rb"), right.makefile("wb")),
    ), (left, right)


def in_memory_pair(
    *,
    session: str = "pair-session",
    core_token: str = "pair-token",
    host_token: str = "pair-token",
) -> tuple[IpcConnection, IpcConnection, tuple[socket.socket, socket.socket]]:
    """Build two authenticated IPC connections linked by a socket pair.

    ``core_token``/``host_token`` may differ to model a restarted plugin
    still presenting its previous identity token (prompt 11-01).
    """
    transports, sockets = _socket_pair()
    core = IpcConnection(transports[0], role="core", token=core_token, session=session)
    host = IpcConnection(transports[1], role="host", token=host_token, session=session)
    return core, host, sockets


class RawPeer:
    """Write raw frames to a connection and read its raw response frames."""

    def __init__(self, transport: StreamTransport) -> None:
        self._transport = transport
        self._framer = ContentLengthFramer()

    def send(self, message: Mapping[str, Any]) -> None:
        """Send one arbitrary JSON message (possibly schema-invalid)."""
        payload = json.dumps(message).encode("utf-8")
        self._transport.write(encode_frame(payload))

    def send_raw(self, frame: bytes) -> None:
        """Send one arbitrary byte frame (possibly framing-invalid)."""
        self._transport.write(frame)

    def read(self, timeout: float = 2.0) -> Any:
        """Read and decode the first response frame."""
        if self._socket is not None:
            ready, _, _ = select.select([self._socket], [], [], timeout)
            if not ready:
                msg = "No response frame before timeout"
                raise AssertionError(msg)
        chunk = self._transport.read_some(4096)
        if not chunk:
            msg = "The peer closed without a response"
            raise AssertionError(msg)
        frames = self._framer.feed(chunk)
        if not frames:
            msg = "Incomplete response frame"
            raise AssertionError(msg)
        return json.loads(frames[0].decode("utf-8"))


def raw_pair() -> tuple[IpcConnection, RawPeer]:
    """Build one guarded connection and an unguarded raw frame peer."""
    core, host, sockets = in_memory_pair()
    assert isinstance(core._transport, StreamTransport)
    peer = RawPeer(core._transport)
    peer._socket = sockets[0]
    return host, peer
