"""Native ``time.*`` tools (prompt 06-02, arch. 14 §6, DEC-V27).

Two trivial, ``safe`` tools: the current time and conversions between
timestamps and zones. **UTC by default** (TIME-001: ISO 8601 UTC); an
explicit ``tz`` argument (IANA name, ``zoneinfo``) localises the answer —
a deliberately stateless contract with no hidden machine locale.

Both tools are candidates of the configurable safe list (arch. 12 §3
"horloge"); the default list ships them auto-accepted, and a human can
empty the list to refuse every native tool by default.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from orbit.core.tools.native.spec import NativeTool
from orbit.sdk.errors import ValidationFailed
from orbit.sdk.tools import ToolDefinition

__all__ = ["build_datetime_tools", "datetime_result"]

_MAX_TZ_LENGTH = 64

_OUTPUT_SCHEMA = {
    "type": "object",
    "required": ["utc_iso", "iso", "epoch_ms", "timezone"],
    "properties": {
        "utc_iso": {"type": "string"},
        "iso": {"type": "string"},
        "epoch_ms": {"type": "integer"},
        "timezone": {"type": "string"},
    },
}


def _zone(name: str) -> Any:
    """Resolve an IANA timezone name (UTC for an absent/empty argument)."""
    if not name:
        return UTC
    if len(name) > _MAX_TZ_LENGTH:
        raise ValidationFailed(f"The tz argument is too long (max {_MAX_TZ_LENGTH})")
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, KeyError) as error:
        raise ValidationFailed(f"Unknown timezone {name!r} (an IANA name is expected)") from error


def datetime_result(moment: datetime) -> dict[str, Any]:
    """The uniform answer shape of the datetime tools (ISO 8601, TIME-001)."""
    return {
        "utc_iso": moment.astimezone(UTC).isoformat(),
        "iso": moment.isoformat(),
        "epoch_ms": int(moment.timestamp() * 1000),
        "timezone": str(moment.tzinfo),
    }


def _now(args: Mapping[str, Any]) -> dict[str, Any]:
    zone = _zone(str(args.get("tz", "")))
    return datetime_result(datetime.now(zone))


def _convert(args: Mapping[str, Any]) -> dict[str, Any]:
    zone = _zone(str(args.get("tz", "")))
    value = args["value"]
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError as error:
            raise ValidationFailed(
                "The value argument is not a valid ISO 8601 timestamp"
            ) from error
        if parsed.tzinfo is None:
            # A naive timestamp is interpreted as UTC, never as the machine
            # local time: the contract stays deterministic (TIME-001).
            parsed = parsed.replace(tzinfo=UTC)
        return datetime_result(parsed.astimezone(zone))
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValidationFailed("The value argument must be an ISO 8601 string or a number")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValidationFailed("The value argument must be a finite epoch")
    try:
        parsed = datetime.fromtimestamp(value, tz=UTC)
    except (OverflowError, OSError, ValueError) as error:
        raise ValidationFailed("The epoch value is out of the supported range") from error
    return datetime_result(parsed.astimezone(zone))


def build_datetime_tools() -> list[NativeTool]:
    """The native datetime tools of the virtual provider ``core``."""
    now = ToolDefinition(
        name="time.now",
        version="1.0.0",
        description=(
            "Returns the current time as ISO 8601 (UTC by default; pass tz with an "
            "IANA name such as Europe/Paris for a localised answer). Safe: purely "
            "informational."
        ),
        input_schema={
            "type": "object",
            "properties": {"tz": {"type": "string", "maxLength": _MAX_TZ_LENGTH}},
            "additionalProperties": False,
        },
        output_schema=_OUTPUT_SCHEMA,
        idempotent=False,
        risk="safe",
        audited=False,
        timeout_default=10.0,
    )
    convert = ToolDefinition(
        name="time.convert",
        version="1.0.0",
        description=(
            "Converts a timestamp (ISO 8601 string or epoch seconds) to ISO 8601 "
            "in the requested zone (UTC by default). A naive timestamp is read as "
            "UTC. Safe: purely informational."
        ),
        input_schema={
            "type": "object",
            "required": ["value"],
            "properties": {
                "value": {
                    "oneOf": [
                        {"type": "string", "maxLength": 64},
                        {"type": "number"},
                    ]
                },
                "tz": {"type": "string", "maxLength": _MAX_TZ_LENGTH},
            },
            "additionalProperties": False,
        },
        output_schema=_OUTPUT_SCHEMA,
        idempotent=True,
        risk="safe",
        audited=False,
        timeout_default=10.0,
    )
    return [NativeTool(now, _now), NativeTool(convert, _convert)]
