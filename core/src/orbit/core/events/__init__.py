"""Event bus of the Orbit Core (prompt 01-03, arch. 03 §5, DEC-P04).

In-memory typed hierarchical pub/sub: non-blocking producers (CORE-005),
per-producer total order, isolated handlers, bounded diagnostic journal.
Authorisation per event type (phase 05) and plugin publication through the
SDK (phase 03, ARCH-003) are documented extension points, not implemented
here; persistence is deliberately out of scope (OQ-06/DEC-V24).
"""

from __future__ import annotations

from orbit.core.events.bus import (
    DEFAULT_DIAGNOSTIC_BUFFER_SIZE,
    DEFAULT_SUBSCRIBER_QUEUE_SIZE,
    AsyncEventHandler,
    EventBus,
    EventBusError,
    EventBusNotRunningError,
    EventHandler,
    IEventBus,
    InvalidEventPayloadError,
    SubscriberDiagnostics,
    SyncEventHandler,
    Unsubscribe,
)
from orbit.core.events.model import (
    ConfigChange,
    ConfigChangedData,
    ConfigInvalidData,
    DuplicateEventTypeError,
    EventMeta,
    EventProducer,
    EventTypeCatalogue,
    OrbitEvent,
    PluginStateChangedData,
    ProcessKilledData,
    ToolInvokedData,
    UnknownEventTypeError,
    build_core_catalogue,
)
from orbit.core.events.patterns import (
    EventPattern,
    MalformedEventPatternError,
    parse_event_type,
    parse_pattern,
    pattern_matches,
)

__all__ = [
    "DEFAULT_DIAGNOSTIC_BUFFER_SIZE",
    "DEFAULT_SUBSCRIBER_QUEUE_SIZE",
    "AsyncEventHandler",
    "ConfigChange",
    "ConfigChangedData",
    "ConfigInvalidData",
    "DuplicateEventTypeError",
    "EventBus",
    "EventBusError",
    "EventBusNotRunningError",
    "EventHandler",
    "EventMeta",
    "EventPattern",
    "EventProducer",
    "EventTypeCatalogue",
    "IEventBus",
    "InvalidEventPayloadError",
    "MalformedEventPatternError",
    "OrbitEvent",
    "PluginStateChangedData",
    "ProcessKilledData",
    "SubscriberDiagnostics",
    "SyncEventHandler",
    "ToolInvokedData",
    "UnknownEventTypeError",
    "Unsubscribe",
    "build_core_catalogue",
    "parse_event_type",
    "parse_pattern",
    "pattern_matches",
]
