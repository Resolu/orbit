"""Unit tests for the in-memory event bus (prompt 01-03, arch. 03 §5).

Scenarios (prompt §8): nominal publish/subscribe, unsubscription, hierarchical
patterns, saturation with drop-oldest (CORE-005), failing-handler isolation,
per-producer ordering, bus-stamped meta, payload validation, and the failure
cases (malformed pattern, unknown event type, publish/subscribe while stopped).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable

import pytest
from pydantic import BaseModel

from orbit.core.events.bus import (
    DEFAULT_DIAGNOSTIC_BUFFER_SIZE,
    DEFAULT_SUBSCRIBER_QUEUE_SIZE,
    EventBus,
    EventBusNotRunningError,
    InvalidEventPayloadError,
)
from orbit.core.events.model import (
    UnknownEventTypeError,
    build_core_catalogue,
)
from orbit.core.events.patterns import MalformedEventPatternError


class PingData(BaseModel):
    seq: int
    tag: str = "ping"


@pytest.fixture
def catalogue():
    cat = build_core_catalogue()
    cat.register("test.ping", PingData)
    cat.register("plugin.*.config.changed", PingData)
    return cat


@pytest.fixture
def bus(catalogue):
    return EventBus(catalogue=catalogue, subscriber_queue_size=4, diagnostic_buffer_size=8)


@pytest.fixture
async def running_bus(bus):
    await bus.start()
    try:
        yield bus
    finally:
        await bus.stop()


@pytest.fixture
def producer(running_bus):
    return running_bus.create_producer("core.test")


async def wait_for(condition: Callable[[], bool], timeout: float = 2.0) -> None:
    """Wait until ``condition`` is true, yielding to the loop in between."""
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            pytest.fail("condition not met within timeout")
        await asyncio.sleep(0.01)


# ---------------------------------------------------------------- nominal ---


async def test_publish_then_receive_on_exact_pattern(running_bus, producer) -> None:
    received: list[object] = []
    done = asyncio.Event()

    async def handler(event: object) -> None:
        received.append(event)
        done.set()

    running_bus.subscribe("test.ping", handler, consumer="core.test")
    event = running_bus.publish("test.ping", {"seq": 1}, producer=producer)

    await wait_for(done.is_set)
    assert received == [event]
    assert event.type == "test.ping"
    assert event.data == {"seq": 1, "tag": "ping"}


async def test_unsubscribe_stops_delivery(running_bus, producer) -> None:
    received: list[object] = []
    running_bus.subscribe("test.ping", lambda event: received.append(event), consumer="core.test")()
    running_bus.publish("test.ping", {"seq": 1}, producer=producer)
    await asyncio.sleep(0.05)
    assert received == []


# ------------------------------------------------------------------- meta ---


async def test_meta_is_stamped_by_the_bus(running_bus, producer) -> None:
    events = [running_bus.publish("test.ping", {"seq": seq}, producer=producer) for seq in range(3)]
    ids = {event.meta.event_id for event in events}
    assert len(ids) == 3
    for event in events:
        assert event.meta.producer == "core.test"
        assert event.meta.timestamp.tzinfo is not None
        assert event.meta.timestamp.utcoffset().total_seconds() == 0


async def test_event_is_frozen_against_mutation(producer, bus) -> None:
    await bus.start()
    try:
        event = bus.publish("test.ping", {"seq": 1}, producer=producer)
        with pytest.raises(Exception, match=r"Instance is frozen"):
            event.meta.producer = "other"  # type: ignore[misc]
    finally:
        await bus.stop()


# ---------------------------------------------------------------- patterns ---


async def test_wildcard_receives_all_plugins(running_bus, producer) -> None:
    received: list[str] = []
    done = asyncio.Event()

    async def handler(event) -> None:
        received.append(event.type)
        if len(received) == 2:
            done.set()

    running_bus.subscribe("plugin.*.state.changed", handler, consumer="core.test")
    running_bus.publish(
        "plugin.a.state.changed",
        {"plugin_id": "a", "old_state": None, "new_state": "running"},
        producer=producer,
    )
    running_bus.publish(
        "plugin.b.state.changed",
        {"plugin_id": "b", "old_state": None, "new_state": "running"},
        producer=producer,
    )
    await wait_for(done.is_set)
    assert set(received) == {"plugin.a.state.changed", "plugin.b.state.changed"}


async def test_event_outside_pattern_not_delivered(running_bus, producer) -> None:
    received: list[object] = []
    running_bus.subscribe(
        "plugin.*.state.changed",
        lambda event: received.append(event),
        consumer="core.test",
    )
    running_bus.publish("core.config.changed", {"changed_keys": ["x"]}, producer=producer)
    running_bus.publish("plugin.a.started", {"plugin_id": "a"}, producer=producer)
    await asyncio.sleep(0.05)
    assert received == []


# --------------------------------------------------------------- saturation ---


async def test_slow_subscriber_never_blocks_producer_and_drops_oldest(
    running_bus, producer
) -> None:
    release = asyncio.Event()
    calls: list[int] = []

    async def slow_handler(event) -> None:
        calls.append(event.data["seq"])
        await release.wait()

    running_bus.subscribe("test.ping", slow_handler, consumer="slow")

    running_bus.publish("test.ping", {"seq": 1}, producer=producer)
    await asyncio.sleep(0.05)  # let the drain task pick event 1 and block

    start = time.monotonic()
    for seq in range(2, 11):
        running_bus.publish("test.ping", {"seq": seq}, producer=producer)
    elapsed = time.monotonic() - start

    # The producer is never blocked (CORE-005): 9 synchronous publishes.
    assert elapsed < 0.5
    assert running_bus.dropped_events_total == 5  # events 2..6 dropped
    diagnostics = running_bus.subscriber_diagnostics
    assert len(diagnostics) == 1
    assert diagnostics[0].dropped == 5
    assert diagnostics[0].pending == 4  # events 7..10 queued

    release.set()
    await asyncio.sleep(0.1)
    assert calls == [1, 7, 8, 9, 10]  # drop-oldest kept the newest events


# ---------------------------------------------------------------- isolation ---


async def test_failing_handler_is_isolated_and_logged(running_bus, producer, caplog) -> None:
    received: list[object] = []
    done = asyncio.Event()

    async def failing_handler(event) -> None:
        msg = "subscriber boom"
        raise RuntimeError(msg)

    async def healthy_handler(event) -> None:
        received.append(event)
        done.set()

    running_bus.subscribe("test.ping", failing_handler, consumer="bad")
    running_bus.subscribe("test.ping", healthy_handler, consumer="good")
    event = running_bus.publish("test.ping", {"seq": 1}, producer=producer)

    await wait_for(done.is_set)
    assert received == [event]
    assert any(
        record.levelno == logging.ERROR
        and record.name == "orbit.core.events"
        and "boom" in record.exc_text
        for record in caplog.records
    )


async def test_sync_handler_runs_off_the_loop(running_bus, producer) -> None:
    received: list[object] = []
    done = asyncio.Event()

    def sync_handler(event) -> None:
        received.append(event)
        done.set()

    running_bus.subscribe("test.ping", sync_handler, consumer="core.test")
    running_bus.publish("test.ping", {"seq": 1}, producer=producer)
    await wait_for(done.is_set)
    assert len(received) == 1


# ------------------------------------------------------------------ ordering ---


async def test_total_order_per_producer(running_bus, producer) -> None:
    received: list[int] = []
    done = asyncio.Event()

    async def handler(event) -> None:
        received.append(event.data["seq"])
        if len(received) == 20:
            done.set()

    running_bus.subscribe("test.ping", handler, consumer="core.test")
    for seq in range(20):
        running_bus.publish("test.ping", {"seq": seq}, producer=producer)
        # Yield so the per-subscriber drain task keeps up with the burst
        # (queue size is 4 in this fixture; a synchronous burst larger than
        # the queue legitimately drops events).
        if seq % 4 == 3:
            await asyncio.sleep(0)
    await wait_for(done.is_set)
    assert received == list(range(20))


async def test_no_guaranteed_order_across_producers_but_no_interleaving(
    running_bus,
) -> None:
    received: list[tuple[str, int]] = []
    seen = {"a": 0, "b": 0}
    expected_per_producer = 25
    done = asyncio.Event()

    async def handler(event) -> None:
        tag, seq = event.data["tag"], event.data["seq"]
        received.append((tag, seq))
        seen[tag] += 1
        if seen["a"] == expected_per_producer and seen["b"] == expected_per_producer:
            done.set()

    running_bus.subscribe("test.ping", handler, consumer="core.test")
    producer_a = running_bus.create_producer("core.a")
    producer_b = running_bus.create_producer("core.b")

    async def publish_series(tag: str, producer) -> None:
        for seq in range(expected_per_producer):
            running_bus.publish("test.ping", {"seq": seq, "tag": tag}, producer=producer)
            await asyncio.sleep(0)  # yield: interleaving between producers is allowed

    await asyncio.gather(publish_series("a", producer_a), publish_series("b", producer_b))
    await wait_for(done.is_set)
    for tag in ("a", "b"):
        producer_events = [seq for received_tag, seq in received if received_tag == tag]
        assert producer_events == list(range(expected_per_producer))


# -------------------------------------------------------------- validation ---


async def test_unknown_event_type_rejected(running_bus, producer) -> None:
    with pytest.raises(UnknownEventTypeError):
        running_bus.publish("no.such.type", {}, producer=producer)


async def test_invalid_payload_rejected_at_publish(running_bus, producer) -> None:
    with pytest.raises(InvalidEventPayloadError):
        running_bus.publish("test.ping", {"no_seq": 1}, producer=producer)


async def test_subscribe_to_malformed_pattern_rejected(running_bus) -> None:
    with pytest.raises(MalformedEventPatternError):
        running_bus.subscribe("plugin.**.x", lambda event: None, consumer="core.test")


# ------------------------------------------------------- lifecycle / limits ---


async def test_publish_and_subscribe_require_running_bus(bus) -> None:
    producer = bus.create_producer("core.test")
    with pytest.raises(EventBusNotRunningError):
        bus.publish("test.ping", {"seq": 1}, producer=producer)
    with pytest.raises(EventBusNotRunningError):
        bus.subscribe("test.ping", lambda event: None, consumer="core.test")


async def test_diagnostic_buffer_keeps_last_events(running_bus, producer) -> None:
    assert DEFAULT_DIAGNOSTIC_BUFFER_SIZE == 1000
    assert DEFAULT_SUBSCRIBER_QUEUE_SIZE == 256
    for seq in range(12):
        running_bus.publish("test.ping", {"seq": seq}, producer=producer)
    recent = running_bus.recent_events()
    assert len(recent) == 8  # diagnostic_buffer_size=8 in the fixture
    assert [event.data["seq"] for event in recent] == list(range(4, 12))
    assert [event.data["seq"] for event in running_bus.recent_events(limit=3)] == [
        9,
        10,
        11,
    ]


async def test_stop_journals_pending_events_and_abandons_them(bus, producer, caplog) -> None:
    await bus.start()
    release = asyncio.Event()

    async def slow_handler(event) -> None:
        await release.wait()

    bus.subscribe("test.ping", slow_handler, consumer="slow")
    bus.publish("test.ping", {"seq": 1}, producer=producer)
    await asyncio.sleep(0.05)
    bus.publish("test.ping", {"seq": 2}, producer=producer)
    bus.publish("test.ping", {"seq": 3}, producer=producer)

    with caplog.at_level(logging.INFO, logger="orbit.core.events"):
        await bus.stop()
    release.set()

    assert any(
        "pending" in record.getMessage() and "abandoned" in record.getMessage()
        for record in caplog.records
    )
    with pytest.raises(EventBusNotRunningError):
        bus.publish("test.ping", {"seq": 4}, producer=producer)


async def test_unsubscribe_while_event_is_pending_is_silent(running_bus, producer, caplog) -> None:
    release = asyncio.Event()
    handled: list[int] = []

    async def slow_handler(event) -> None:
        handled.append(event.data["seq"])
        await release.wait()

    unsubscribe = running_bus.subscribe("test.ping", slow_handler, consumer="slow")
    running_bus.publish("test.ping", {"seq": 1}, producer=producer)
    await asyncio.sleep(0.05)
    running_bus.publish("test.ping", {"seq": 2}, producer=producer)
    unsubscribe()
    release.set()
    await asyncio.sleep(0.05)

    assert handled == [1]  # pending delivery abandoned silently
    assert not any(record.levelno >= logging.ERROR for record in caplog.records)
    # The bus remains functional for new subscribers.
    received: list[object] = []
    done = asyncio.Event()

    async def handler(event) -> None:
        received.append(event)
        done.set()

    running_bus.subscribe("test.ping", handler, consumer="core.test")
    running_bus.publish("test.ping", {"seq": 5}, producer=producer)
    await wait_for(done.is_set)
    assert len(received) == 1
