"""Unit tests for the event model and the typed event-type catalogue
(prompt 01-03, arch. 03 §5.3).

Rules under test:
- `OrbitEvent` carries `meta` (unique id, UTC timestamp, verified producer)
  and a `data` payload validated by the event-type schema;
- the catalogue resolves concrete event types (exact or parameterised by a
  pattern) to their payload model; unknown types raise an explicit error.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import BaseModel, ValidationError

from orbit.core.events.model import (
    DuplicateEventTypeError,
    EventMeta,
    EventProducer,
    EventTypeCatalogue,
    OrbitEvent,
    UnknownEventTypeError,
    build_core_catalogue,
)
from orbit.core.events.patterns import MalformedEventPatternError


class PingData(BaseModel):
    seq: int


def test_producer_handle_exposes_identifier() -> None:
    producer = EventProducer("core.config")
    assert producer.identifier == "core.config"


def test_orbit_event_is_immutable() -> None:
    meta = EventMeta(event_id="abc123", timestamp=datetime.now(UTC), producer="core.test")
    event = OrbitEvent(type="test.ping", meta=meta, data={"seq": 1})
    with pytest.raises(ValidationError):
        event.type = "test.pong"  # type: ignore[misc]


def test_core_catalogue_declares_documented_event_types() -> None:
    catalogue = build_core_catalogue()
    assert catalogue.resolve("plugin.gh-connector.state.changed") is catalogue.resolve(
        "plugin.other.state.changed"
    )
    assert catalogue.resolve("core.config.changed")
    assert catalogue.resolve("tool.invoked")


def test_catalogue_resolves_exact_types() -> None:
    catalogue = EventTypeCatalogue()
    catalogue.register("test.ping", PingData)
    assert catalogue.resolve("test.ping") is PingData


def test_catalogue_resolves_parameterised_types() -> None:
    catalogue = EventTypeCatalogue()
    catalogue.register("plugin.*.state.changed", PingData)
    assert catalogue.resolve("plugin.a.state.changed") is PingData


def test_catalogue_exact_registration_takes_precedence() -> None:
    class SpecialPing(PingData):
        pass

    catalogue = EventTypeCatalogue()
    catalogue.register("test.*.ping", PingData)
    catalogue.register("test.special.ping", SpecialPing)
    assert catalogue.resolve("test.other.ping") is PingData
    assert catalogue.resolve("test.special.ping") is SpecialPing


def test_catalogue_rejects_unknown_event_type() -> None:
    catalogue = build_core_catalogue()
    with pytest.raises(UnknownEventTypeError):
        catalogue.resolve("no.such.type")


def test_catalogue_rejects_duplicate_registration() -> None:
    catalogue = EventTypeCatalogue()
    catalogue.register("test.ping", PingData)
    with pytest.raises(DuplicateEventTypeError):
        catalogue.register("test.ping", PingData)


def test_catalogue_rejects_malformed_declaration() -> None:
    catalogue = EventTypeCatalogue()
    with pytest.raises(MalformedEventPatternError):
        catalogue.register("test.**.ping", PingData)


def test_core_state_changed_payload_schema() -> None:
    catalogue = build_core_catalogue()
    model = catalogue.resolve("plugin.a.state.changed")
    payload = model.model_validate({"plugin_id": "a", "old_state": None, "new_state": "running"})
    assert payload.new_state == "running"
    with pytest.raises(ValidationError):
        model.model_validate({"plugin_id": "a"})
