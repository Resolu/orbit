"""``CapabilityRef`` — the canonical reference of a capability (prompt 05-01
task 1, arch. 11 §2).

Format::

    <kind>:<provider>:<name>@<major>

with ``kind`` ∈ {``api``, ``tool``, ``mcp``, ``event``, ``generic``}. The
**major version is part of the identity** (arch. 18 §2.2): ``@1`` and ``@2``
are two distinct capabilities, and a grant never propagates from one to the
other (COMPAT-003).

The ``event`` kind uses the documented object form of arch. 12 §1 —
``event:publish:<pattern>`` / ``event:subscribe:<pattern>`` — where the
second segment is the action (``publish``/``subscribe``) and the name is the
event pattern (it may contain ``*``). Event references carry **no** major
version.

This module is deliberately **self-contained** (CORE-003: the registries
import no Core component other than Storage): the reference grammar mirrors
the manifest-layer ``CAPABILITY_REF_RE`` (prompt 02-01) without importing
it, and a malformed reference is rejected with :class:`CapabilityRefError` —
never silently normalised.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from orbit.core.permissions.errors import CapabilityRefError

__all__ = [
    "CAPABILITY_KINDS",
    "EVENT_ACTIONS",
    "CapabilityRef",
    "CapabilityRefError",
    "parse_capability_ref",
    "parse_config_write_object",
]

#: The five documented capability kinds (arch. 11 §2).
CAPABILITY_KINDS: frozenset[str] = frozenset({"api", "tool", "mcp", "event", "generic"})

#: The two documented event-ref actions (arch. 12 §1: grant objects
#: ``event:publish:<pattern>`` / ``event:subscribe:<pattern>``).
EVENT_ACTIONS: frozenset[str] = frozenset({"publish", "subscribe"})

#: Grammar of the versioned kinds: ``<kind>:<provider>:<name>@<major>``
#: (provider: plugin-id shape; name: lowercase, dots/dashes allowed).
_KIND_REF_RE = re.compile(
    r"^(api|tool|mcp|generic):([a-z][a-z0-9-]*):([a-z0-9][a-z0-9._-]*)@([1-9][0-9]*)$"
)

#: Grammar of the event kind: ``event:<action>:<pattern>`` (no major); the
#: pattern is dot-separated segments of lowercase characters, ``*`` or ``-``.
_EVENT_REF_RE = re.compile(r"^event:(publish|subscribe):([a-z0-9_*-]+(\.[a-z0-9_*-]+)*)$")

#: Grammar of a plugin identifier / provider segment (MANIFEST-002 shape).
_PROVIDER_RE = re.compile(r"^[a-z][a-z0-9-]*$")


@dataclass(frozen=True, slots=True)
class CapabilityRef:
    """The immutable, canonical identity of one capability (arch. 11 §2).

    Attributes:
        kind: One of :data:`CAPABILITY_KINDS`.
        provider: The provider identifier (``core`` for the Core itself).
        name: The capability name (the event pattern for ``kind="event"``).
        major: The major version — part of the identity (``None`` for the
            event kind, whose documented object form carries no version).
    """

    kind: str
    provider: str
    name: str
    major: int | None = None

    def __post_init__(self) -> None:
        if self.kind not in CAPABILITY_KINDS:
            kinds = sorted(CAPABILITY_KINDS)
            msg = f"Unknown capability kind {self.kind!r}: expected one of {kinds}"
            raise CapabilityRefError(msg)
        if self.kind == "event":
            if self.provider not in EVENT_ACTIONS:
                msg = (
                    f"An event capability reference uses 'event:<action>:<pattern>' with "
                    f"action in {sorted(EVENT_ACTIONS)}, got provider {self.provider!r}"
                )
                raise CapabilityRefError(msg)
            if self.major is not None:
                msg = (
                    "An event capability reference carries no major version "
                    f"(arch. 12 §1), got @{self.major}"
                )
                raise CapabilityRefError(msg)
            if self.name.strip() != self.name or not self.name:
                msg = f"The event pattern must be a non-blank string, got {self.name!r}"
                raise CapabilityRefError(msg)
            return
        if not _PROVIDER_RE.fullmatch(self.provider):
            msg = (
                f"The provider segment {self.provider!r} must be a lowercase plugin "
                "identifier (kebab-case, MANIFEST-002)"
            )
            raise CapabilityRefError(msg)
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", self.name):
            msg = f"The capability name {self.name!r} must be lowercase (dots/dashes allowed)"
            raise CapabilityRefError(msg)
        if self.major is None or self.major < 1:
            msg = f"The major version is part of the identity and must be >= 1, got {self.major!r}"
            raise CapabilityRefError(msg)

    @classmethod
    def from_parts(cls, kind: str, provider: str, name: str, major: int | None) -> CapabilityRef:
        """Build a reference from its parts (validating constructor)."""
        return cls(kind=kind, provider=provider, name=name, major=major)

    def __str__(self) -> str:
        if self.kind == "event":
            return f"event:{self.provider}:{self.name}"
        return f"{self.kind}:{self.provider}:{self.name}@{self.major}"


def parse_capability_ref(raw: str) -> CapabilityRef:
    """Parse and validate one canonical capability reference (strict).

    Args:
        raw: The textual reference, exactly in the canonical format.

    Returns:
        The parsed, frozen :class:`CapabilityRef`.

    Raises:
        CapabilityRefError: On any deviation from the canonical format —
            a malformed reference is never silently normalised.
    """
    if not isinstance(raw, str) or not raw:
        msg = "A capability reference must be a non-empty string"
        raise CapabilityRefError(msg)
    if raw.strip() != raw:
        msg = f"A capability reference must not contain surrounding blanks: {raw!r}"
        raise CapabilityRefError(msg)
    event_match = _EVENT_REF_RE.fullmatch(raw)
    if event_match is not None:
        return CapabilityRef(kind="event", provider=event_match.group(1), name=event_match.group(2))
    kind_match = _KIND_REF_RE.fullmatch(raw)
    if kind_match is not None:
        return CapabilityRef(
            kind=kind_match.group(1),
            provider=kind_match.group(2),
            name=kind_match.group(3),
            major=int(kind_match.group(4)),
        )
    msg = (
        f"Malformed capability reference {raw!r}: expected "
        "'<kind>:<provider>:<name>@<major>' (kind in "
        f"{sorted(CAPABILITY_KINDS - {'event'})}, major >= 1) or the event form "
        "'event:<publish|subscribe>:<pattern>' (arch. 11 §2, arch. 12 §1)"
    )
    raise CapabilityRefError(msg)


#: Service permission object of a plugin configuration write (15-10, 15-01
#: §6.5). It is a grant object of the same AuthorizationRegistry, not a
#: capability: no provider registers it, a human grants it.
_CONFIG_WRITE_RE = re.compile(r"^config:write:([a-z][a-z0-9-]{0,62})$")


def parse_config_write_object(raw: str) -> str | None:
    """Return the target plugin id of ``config:write:<plugin-id>``, else None."""
    if not isinstance(raw, str):
        return None
    match = _CONFIG_WRITE_RE.fullmatch(raw)
    return match.group(1) if match is not None else None
