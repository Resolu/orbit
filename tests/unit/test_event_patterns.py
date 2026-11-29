"""Unit tests for hierarchical event patterns (prompt 01-03, arch. 03 §5.3).

Rules under test:
- patterns are dotted segment sequences; `*` matches exactly one segment;
- a wildcard never crosses segment boundaries (no glob `**`);
- malformed patterns raise an explicit error.
"""

from __future__ import annotations

import pytest

from orbit.core.events.patterns import (
    EventPattern,
    MalformedEventPatternError,
    parse_event_type,
    parse_pattern,
    pattern_matches,
)


def test_exact_pattern_parses_into_segments() -> None:
    pattern = parse_pattern("plugin.a.state.changed")
    assert pattern.raw == "plugin.a.state.changed"
    assert pattern.segments == ("plugin", "a", "state", "changed")


def test_exact_pattern_matches_exact_event_type() -> None:
    assert parse_pattern("plugin.a.state.changed").matches("plugin.a.state.changed")


def test_wildcard_matches_exactly_one_segment() -> None:
    pattern = parse_pattern("plugin.*.state.changed")
    assert pattern.matches("plugin.a.state.changed")
    assert pattern.matches("plugin.github-connector.state.changed")


def test_wildcard_does_not_cross_segment_boundaries() -> None:
    pattern = parse_pattern("plugin.*.state.changed")
    assert not pattern.matches("plugin.a.b.state.changed")
    assert not pattern.matches("plugin.state.changed")


def test_event_outside_pattern_is_not_delivered() -> None:
    pattern = parse_pattern("plugin.*.state.changed")
    assert not pattern.matches("core.config.changed")
    assert not pattern.matches("plugin.a.config.changed")


def test_leading_and_middle_wildcards() -> None:
    assert parse_pattern("*.state.changed").matches("plugin.state.changed")
    assert not parse_pattern("*.state.changed").matches("plugin.a.state.changed")
    assert parse_pattern("plugin.*.*.changed").matches("plugin.a.b.changed")
    assert not parse_pattern("plugin.*.*.changed").matches("plugin.a.b.c.changed")


def test_pattern_matches_helper_agrees_with_method() -> None:
    pattern = parse_pattern("plugin.*.state.changed")
    segments = parse_event_type("plugin.a.state.changed")
    assert pattern_matches(pattern, segments)


def test_parse_event_type_rejects_wildcards() -> None:
    with pytest.raises(MalformedEventPatternError):
        parse_event_type("plugin.*.state.changed")


@pytest.mark.parametrize(
    ("malformed", "reason"),
    [
        ("", "empty pattern"),
        (".", "only a dot"),
        ("plugin.", "trailing dot leaves an empty segment"),
        (".changed", "leading dot leaves an empty segment"),
        ("plugin..changed", "empty middle segment"),
        ("plugin.**.changed", "multi-segment glob is forbidden"),
        ("plu*gin", "wildcard must be a whole segment"),
        ("Plugin.A", "uppercase segments are rejected"),
        ("plugin.?.changed", "glob metacharacters are rejected"),
        ("plugin a.changed", "spaces are rejected"),
    ],
)
def test_malformed_patterns_raise_explicit_error(malformed: str, reason: str) -> None:
    with pytest.raises(MalformedEventPatternError):
        parse_pattern(malformed)


def test_pattern_is_immutable() -> None:
    pattern = parse_pattern("plugin.*.state.changed")
    assert isinstance(pattern, EventPattern)
    with pytest.raises(Exception, match="cannot assign"):
        pattern.segments = ("x",)  # type: ignore[misc]
