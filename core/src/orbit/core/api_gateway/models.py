"""Dispatch-table models of the Core ApiGateway (prompt 07-01, API-RT-001).

The gateway keeps its **own** route table — the framework never learns
individual plugin routes: it only matches the single generic pattern
``/api/plugins/{...}`` and the resolution of
``(plugin_id, api_name, major, path)`` happens here. The table is pure
runtime state: it is rebuilt from the registrations at every activation
and withdrawn **before** ``on_stop`` (LC-006) — nothing about plugin
routes is persisted (the declarative truth of the surfaces lives in the
CapabilityRegistry like every capability).

Route paths follow the SDK contract of
:func:`orbit.sdk.api.normalize_route_path` (relative, ``{param}``
templates as whole segments); the helpers here re-validate defensively
Core-side (GLOB-003: a malformed registration is a typed error, never a
mangled table entry) and compile the templates into matching patterns.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from orbit.sdk.api import normalize_route_path as sdk_normalize_route_path
from orbit.sdk.errors import CapabilityExposeError

__all__ = [
    "ApiRoute",
    "ApiSurface",
    "compile_route_pattern",
    "normalize_route_path",
]

#: A literal path segment is brace-free; a template segment is one whole
#: ``{param}`` (same shape as the SDK validation — re-checked defensively).
_PARAM_SEGMENT_RE = re.compile(r"^\{([A-Za-z_][A-Za-z0-9_]*)\}$")
_LITERAL_BRACE_RE = re.compile(r"[{}]")


def normalize_route_path(path: str) -> str:
    """Validate and normalize one route path, Core-side (defense in depth).

    The SDK already validates the same rules at registration
    (:func:`orbit.sdk.api.normalize_route_path`); the gateway re-runs
    them so a malformed registration that reaches it by another road
    (IPC descriptor, future surfaces) is a typed refusal, never a
    mangled dispatch entry.
    """
    return sdk_normalize_route_path(path)


def compile_route_pattern(template: str) -> re.Pattern[str]:
    """Compile one normalized route template into a matching pattern.

    ``/pulls/{owner}/{repo}/sync`` becomes
    ``^/pulls/(?P<owner>[^/]+)/(?P<repo>[^/]+)/sync$`` — a template
    segment matches exactly one path segment (never a slash, never
    empty).
    """
    segments = template.split("/")[1:] if template != "/" else []
    parts: list[str] = []
    for segment in segments:
        match = _PARAM_SEGMENT_RE.fullmatch(segment)
        if match is not None:
            parts.append(f"(?P<{match.group(1)}>[^/]+)")
        else:
            if _LITERAL_BRACE_RE.search(segment):  # pragma: no cover - SDK-checked
                msg = f"The route template {template!r} has a malformed segment"
                raise CapabilityExposeError(msg)
            parts.append(re.escape(segment))
    body = "/".join(parts)
    return re.compile("^/" + body + "$" if body else "^/$")


#: Core-side invoker of one route: receives the JSON-ready request
#: envelope and returns the response envelope ``{status, headers, body}``
#: (sync or async — the surface dispatcher awaits the async ones).
RouteInvoker = Callable[[dict[str, Any]], Any]


@dataclass(frozen=True, slots=True)
class ApiRoute:
    """One registered route of an API surface (runtime state only).

    Attributes:
        method: The HTTP method (uppercase).
        path: The normalized relative path (template form).
        pattern: The compiled matching pattern of ``path``.
        invoker: The Core-side invoker (the plugin handler wrapped, or
            the remote stub of a subprocess provider — API-IPC-001).
        summary: One-line English description (OpenAPI discovery).
        request_schema: Optional JSON Schema (draft 2020-12) of the
            request body, validated **before** the handler runs.
        response_schema: Optional JSON Schema of the response body.
    """

    method: str
    path: str
    pattern: re.Pattern[str]
    invoker: RouteInvoker
    summary: str = ""
    request_schema: dict[str, Any] | None = None
    response_schema: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class ApiSurface:
    """One API surface of one plugin: a ``kind: api`` capability
    (arch. 11 §2) plus its runtime route table.

    Attributes:
        plugin_id: The verified provider identity (PERM-004).
        name: The surface name (the ``api-name`` URL segment and the
            manifest capability name).
        major: The surface major version — part of the identity: two
            majors are two distinct surfaces and two distinct grants
            (API-VER-001).
        version: The full declared version of the surface.
        ref: The canonical capability reference
            (``api:<plugin-id>:<name>@<major>``).
        routes: The dispatch table, keyed by ``(method, path)`` —
            insertion-ordered (API-REG-002 rejects a taken pair).
    """

    plugin_id: str
    name: str
    major: int
    version: str
    ref: str
    routes: dict[tuple[str, str], ApiRoute] = field(default_factory=dict)
