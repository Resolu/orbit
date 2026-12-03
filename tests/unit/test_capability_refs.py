"""Unit tests of the strict ``CapabilityRef`` parser (prompt 05-01 task 1,
arch. 11 §2, COMPAT-001/003).

A malformed reference is rejected with a typed error — never silently
normalised — and the major version is part of the identity.
"""

from __future__ import annotations

import pytest

from orbit.core.permissions.refs import (
    CAPABILITY_KINDS,
    CapabilityRef,
    CapabilityRefError,
    parse_capability_ref,
)


class TestValidRefs:
    @pytest.mark.parametrize(
        ("raw", "kind", "provider", "name", "major"),
        [
            ("api:github-connector:pulls@1", "api", "github-connector", "pulls", 1),
            (
                "tool:github-connector:github.list-prs@2",
                "tool",
                "github-connector",
                "github.list-prs",
                2,
            ),
            (
                "mcp:github-connector:github-mcp@1",
                "mcp",
                "github-connector",
                "github-mcp",
                1,
            ),
            (
                "generic:github-connector:pr-feed@2",
                "generic",
                "github-connector",
                "pr-feed",
                2,
            ),
            ("generic:core:http-request@1", "generic", "core", "http-request", 1),
        ],
    )
    def test_parse_canonical_refs(
        self, raw: str, kind: str, provider: str, name: str, major: int
    ) -> None:
        ref = parse_capability_ref(raw)
        assert isinstance(ref, CapabilityRef)
        assert ref.kind == kind
        assert ref.provider == provider
        assert ref.name == name
        assert ref.major == major
        assert str(ref) == raw

    def test_refs_are_frozen_value_objects(self) -> None:
        ref = parse_capability_ref("generic:a:b@1")
        with pytest.raises(AttributeError):
            ref.major = 3  # type: ignore[misc]

    def test_event_refs_use_the_documented_action_form(self) -> None:
        """``event:publish:<pattern>`` / ``event:subscribe:<pattern>`` are
        grant objects in their own right (arch. 12 §1); the pattern is the
        name, no major version (documented shape)."""
        ref = parse_capability_ref("event:publish:github-connector.*")
        assert ref.kind == "event"
        assert ref.provider == "publish"
        assert ref.name == "github-connector.*"
        assert ref.major is None
        assert str(ref) == "event:publish:github-connector.*"
        subscribe = parse_capability_ref("event:subscribe:core.notification.*")
        assert subscribe.provider == "subscribe"


class TestMalformedRefs:
    @pytest.mark.parametrize(
        "raw",
        [
            "",
            "generic:github-connector:pr-feed",  # missing major
            "generic:github-connector:pr-feed@0",  # major 0 is not a version
            "generic:github-connector:pr-feed@x",  # non-numeric major
            "generic:github-connector:pr-feed@1.2",  # major only
            "widget:github-connector:pr-feed@1",  # unknown kind
            "generic:pr-feed@1",  # missing segment
            "generic:github-connector:pr-feed@1:extra@2",  # extra segment
            "Generic:github-connector:pr-feed@1",  # kind case-sensitive
            "generic:Github-Connector:pr-feed@1",  # provider must be lowercase id
            "generic::pr-feed@1",  # empty provider
            "generic:github-connector:@1",  # empty name
            "event:watch:github-connector.*",  # unknown event action
            "event:publish:github-connector.*@1",  # event refs carry no major
            "generic:github-connector:Pr-Feed@1",  # name must be lowercase
            "  generic:github-connector:pr-feed@1  ",  # no surrounding blanks
        ],
    )
    def test_malformed_refs_are_rejected_with_a_typed_error(self, raw: str) -> None:
        with pytest.raises(CapabilityRefError):
            parse_capability_ref(raw)

    def test_no_silent_normalisation(self) -> None:
        """A ref is never trimmed, lowercased or completed silently."""
        with pytest.raises(CapabilityRefError):
            parse_capability_ref("generic:github-connector:pr-feed@1 ")


class TestIdentitySemantics:
    def test_major_is_part_of_the_identity_compat_003(self) -> None:
        first = parse_capability_ref("generic:github-connector:pr-feed@1")
        second = parse_capability_ref("generic:github-connector:pr-feed@2")
        assert first != second
        assert first == parse_capability_ref("generic:github-connector:pr-feed@1")

    def test_capability_kinds_are_the_documented_family(self) -> None:
        assert frozenset({"api", "tool", "mcp", "event", "generic"}) == CAPABILITY_KINDS

    def test_from_parts_roundtrip(self) -> None:
        ref = CapabilityRef.from_parts("generic", "github-connector", "pr-feed", 2)
        assert str(ref) == "generic:github-connector:pr-feed@2"
