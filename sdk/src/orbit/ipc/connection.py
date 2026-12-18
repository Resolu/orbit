"""Bidirectional ``orbit.ipc/1`` connection over a :class:`Transport`.

One connection owns:

* a single writer lock (framed messages are never interleaved);
* a reader thread that decodes frames, validates them and routes responses to
  waiting callers or requests to an inbound queue;
* a ``serve`` loop (called from the agent's own thread) which handles inbound
  requests one at a time, so plugin hooks never run on the reader thread and
  can themselves call back over the same channel without deadlocking.

Every message is authenticated (token + session, DEC-P08) and every request
is bounded (RT-003). A framing, schema or authentication failure closes the
channel with an explicit, observable error — never a silent desynchronisation.
"""

from __future__ import annotations

import itertools
import json
import logging
import queue
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from orbit.ipc._constants import (
    DEFAULT_REQUEST_TIMEOUT_MS,
    MAX_PAYLOAD_BYTES,
    PROTOCOL_ID,
)
from orbit.ipc.framing import ContentLengthFramer, encode_frame
from orbit.ipc.messages import RpcError, error_from_mapping
from orbit.ipc.schema import (
    IpcSchemaError,
    validate_envelope,
    validate_error,
    validate_result,
)
from orbit.ipc.transport import Transport

__all__ = ["IpcConnection", "RpcMessage"]

logger = logging.getLogger("orbit.ipc")


@dataclass(frozen=True, slots=True)
class RpcMessage:
    """One validated inbound JSON-RPC message."""

    method: str
    params: Mapping[str, Any]
    identifier: int | str | None


@dataclass(slots=True)
class _Pending:
    event: threading.Event = field(default_factory=threading.Event)
    result: Any = None
    error: RpcError | None = None


class IpcConnection:
    """Full-duplex JSON-RPC connection; safe to call from several threads."""

    def __init__(
        self,
        transport: Transport,
        *,
        role: str,
        token: str | None = None,
        session: str | None = None,
        max_payload: int = MAX_PAYLOAD_BYTES,
    ) -> None:
        """Build a connection over ``transport``.

        Args:
            transport: Any byte channel (stdio, socket, test double).
            role: ``"host"`` or ``"core"``, used in diagnostic messages only.
            token: Expected identity token; every message must repeat it.
            session: Expected session identifier; every message must repeat it.
        """
        if role not in ("host", "core"):
            msg = f"Invalid IPC role {role!r}: expected 'host' or 'core'"
            raise ValueError(msg)
        self._transport = transport
        self._role = role
        self._token = token
        self._session = session
        self._framer = ContentLengthFramer(max_payload)
        self._write_lock = threading.Lock()
        # Prefix the ids: both peers run their own counter, and a core→host
        # request id would otherwise collide with a host→core one.
        self._ids = itertools.count(1)
        self._id_prefix = f"{role}-"
        self._pending: dict[int | str, _Pending] = {}
        self._pending_lock = threading.Lock()
        self._inbound: queue.Queue[RpcMessage | None] = queue.Queue()
        self._closed = threading.Event()
        self._reader: threading.Thread | None = None
        self._last_error: RpcError | None = None

    # ------------------------------------------------------------- state ---

    @property
    def closed(self) -> bool:
        """Whether the channel is closed (clean EOF or explicit failure)."""
        return self._closed.is_set()

    @property
    def last_error(self) -> RpcError | None:
        """First explicit protocol/transport error, if any."""
        return self._last_error

    def wait_closed(self, timeout: float) -> bool:
        """Wait until the reader loop exits; returns False on timeout."""
        return self._closed.wait(timeout)

    def start(self) -> None:
        """Start the background reader thread (exactly once)."""
        if self._reader is not None:
            msg = "The IPC reader thread is already started"
            raise RuntimeError(msg)
        self._reader = threading.Thread(
            target=self._read_loop, name=f"orbit-ipc-{self._role}-reader", daemon=True
        )
        self._reader.start()

    def close(self) -> None:
        """Close the channel and unblock every pending caller and server."""
        if self._closed.is_set():
            return
        self._closed.set()
        try:
            self._transport.close()
        finally:
            with self._pending_lock:
                pending = list(self._pending.values())
                self._pending.clear()
            for item in pending:
                item.error = RpcError("InternalError", "The IPC channel was closed")
                item.event.set()
            self._inbound.put_nowait(None)

    # ------------------------------------------------------------- writes ---

    def _write(self, message: Mapping[str, Any]) -> None:
        payload = json.dumps(message, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        frame = encode_frame(payload, max_payload=self._framer.max_payload)
        with self._write_lock:
            if self._closed.is_set():
                msg = "The IPC channel is closed: message not sent"
                raise RpcError("InternalError", msg)
            self._transport.write(frame)

    def _common(self) -> dict[str, Any]:
        return {"protocol": PROTOCOL_ID, "token": self._token, "session": self._session}

    def request(
        self,
        method: str,
        params: Mapping[str, Any],
        *,
        timeout_ms: int = DEFAULT_REQUEST_TIMEOUT_MS,
    ) -> Any:
        """Send one bounded request and return its result.

        Raises:
            RpcError: Structured error returned by the peer, authentication or
                schema failure, or ``OperationTimeout`` when the deadline fires.
        """
        if timeout_ms <= 0:
            msg = f"The request timeout must be > 0, got {timeout_ms}"
            raise ValueError(msg)
        identifier = f"{self._id_prefix}{next(self._ids)}"
        full = dict(self._common())
        full.update(params)
        full["protocol"] = PROTOCOL_ID
        message = {"jsonrpc": "2.0", "id": identifier, "method": method, "params": full}
        try:
            validate_envelope(message)
        except IpcSchemaError as error:
            raise RpcError("InvalidRequest", str(error)) from error
        pending = _Pending()
        with self._pending_lock:
            self._pending[identifier] = pending
        try:
            self._write(message)
            if not pending.event.wait(timeout_ms / 1000):
                raise RpcError(
                    "OperationTimeout",
                    f"orbit.ipc request {method!r} timed out after {timeout_ms} ms (RT-003)",
                )
        finally:
            with self._pending_lock:
                self._pending.pop(identifier, None)
        if pending.error is not None:
            raise pending.error
        return pending.result

    def notify(self, method: str, params: Mapping[str, Any]) -> None:
        """Send one JSON-RPC notification (no id, no response)."""
        full = dict(self._common())
        full.update(params)
        full["protocol"] = PROTOCOL_ID
        message = {"jsonrpc": "2.0", "method": method, "params": full}
        try:
            validate_envelope(message)
        except IpcSchemaError as error:
            raise RpcError("InvalidRequest", str(error)) from error
        self._write(message)

    def respond(
        self,
        identifier: int | str,
        *,
        method: str,
        result: Any = None,
        error: RpcError | None = None,
    ) -> None:
        """Send the response of an inbound request."""
        message: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": identifier,
            "params": dict(self._common()),
        }
        if error is not None:
            message["error"] = error.to_mapping()
        else:
            try:
                validate_result(method, result)
            except IpcSchemaError as schema_error:
                failure = RpcError("ProtocolError", str(schema_error))
                message["error"] = failure.to_mapping()
            else:
                message["result"] = {} if result is None else result
        self._write(message)

    def _send_error(self, identifier: int | str | None, error: RpcError) -> None:
        if identifier is None:
            return
        message: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": identifier,
            "params": dict(self._common()),
            "error": error.to_mapping(),
        }
        try:
            self._write(message)
        except RpcError:
            return  # the channel is already closed; the error is recorded

    # ------------------------------------------------------------- reads ---

    def _authenticate(self, message: Mapping[str, Any]) -> RpcError | None:
        params = message["params"]
        if self._token is not None and params.get("token") != self._token:
            # Incident journalised on the Core and Host sides alike: a stale
            # token (plugin restarted) or a foreign process is refused, and
            # the refusal is observable. The token itself is never logged.
            logger.warning(
                "IPC authentication refused (%s side): identity token mismatch "
                "— stale or foreign session (DEC-P08)",
                self._role,
            )
            return RpcError(
                "AuthenticationError",
                "The IPC identity token does not match this session (DEC-P08)",
            )
        if self._session is not None and params.get("session") != self._session:
            logger.warning(
                "IPC authentication refused (%s side): session mismatch (DEC-P08)",
                self._role,
            )
            return RpcError(
                "AuthenticationError",
                "The IPC session does not match this session (DEC-P08)",
            )
        return None

    def _read_loop(self) -> None:
        try:
            while not self._closed.is_set():
                chunk = self._transport.read_some(4096)
                if not chunk:
                    break  # clean stdin closure: the host exits normally
                for payload in self._framer.feed(chunk):
                    self._dispatch(payload)
        except Exception as error:
            self._fail(
                RpcError(
                    "ProtocolError",
                    f"{type(error).__name__}: {error} (the IPC channel is closed)",
                )
            )
        finally:
            self.close()

    def _dispatch(self, payload: bytes) -> None:
        try:
            message = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            self._fail(RpcError("ProtocolError", f"Invalid UTF-8 JSON payload: {error}"))
            return
        if not isinstance(message, dict):
            self._fail(RpcError("ProtocolError", "An orbit.ipc payload must be a JSON object"))
            return
        is_response = "result" in message or "error" in message
        if is_response:
            self._dispatch_response(message)
            return
        try:
            validate_envelope(message)
        except IpcSchemaError as error:
            self._fail_inbound(message, RpcError("InvalidRequest", str(error)))
            return
        auth_error = self._authenticate(message)
        if auth_error is not None:
            self._fail_inbound(message, auth_error)
            return
        self._inbound.put_nowait(
            RpcMessage(
                method=str(message["method"]),
                params=message["params"],
                identifier=message.get("id"),
            )
        )

    def _dispatch_response(self, message: Mapping[str, Any]) -> None:
        try:
            allowed = {"jsonrpc", "id", "params", "result", "error"}
            unknown = sorted(set(message) - allowed)
            if unknown:
                msg = f"Response contains unknown field(s): {', '.join(unknown)}"
                raise IpcSchemaError(msg)
            if message.get("jsonrpc") != "2.0" or "id" not in message:
                msg = "A JSON-RPC response must carry jsonrpc='2.0' and an id"
                raise IpcSchemaError(msg)
            params = message.get("params")
            if not isinstance(params, Mapping) or params.get("protocol") != PROTOCOL_ID:
                msg = f"A response must negotiate {PROTOCOL_ID} in params"
                raise IpcSchemaError(msg)
            if "result" in message and "error" in message:
                msg = "A response cannot carry both 'result' and 'error'"
                raise IpcSchemaError(msg)
        except IpcSchemaError as error:
            self._fail(RpcError("ProtocolError", str(error)))
            return
        auth_error = self._authenticate(message)
        if auth_error is not None:
            self._fail(auth_error)
            return
        identifier = message["id"]
        with self._pending_lock:
            pending = self._pending.get(identifier)
        if pending is None:
            # Late response to a timed-out request: ignored, not a protocol
            # error — the deadline already produced the explicit timeout.
            return
        if "error" in message:
            try:
                validate_error(message["error"])
            except IpcSchemaError as error:
                pending.error = RpcError("ProtocolError", str(error))
            else:
                pending.error = error_from_mapping(message["error"])
        else:
            pending.result = message.get("result", {})
        pending.event.set()

    def _fail_inbound(self, message: Mapping[str, Any], error: RpcError) -> None:
        """Refuse one inbound message explicitly, then close the channel."""
        self._send_error(message.get("id"), error)
        self._fail(error)

    def _fail(self, error: RpcError) -> None:
        """Record the first error, unblock callers and close the transport."""
        if self._last_error is None:
            self._last_error = error
        with self._pending_lock:
            pending = list(self._pending.values())
            self._pending.clear()
        for item in pending:
            item.error = error
            item.event.set()
        self.close()

    # ------------------------------------------------------------- server ---

    def serve(
        self,
        handler: Callable[[RpcMessage], Any],
        *,
        on_notification: Callable[[RpcMessage], None] | None = None,
    ) -> None:
        """Handle inbound messages until the channel closes.

        Requests (with an ``id``) are dispatched to ``handler`` and answered;
        notifications are handed to ``on_notification``. ``handler`` runs in
        this thread, never on the reader thread.
        """
        while True:
            item = self._inbound.get()
            if item is None:
                break
            if item.identifier is None:
                if on_notification is not None:
                    on_notification(item)
                continue
            try:
                result = handler(item)
                self.respond(item.identifier, method=item.method, result=result)
            except RpcError as error:
                self.respond(item.identifier, method=item.method, error=error)
            except Exception as error:
                failure = RpcError("InternalError", f"{type(error).__name__}: {error}")
                self.respond(item.identifier, method=item.method, error=failure)
