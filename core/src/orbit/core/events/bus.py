"""In-memory typed hierarchical event bus (prompt 01-03, arch. 03 §5, DEC-P04).

Design (arch. 03 §5.2/§5.3):

- **Non-blocking producers** (CORE-005): ``publish`` is synchronous and never
  awaits; each subscriber owns a bounded ``asyncio.Queue``. On saturation the
  oldest queued event is dropped (drop-oldest) and the counter-performance is
  journaled with a per-subscriber dropped counter.
- **Per-producer total order**: a sequential producer publishes from a single
  task without awaiting between events, so its events are enqueued — and
  therefore delivered per subscriber — in emission order. No order is
  guaranteed across producers. Documented limitation: a strictly synchronous
  burst larger than a subscriber queue can drop events before the drain task
  is scheduled; async producers naturally yield between publishes (the
  default queue of 256 leaves ample headroom).
- **Ordered handler execution**: one drain task per subscriber consumes its
  queue and invokes the handler in order. Async handlers run on the loop;
  sync handlers run off the loop via ``asyncio.to_thread`` (the loop default
  bounded ``ThreadPoolExecutor``; a shared, explicitly bounded Core executor
  may supersede this when the lifecycle work of phase 02 lands).
- **Handler isolation**: an exception raised by a handler is journaled and
  never propagates to the publisher nor to other subscribers.
- **Diagnostic journal**: a bounded circular buffer (default 1 000 events)
  keeps the last published events for diagnostics. It is *not* an audit log:
  it is rotating, best-effort and has no probative value (the append-only
  AuditLog arrives in phase 05).
- **Best-effort semantics**: events are lost on crash or on shutdown (pending
  queue entries are journaled — counts only — then abandoned). The interface
  stays compatible with a future selective persistence (OQ-06/DEC-V24).

Not implemented here, by scope: authorisation per event type (phase 05 — the
``consumer`` principal is accepted and documented as the planned extension
point; publication by plugins goes through the SDK in phase 03, ARCH-003),
persistence/replay, delivery guarantees.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from abc import abstractmethod
from collections import deque
from collections.abc import Awaitable, Callable, Mapping, Sequence
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, cast

from pydantic import ValidationError

from orbit.core.events.model import (
    EventMeta,
    EventProducer,
    EventTypeCatalogue,
    OrbitEvent,
    build_core_catalogue,
)
from orbit.core.events.patterns import (
    EventPattern,
    parse_event_type,
    parse_pattern,
    pattern_matches,
)
from orbit.core.services import Service, ServiceState

if TYPE_CHECKING:
    pass

logger = logging.getLogger("orbit.core.events")

#: Maximum number of events buffered per subscriber before drop-oldest.
DEFAULT_SUBSCRIBER_QUEUE_SIZE: int = 256

#: Number of last events kept in the diagnostic journal (arch. 03 §5.2).
DEFAULT_DIAGNOSTIC_BUFFER_SIZE: int = 1000

#: Upper bound for a worker thread waiting for its publication to be accepted
#: by the Core loop.  The loop itself never waits: subscribers are still fed
#: through their bounded queues (CORE-005).  A stopped or wedged Core loop must
#: fail a registration explicitly instead of leaving a plugin hook thread hung.
THREADSAFE_PUBLISH_TIMEOUT_SECONDS: float = 5.0

SyncEventHandler = Callable[[OrbitEvent], None]
AsyncEventHandler = Callable[[OrbitEvent], Awaitable[None]]
EventHandler = SyncEventHandler | AsyncEventHandler
Unsubscribe = Callable[[], None]


class EventBusError(RuntimeError):
    """Base class for event-bus errors."""


class EventBusNotRunningError(EventBusError):
    """Raised when publishing or subscribing while the bus is not running."""


class InvalidEventPayloadError(EventBusError):
    """Raised when a payload does not validate against the event-type schema."""

    def __init__(self, event_type: str, cause: ValidationError) -> None:
        super().__init__(f"Invalid payload for event type {event_type!r}: {cause}")
        self.event_type = event_type
        self.cause = cause


class IEventBus:
    """Public contract of the event bus (arch. 03 §3 pseudo-code).

    The signatures refine the documented pseudo-code: ``publish`` takes the
    event type, the raw payload and a producer handle so that ``meta`` is
    always stamped by the bus (never caller-declared); ``subscribe`` requires
    the ``consumer`` principal.

    Extension point (phase 05, documented not implemented): authorisation per
    event type will be checked against the ``consumer`` principal at
    subscription/publication time (arch. 12 §5); plugin publication goes
    through the SDK proxies (phase 03, ARCH-003).
    """

    @abstractmethod
    def publish(
        self,
        event_type: str,
        data: Mapping[str, Any],
        *,
        producer: EventProducer,
    ) -> OrbitEvent:
        """Validate, stamp and dispatch an event; returns the stamped event."""

    @abstractmethod
    def publish_threadsafe(
        self,
        event_type: str,
        data: Mapping[str, Any],
        *,
        producer: EventProducer,
    ) -> OrbitEvent:
        """Publish from a worker thread without mutating loop-bound queues."""

    @abstractmethod
    def subscribe(self, pattern: str, handler: EventHandler, *, consumer: str) -> Unsubscribe:
        """Subscribe ``handler`` to ``pattern``; returns the unsubscription."""


@dataclass
class SubscriberDiagnostics:
    """Diagnostic snapshot of one subscriber (feeds 02-06 diagnostics)."""

    consumer: str
    pattern: str
    pending: int
    dropped: int


class _Subscriber:
    """Internal per-subscriber state: queue, drain task and counters."""

    __slots__ = ("consumer", "drain_task", "dropped", "handler", "pattern", "queue")

    def __init__(
        self,
        pattern: EventPattern,
        handler: EventHandler,
        consumer: str,
        queue_size: int,
    ) -> None:
        self.pattern = pattern
        self.handler = handler
        self.consumer = consumer
        self.queue: asyncio.Queue[OrbitEvent] = asyncio.Queue(maxsize=queue_size)
        self.drain_task: asyncio.Task[None] | None = None
        self.dropped = 0


class EventBus(IEventBus, Service):
    """The Core in-memory event bus, started/stopped with the Core.

    The bus never blocks the asyncio loop (DEC-P02, CORE-005): ``publish`` is
    synchronous, queues are bounded, slow subscribers drain independently.
    """

    def __init__(
        self,
        *,
        catalogue: EventTypeCatalogue | None = None,
        subscriber_queue_size: int = DEFAULT_SUBSCRIBER_QUEUE_SIZE,
        diagnostic_buffer_size: int = DEFAULT_DIAGNOSTIC_BUFFER_SIZE,
    ) -> None:
        super().__init__(name="event_bus", dependencies=())
        if subscriber_queue_size < 1:
            msg = "subscriber_queue_size must be >= 1"
            raise ValueError(msg)
        if diagnostic_buffer_size < 1:
            msg = "diagnostic_buffer_size must be >= 1"
            raise ValueError(msg)
        self._catalogue = catalogue if catalogue is not None else build_core_catalogue()
        self._queue_size = subscriber_queue_size
        self._journal: deque[OrbitEvent] = deque(maxlen=diagnostic_buffer_size)
        self._subscribers: list[_Subscriber] = []
        self._dropped_total = 0
        self._loop: asyncio.AbstractEventLoop | None = None

    # ------------------------------------------------------------ lifecycle ---

    async def start(self) -> None:
        """Start the bus (no background work: drains are per-subscription)."""
        self._loop = asyncio.get_running_loop()
        self._dropped_total = 0
        self._set_state(ServiceState.RUNNING)
        logger.info(
            "Event bus started (in-memory, DEC-P04): subscriber queue size=%d, "
            "diagnostic buffer size=%d, declared event types: %s",
            self._queue_size,
            self._journal.maxlen,
            ", ".join(self.declared_event_types),
        )

    async def stop(self) -> None:
        """Stop the bus; pending per-subscriber events are counted, journaled,
        then abandoned (best-effort semantics, arch. 03 §5.2)."""
        for subscriber in self._subscribers:
            pending = subscriber.queue.qsize()
            logger.info(
                "Event bus stopping: subscriber %r (pattern %r) has %d pending "
                "event(s); abandoned (best-effort, arch. 03 §5.2)",
                subscriber.consumer,
                subscriber.pattern.raw,
                pending,
            )
            if subscriber.drain_task is not None:
                subscriber.drain_task.cancel()
        self._subscribers.clear()
        self._set_state(ServiceState.STOPPED)
        self._loop = None

    # ------------------------------------------------------------- producers ---

    def create_producer(self, identifier: str) -> EventProducer:
        """Return the opaque producer handle for ``identifier``.

        Only Core components publish in v1 (plugins go through the SDK in
        phase 03, ARCH-003); the handle lets the bus stamp the verified
        producer in ``meta`` without trusting caller-writable fields.
        """
        if not identifier:
            msg = "Producer identifier must not be empty"
            raise ValueError(msg)
        return EventProducer(identifier)

    # --------------------------------------------------------------- publish ---

    def publish(
        self,
        event_type: str,
        data: Mapping[str, Any],
        *,
        producer: EventProducer,
    ) -> OrbitEvent:
        """Validate, stamp and dispatch an event.

        Raises:
            EventBusNotRunningError: If the bus is not running.
            UnknownEventTypeError: If ``event_type`` is not declared.
            InvalidEventPayloadError: If ``data`` fails the type's schema.
        """
        self._require_running()
        payload_model = self._catalogue.resolve(event_type)
        try:
            payload = payload_model.model_validate(data)
        except ValidationError as error:
            raise InvalidEventPayloadError(event_type, error) from error
        event = OrbitEvent(
            type=event_type,
            meta=EventMeta(
                event_id=uuid.uuid4().hex,
                timestamp=datetime.now(UTC),
                producer=producer.identifier,
            ),
            data=payload.model_dump(mode="json"),
        )
        self._journal.append(event)
        segments = parse_event_type(event_type)
        for subscriber in self._subscribers:
            if pattern_matches(subscriber.pattern, segments):
                self._enqueue(subscriber, event)
        logger.debug(
            "Event %s (%s) published by %s",
            event.meta.event_id,
            event_type,
            producer.identifier,
        )
        return event

    def publish_threadsafe(
        self,
        event_type: str,
        data: Mapping[str, Any],
        *,
        producer: EventProducer,
    ) -> OrbitEvent:
        """Publish synchronously from a worker thread on the bus' loop.

        Lifecycle hooks are synchronous and run through ``asyncio.to_thread``.
        The normal :meth:`publish` path intentionally remains a fast, same-loop
        operation, but Pydantic validation and ``asyncio.Queue`` mutations must
        not be performed by that worker.  Marshal the complete publication to
        the loop and wait for its result so callers retain synchronous error and
        ordering semantics.
        """
        loop = self._loop
        if loop is None or loop.is_closed() or not loop.is_running():
            raise EventBusNotRunningError(
                "The event bus has no running Core loop for thread-safe publication"
            )
        try:
            current_loop = asyncio.get_running_loop()
        except RuntimeError:
            current_loop = None
        if current_loop is loop:
            return self.publish(event_type, data, producer=producer)

        result: Future[OrbitEvent] = Future()

        def publish_on_loop() -> None:
            if result.cancelled():
                return
            try:
                result.set_result(self.publish(event_type, data, producer=producer))
            except BaseException as error:
                result.set_exception(error)

        try:
            loop.call_soon_threadsafe(publish_on_loop)
        except RuntimeError as error:
            msg = "The event bus loop is not available for thread-safe publication"
            raise EventBusNotRunningError(msg) from error
        try:
            return result.result(timeout=THREADSAFE_PUBLISH_TIMEOUT_SECONDS)
        except FutureTimeoutError as error:
            # ``cancel`` makes a callback which has not started a no-op.  If
            # it already started, it will have completed the future before
            # this exception can be observed, so a failed caller never leaves
            # an unobserved late publication behind.
            result.cancel()
            raise EventBusNotRunningError(
                "Timed out waiting for the Core loop to accept a thread-safe event publication"
            ) from error

    def _enqueue(self, subscriber: _Subscriber, event: OrbitEvent) -> None:
        while True:
            try:
                subscriber.queue.put_nowait(event)
                return
            except asyncio.QueueFull:
                try:
                    subscriber.queue.get_nowait()
                except asyncio.QueueEmpty:  # pragma: no cover - race guard
                    continue
                subscriber.dropped += 1
                self._dropped_total += 1
                logger.warning(
                    "Event queue saturated for subscriber %r (pattern %r): dropped "
                    "oldest event (total dropped for this subscriber: %d) — CORE-005",
                    subscriber.consumer,
                    subscriber.pattern.raw,
                    subscriber.dropped,
                )

    # ------------------------------------------------------------- subscribe ---

    def subscribe(self, pattern: str, handler: EventHandler, *, consumer: str) -> Unsubscribe:
        """Subscribe ``handler`` to ``pattern``; returns the unsubscription.

        The ``consumer`` principal is recorded for diagnostics; authorisation
        per event type is a phase-05 extension and is NOT checked here.

        Raises:
            EventBusNotRunningError: If the bus is not running.
            MalformedEventPatternError: If ``pattern`` is malformed.
        """
        self._require_running()
        parsed = parse_pattern(pattern)
        subscriber = _Subscriber(parsed, handler, consumer, self._queue_size)
        subscriber.drain_task = asyncio.create_task(
            self._drain(subscriber), name=f"orbit-event-drain-{consumer}"
        )
        self._subscribers.append(subscriber)
        logger.debug("Subscriber %r subscribed to %r", consumer, parsed.raw)
        return lambda: self._unsubscribe(subscriber)

    def _unsubscribe(self, subscriber: _Subscriber) -> None:
        """Idempotent unsubscription; pending deliveries are abandoned
        silently (no error, prompt §12)."""
        try:
            self._subscribers.remove(subscriber)
        except ValueError:
            return
        if subscriber.drain_task is not None:
            subscriber.drain_task.cancel()
            subscriber.drain_task = None

    async def _drain(self, subscriber: _Subscriber) -> None:
        """Deliver queued events in order, isolating handler failures."""
        while True:
            event = await subscriber.queue.get()
            try:
                await self._invoke_handler(subscriber, event)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception(
                    "Event handler of subscriber %r (pattern %r) failed on event %s",
                    subscriber.consumer,
                    subscriber.pattern.raw,
                    event.meta.event_id,
                )

    async def _invoke_handler(self, subscriber: _Subscriber, event: OrbitEvent) -> None:
        handler = subscriber.handler
        if asyncio.iscoroutinefunction(handler):
            async_handler = cast(AsyncEventHandler, handler)
            await async_handler(event)
        else:
            sync_handler = cast(SyncEventHandler, handler)
            await asyncio.to_thread(sync_handler, event)

    # ------------------------------------------------------------ diagnostics ---

    def recent_events(self, *, limit: int | None = None) -> list[OrbitEvent]:
        """Return the last published events (oldest first), bounded by the
        journal size or ``limit``. Diagnostic only — not an audit trail."""
        events: Sequence[OrbitEvent] = self._journal
        if limit is not None:
            if limit < 0:
                msg = "limit must be >= 0"
                raise ValueError(msg)
            events = list(self._journal)[-limit:] if limit else []
        return list(events)

    @property
    def dropped_events_total(self) -> int:
        """Total number of events dropped by drop-oldest since the last start."""
        return self._dropped_total

    @property
    def subscriber_diagnostics(self) -> tuple[SubscriberDiagnostics, ...]:
        """Snapshot of the current subscribers (pending/dropped counters)."""
        return tuple(
            SubscriberDiagnostics(
                consumer=subscriber.consumer,
                pattern=subscriber.pattern.raw,
                pending=subscriber.queue.qsize(),
                dropped=subscriber.dropped,
            )
            for subscriber in self._subscribers
        )

    @property
    def declared_event_types(self) -> tuple[str, ...]:
        """Raw declarations of the catalogue (exact types then patterns)."""
        return tuple(self._catalogue.declarations())

    def _require_running(self) -> None:
        if self._state is not ServiceState.RUNNING:
            msg = f"The event bus is not running (state: {self._state.value})"
            raise EventBusNotRunningError(msg)
