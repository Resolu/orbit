"""Hierarchical event-type patterns (prompt 01-03, architecture 03 §5.3).

An event type or subscription pattern is a dot-separated sequence of segments
(ex. ``plugin.github-connector.state.changed``). A pattern may contain a
``*`` wildcard, which matches **exactly one** segment: a wildcard never
crosses segment boundaries and multi-segment globs (``**``) are forbidden.

Segment grammar: ``[a-z0-9][a-z0-9_-]*``, or the single character ``*`` for a
wildcard segment (patterns only — a concrete event type never contains a
wildcard).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

_SEGMENT_RE: Final[re.Pattern[str]] = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_WILDCARD: Final[str] = "*"


class MalformedEventPatternError(ValueError):
    """Raised when an event type or a subscription pattern is malformed."""


@dataclass(frozen=True, slots=True)
class EventPattern:
    """Parsed hierarchical pattern; ``*`` matches exactly one segment."""

    raw: str
    segments: tuple[str, ...]

    def matches(self, event_type: str) -> bool:
        """Return whether the concrete ``event_type`` matches this pattern."""
        return pattern_matches(self, parse_event_type(event_type))


def _parse_segments(raw: str, *, allow_wildcard: bool) -> tuple[str, ...]:
    if not raw:
        msg = "Event pattern must not be empty"
        raise MalformedEventPatternError(msg)
    segments: list[str] = []
    for segment in raw.split("."):
        if segment == _WILDCARD and allow_wildcard:
            segments.append(segment)
            continue
        if not _SEGMENT_RE.fullmatch(segment):
            msg = (
                f"Invalid segment {segment!r} in event pattern {raw!r}: segments must "
                "match [a-z0-9][a-z0-9_-]*"
                + (" (or be the whole-segment wildcard '*')" if allow_wildcard else "")
            )
            raise MalformedEventPatternError(msg)
        segments.append(segment)
    return tuple(segments)


def parse_pattern(pattern: str) -> EventPattern:
    """Parse and validate a subscription pattern.

    Raises:
        MalformedEventPatternError: If the pattern is empty, contains an empty
            segment, or contains a segment that is neither a valid literal nor
            the whole-segment wildcard ``*``.
    """
    return EventPattern(raw=pattern, segments=_parse_segments(pattern, allow_wildcard=True))


def parse_event_type(event_type: str) -> tuple[str, ...]:
    """Parse and validate a concrete event type (wildcards are rejected).

    Raises:
        MalformedEventPatternError: If the event type is malformed or contains
            a wildcard.
    """
    return _parse_segments(event_type, allow_wildcard=False)


def pattern_matches(pattern: EventPattern, event_type_segments: tuple[str, ...]) -> bool:
    """Segment-by-segment match: ``*`` consumes exactly one segment."""
    if len(pattern.segments) != len(event_type_segments):
        return False
    return all(
        expected in (_WILDCARD, actual)
        for expected, actual in zip(pattern.segments, event_type_segments, strict=True)
    )
