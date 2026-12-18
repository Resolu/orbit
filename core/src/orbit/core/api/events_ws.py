"""Administration WebSocket ``/api/core/events`` (prompt 04-04, DEC-T05).

Single multiplexed channel from the Core EventBus (prompt 01-03) to the UI
clients (web, desktop — arch. 10 §10bis, technology 07 §2):

- **Core-side filtering** (17 §1): only the event families the UI consumes
  leave the Core. The filter is a whitelist of patterns — plugin lifecycle
  (LC-004), plugin health, UI navigation mutations (contract of 03-02) and
  Core configuration. Everything else (plugin business events ``event.*``,
  ``tool.invoked``, …) never reaches a UI client. The WebSocket never
  carries precomputed authorisation decisions (ARCH-004).
- **Envelope** (DEC-T15): ``{seq, type, ts, payload}`` — per-connection
  monotonically increasing ``seq``, ISO 8601 UTC ``ts`` (TIME-001).
- **Backpressure** (DEC-T15): each connection owns a bounded queue; a slow
  client is disconnected (close code 1013) instead of blocking the Core —
  the client then reconnects and reconciles by GET (DEC-T13, CUI-207).
- **Reconciliation, not replay**: the journal of the bus is diagnostic
  (DEC-V24); a reconnecting client MAY send
  ``{"type": "resume", "last_seq": <int>}`` so its sequence numbering
  continues, and MUST rebuild its state by GET (bounded GETs, never an
  unbounded event replay).
- **Heartbeat** (~30 s, DEC-T15): an application-level
  ``{"type": "heartbeat", "seq", "ts"}`` message keeps proxies from closing
  idle connections and lets the client detect dead links.
- **Anti-spam of counters** (CUI-210, STREAM-002): consecutive
  ``plugin.<id>.state.changed`` events for the same plugin are coalesced by
  the hub within a short window (only the latest state is delivered) — the
  UI still applies its own rendering throttle.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

from starlette.websockets import WebSocket

from orbit.core.events.bus import EventBus
from orbit.core.events.model import OrbitEvent
from orbit.core.events.patterns import parse_pattern

logger = logging.getLogger("orbit.core.api.events")

#: Whitelist of event families delivered to UI clients (Core-side filter,
#: arch. 17 §1). Phase 05 will refine it per client permissions; the
#: whitelist shape is already the right seam (no naive broadcast).
UI_EVENT_PATTERNS: Final[tuple[str, ...]] = (
    "plugin.*.state.changed",
    "plugin.*.started",
    "plugin.*.stopping",
    "plugin.*.stopped",
    "plugin.*.process_killed",
    "plugin.*.health.changed",  # published by the HealthMonitor from phase 10
    "ui.navigation.changed",
    "ui.view.changed",  # view descriptor mutations (03-06 §5.2, prompt 04-07)
    "core.config.changed",
    "core.config.invalid",
    # Authorization and capability families consumed by the /permissions
    # (05-04) and /tools (06-03) pages: live grants and access requests
    # (CUI-304 badge, CUI-801 inline updates), the CUI-602 withdrawal
    # signal (LC-006) and the registration/recommendation signals of the
    # tool catalogue. Registered in the bus catalogue since 05-01/05-03/
    # 06-01 but previously filtered out before the fan-out — the pages'
    # WS paths silently received nothing.
    "core.grant.changed",
    "core.access.request.created",
    "core.access.request.decided",
    "plugin.*.capability.registered",
    "plugin.*.capability.withdrawn",
    "core.tool.recommended",
    # NotificationCenter (prompt 09-01, UI-EVOL-01): the bell badge and the
    # panel update in real time, without polling (CUI-1303/1304).
    "core.notification.created",
    "core.notification.read",
    "core.notification.request.resolved",
)

#: Per-connection send-queue bound; a client failing to drain it is
#: disconnected (DEC-T15: bounded send buffer, slow client resynchronised).
CONNECTION_QUEUE_SIZE: Final[int] = 256

#: Default heartbeat interval (DEC-T15: ~30 s).
DEFAULT_HEARTBEAT_SECONDS: Final[float] = 30.0

#: Coalescing window of consecutive ``state.changed`` events for one plugin
#: (CUI-210 anti-spam; STREAM-002 throttling is applied by the UI on top).
DEFAULT_STATE_COALESCE_SECONDS: Final[float] = 0.1

#: WebSocket close code sent to a client that drained too slowly.
CLOSE_TRY_AGAIN_LATER: Final[int] = 1013


class UiEventFilter:
    """Whitelist filter applied Core-side before any fan-out (17 §1)."""

    def __init__(self, patterns: tuple[str, ...] = UI_EVENT_PATTERNS) -> None:
        self._patterns = tuple(parse_pattern(pattern) for pattern in patterns)

    def allows(self, event_type: str) -> bool:
        """Return whether ``event_type`` may be delivered to a UI client."""
        return any(pattern.matches(event_type) for pattern in self._patterns)


def utc_now_iso() -> str:
    """ISO 8601 UTC timestamp of ``now`` (TIME-001)."""
    return datetime.now(UTC).isoformat()


@dataclass(slots=True)
class UiEnvelope:
    """One wire message: the DEC-T15 envelope."""

    seq: int
    type: str
    ts: str
    payload: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return {"seq": self.seq, "type": self.type, "ts": self.ts, "payload": self.payload}


def allocate_seq(connection: Connection) -> int:
    """Allocate the next sequence number of ``connection`` (monotonic)."""
    seq = connection.next_seq
    connection.next_seq += 1
    return seq


@dataclass(slots=True)
class Connection:
    """Server-side state of one connected UI client."""

    websocket: WebSocket
    queue: asyncio.Queue[UiEnvelope]
    #: Next ``seq`` to allocate for this connection.
    next_seq: int = 1
    closed: bool = False


class UiEventHub:
    """Fan-out point between the EventBus and the connected UI clients.

    One hub per Core: it subscribes once to the whitelist patterns of the
    bus and pushes each allowed event into every connection queue (drop →
    disconnect policy, DEC-T15). It also coalesces bursts of
    ``state.changed`` events per plugin (CUI-210).
    """

    def __init__(
        self,
        *,
        filter_: UiEventFilter | None = None,
        state_coalesce_seconds: float = DEFAULT_STATE_COALESCE_SECONDS,
    ) -> None:
        self._filter = filter_ if filter_ is not None else UiEventFilter()
        self._coalesce_seconds = state_coalesce_seconds
        self._connections: list[Connection] = []
        self._unsubscribers: list[Any] = []
        self._pending_state: dict[str, OrbitEvent] = {}
        self._pending_tasks: dict[str, asyncio.Task[None]] = {}

    # ---------------------------------------------------------- lifecycle ---

    def start(self, event_bus: EventBus) -> None:
        """Subscribe the hub to the whitelist patterns of ``event_bus``.

        Raises:
            RuntimeError: If the hub is already started.
        """
        if self._unsubscribers:
            msg = "The UI event hub is already started"
            raise RuntimeError(msg)
        for pattern in UI_EVENT_PATTERNS:
            unsubscribe = event_bus.subscribe(
                pattern,
                self._on_event,
                consumer="core-admin-api.ui-events",
            )
            self._unsubscribers.append(unsubscribe)
        logger.info("UI event hub subscribed to %d event pattern(s)", len(UI_EVENT_PATTERNS))

    def stop(self) -> None:
        """Unsubscribe from the bus and disconnect every client."""
        for unsubscribe in self._unsubscribers:
            unsubscribe()
        self._unsubscribers.clear()
        for task in self._pending_tasks.values():
            task.cancel()
        self._pending_tasks.clear()
        self._pending_state.clear()
        for connection in list(self._connections):
            self._close(connection)
        logger.info("UI event hub stopped")

    # -------------------------------------------------------- connections ---

    def register(self, websocket: WebSocket, *, last_seq: int | None = None) -> Connection:
        """Register a connected client and return its connection state.

        Args:
            websocket: The accepted starlette WebSocket.
            last_seq: Optional client cursor (``resume`` message, DEC-T13):
                the connection's sequence numbering continues after it. No
                replay is performed — the client reconciles by GET.
        """
        start_seq = 1 if last_seq is None else max(last_seq + 1, 1)
        connection = Connection(
            websocket=websocket,
            queue=asyncio.Queue(maxsize=CONNECTION_QUEUE_SIZE),
            next_seq=start_seq,
        )
        self._connections.append(connection)
        logger.info(
            "UI client connected (seq resumes at %d, %d connection(s))",
            start_seq,
            len(self._connections),
        )
        return connection

    def unregister(self, connection: Connection) -> None:
        """Idempotent removal of a closed connection."""
        connection.closed = True
        with contextlib.suppress(ValueError):
            self._connections.remove(connection)

    @property
    def connection_count(self) -> int:
        """Number of currently registered connections (diagnostics)."""
        return len(self._connections)

    # ------------------------------------------------------------ delivery ---

    async def _on_event(self, event: OrbitEvent) -> None:
        """EventBus handler (async: it runs on the Core loop, where the
        coalescing tasks and the queues live). Filter, coalesce then fan
        out — handler failures are isolated by the bus."""
        if not self._filter.allows(event.type):
            return
        if event.type.endswith(".state.changed"):
            self._coalesce_state_change(event)
            return
        self._broadcast(event.type, event.data)

    def _coalesce_state_change(self, event: OrbitEvent) -> None:
        """Coalesce consecutive ``state.changed`` events per plugin
        (CUI-210): only the latest state within the window is delivered."""
        plugin_id = str(event.data.get("plugin_id", ""))
        if not plugin_id:
            self._broadcast(event.type, event.data)
            return
        self._pending_state[plugin_id] = event
        if plugin_id in self._pending_tasks:
            return
        self._pending_tasks[plugin_id] = asyncio.create_task(self._flush_later(plugin_id))

    async def _flush_later(self, plugin_id: str) -> None:
        await asyncio.sleep(self._coalesce_seconds)
        self._pending_tasks.pop(plugin_id, None)
        event = self._pending_state.pop(plugin_id, None)
        if event is not None:
            self._broadcast(event.type, event.data)

    def _broadcast(self, event_type: str, payload: dict[str, Any]) -> None:
        """Deliver one envelope to every connection; a client whose queue is
        saturated is disconnected (resynchronisation by GET, DEC-T13)."""
        for connection in list(self._connections):
            if connection.closed:
                continue
            envelope = UiEnvelope(
                seq=allocate_seq(connection),
                type=event_type,
                ts=utc_now_iso(),
                payload=payload,
            )
            try:
                connection.queue.put_nowait(envelope)
            except asyncio.QueueFull:
                logger.warning(
                    "UI client too slow: disconnecting (close %d) — the client "
                    "will reconnect and reconcile by GET (DEC-T13/DEC-T15)",
                    CLOSE_TRY_AGAIN_LATER,
                )
                self._close(connection, code=CLOSE_TRY_AGAIN_LATER)
                continue

    def _close(self, connection: Connection, *, code: int = 1000) -> None:
        connection.closed = True
        with contextlib.suppress(ValueError):
            self._connections.remove(connection)
        try:
            result = connection.websocket.close(code=code)
        except Exception:  # pragma: no cover - defensive: a closing socket
            return
        if asyncio.iscoroutine(result):
            task = asyncio.create_task(result)
            task.add_done_callback(_consume_close_error)


def _consume_close_error(task: asyncio.Task[None]) -> None:
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        logger.debug("WebSocket close failed: %s", exc)


async def _receive_loop(connection: Connection, hub: UiEventHub) -> None:
    """Read the optional ``resume`` cursor message; ignore the rest — v1 has
    no client→Core commands over this channel (GET is the only upstream)."""
    while True:
        message = await connection.websocket.receive()
        if message.get("type") == "websocket.disconnect":
            return
        _handle_client_message(connection, message)


def _handle_client_message(connection: Connection, message: Mapping[str, Any]) -> None:
    """Handle the optional ``resume`` cursor message (DEC-T13); the
    reconciliation contract is GET-based, never replay-based."""
    text = message.get("text")
    if not text:
        return
    try:
        parsed = json.loads(text)
    except ValueError:
        return
    if isinstance(parsed, dict) and parsed.get("type") == "resume":
        last_seq = parsed.get("last_seq")
        if isinstance(last_seq, int) and last_seq >= 0:
            connection.next_seq = max(last_seq + 1, 1)


async def run_connection(
    connection: Connection,
    *,
    heartbeat_seconds: float,
    hub: UiEventHub,
) -> None:
    """Serve one accepted WebSocket until any side of the link goes away.

    Three tasks per connection: the sender drains the bounded queue (a slow
    client never blocks the Core — DEC-T15), the heartbeat task emits the
    DEC-T15 keepalive and the receiver loop reads (and ignores but for
    ``resume``) inbound messages. The first task to end ends them all.

    Args:
        connection: The connection state registered on the hub.
        heartbeat_seconds: Interval of the keepalive messages.
        hub: The hub owning the connection (for unregistration).
    """

    async def sender() -> None:
        while True:
            envelope = await connection.queue.get()
            if connection.closed:
                return
            await connection.websocket.send_json(envelope.as_dict())

    async def heartbeat() -> None:
        while True:
            await asyncio.sleep(heartbeat_seconds)
            await connection.websocket.send_json(
                UiEnvelope(
                    seq=allocate_seq(connection),
                    type="heartbeat",
                    ts=utc_now_iso(),
                    payload={},
                ).as_dict()
            )

    send_task = asyncio.create_task(sender())
    beat_task = asyncio.create_task(heartbeat())
    receive_task = asyncio.create_task(_receive_loop(connection, hub))
    try:
        done, _pending = await asyncio.wait(
            {send_task, beat_task, receive_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in done:
            if task.cancelled():
                continue
            exc = task.exception()
            if exc is not None:
                logger.debug("UI WebSocket task ended: %s", exc)
    finally:
        hub.unregister(connection)
        for task in (send_task, beat_task, receive_task):
            task.cancel()
        await asyncio.gather(send_task, beat_task, receive_task, return_exceptions=True)


def new_operation_id() -> str:
    """Identifier of one accepted asynchronous administration operation."""
    return f"op_{uuid.uuid4().hex}"
