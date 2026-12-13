"""In-memory model of the MCP exposure surface (prompt 08-01, arch. 13 §2/§3).

One :class:`McpEntry` is one tool, resource or prompt registered by a plugin
during Initialize. The entries are **runtime** objects (handlers included):
like the tool and API dispatch tables of phases 06-07, they are rebuilt from
the plugin registrations at every activation and never persisted. The
declarative truth stays in the
:class:`~orbit.core.permissions.capabilities.CapabilityRegistry` (CORE-003):
every entry is a ``kind: mcp`` capability of its verified provider.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

__all__ = ["McpEntry", "McpEntryKind"]


class McpEntryKind(StrEnum):
    """The three MCP object families of arch. 13 §3.2."""

    TOOL = "tool"
    RESOURCE = "resource"
    PROMPT = "prompt"


@dataclass(slots=True)
class McpEntry:
    """One MCP object registered by a plugin.

    Attributes:
        kind: Tool, resource or prompt.
        name: The MCP name of the object (globally unique per kind across the
            aggregated ``orbit-mcp`` server).
        plugin_id: The verified provider that registered it (PERM-004).
        ref: The canonical capability reference of the entry,
            ``mcp:<plugin-id>:<kind>.<name>@<major>``.
        version: Full SemVer declared by the plugin.
        major: Major part of ``version`` (part of the identity).
        description: English, human-readable text (I18N-001).
        input_schema: Declared JSON Schema of the arguments.
        output_schema: Declared JSON Schema of the result.
        handler: The runtime handler (tool handler, resource reader or
            prompt renderer) invoked Core-side.
        uri: Resource URI (``orbit://plugins/<id>/<name>`` by default).
        mime_type: Resource content type.
        arguments: Declared prompt arguments (JSON-ready rows).
    """

    kind: McpEntryKind
    name: str
    plugin_id: str
    ref: str
    version: str
    major: int
    description: str = ""
    input_schema: dict[str, Any] = field(default_factory=dict)
    output_schema: dict[str, Any] = field(default_factory=dict)
    handler: Callable[[Mapping[str, Any]], Any] = field(default=lambda _payload: None)
    uri: str = ""
    mime_type: str = "text/plain"
    arguments: tuple[dict[str, Any], ...] = ()

    @property
    def registration_name(self) -> str:
        """The capability name declared in the manifest (``<kind>.<name>``)."""
        return f"{self.kind.value}.{self.name}"

    @property
    def external_name(self) -> str:
        """The name seen by an MCP client (tools and prompts)."""
        return self.name
