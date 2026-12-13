"""The ``ctx.api`` bridge (prompt 07-01, arch. 07 §3.4, arch. 10 §3).

The API gateway keeps a **single HTTP server owned by the Core**
(DEC-V07): a plugin never hosts a server, it declares route handlers and
the Core exposes them under
``/api/plugins/<plugin-id>/<api-name>/v<major><path>``. This proxy is the
SDK half of that contract:

- **registration** — ``register`` is available during Initialize only
  (API-REG-001, same window as every other inscription, arch. 06 §3.1).
  Each call attaches one route to an **API surface**: a capability of
  kind ``api`` (arch. 11 §2) whose reference is
  ``api:<plugin-id>:<name>@<major>`` — the surface is exposed by the Core
  on the first route of ``(name, major)`` and further routes only extend
  its dispatch table. The Core stamps the **verified** plugin identity
  (PERM-004); the registration is reversible: the Core withdraws the
  whole surface **before** ``on_stop`` (LC-006) and on any activation
  compensation.
- **paths are relative** — the exposition prefix belongs to the Core
  (arch. 10 §3): a path must start with ``/``, must stay inside the
  plugin prefix (no ``..``, no absolute URL) and may declare ``{param}``
  path templates. A route is identified by ``(method, path)`` within its
  surface; the same pair twice is rejected at registration time
  (API-REG-002).
- **schemas are optional** — ``request_schema`` (JSON Schema, draft
  2020-12) is validated by the Core **before** the handler runs (arch. 17
  §4); ``response_schema`` normalizes the handler output. Without a
  declared schema the payload passes through directly (documented
  behaviour, arch. 10 §3).

The handler contract uses **Orbit types only** (DEC-P01): it receives an
:class:`ApiRequest` and returns an :class:`ApiResponse` (or any
JSON-ready value, served as a 200 response body). No type of the web
framework ever crosses the SDK boundary — the framework is confined to
the Core ApiGateway.

The v1 surface intentionally exposes registration only: invocation is
not a plugin-side operation (a route is consumed over HTTP, or by another
plugin through ``ctx.capabilities.invoke`` with the request envelope —
see the Core ApiGateway documentation).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from orbit.sdk.errors import CapabilityExposeError, CapabilityUnavailable

if TYPE_CHECKING:
    from orbit.sdk._host import ApiProvider
    from orbit.sdk._state import ContextState

__all__ = [
    "API_VERSION",
    "ApiAccess",
    "ApiHandler",
    "ApiRequest",
    "ApiResponse",
    "normalize_route_path",
]

#: Version of the ``ctx.api`` contract surface (SDK-005, prompt 07-01).
API_VERSION = "1.0.0"

#: HTTP methods a plugin route may declare (arch. 10 §3).
ALLOWED_METHODS: frozenset[str] = frozenset(
    {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
)

#: Shape of one ``{param}`` path-template segment: a whole segment, no
#: mixing with literal characters (v1 keeps the matching unambiguous).
_PARAM_SEGMENT_RE = re.compile(r"^\{([A-Za-z_][A-Za-z0-9_]*)\}$")

#: A literal path segment carries no brace at all.
_LITERAL_BRACE_RE = re.compile(r"[{}]")

#: Upper bound of a declared route path (cheap guard, never a policy).
_MAX_PATH_LENGTH = 512


@dataclass(frozen=True, slots=True)
class ApiRequest:
    """One incoming HTTP request, as seen by a plugin route handler.

    The Core builds the request from the verified URL and payload — a
    handler never parses the wire itself. All values are plain Orbit
    data (DEC-P01): no framework type ever reaches the plugin.

    Attributes:
        method: The HTTP method (``GET``, ``POST``, ...).
        path: The normalized relative path that was matched
            (e.g. ``/pulls/{owner}/sync`` keeps its template form; the
            concrete values are in ``path_params``).
        path_params: The extracted ``{param}`` values of the matched
            route template.
        query: The decoded query parameters (last value per key).
        headers: The request headers (lower-cased names).
        body: The parsed JSON body (``{}`` when the request carried no
            body); validated against the declared ``request_schema``
            before the handler runs.
        request_id: The Core-emitted correlation id (arch. 03 §6) —
            also present in the Core logs and any error response.
    """

    method: str
    path: str
    path_params: Mapping[str, Any] = field(default_factory=dict)
    query: Mapping[str, Any] = field(default_factory=dict)
    headers: Mapping[str, str] = field(default_factory=dict)
    body: Any = None
    request_id: str = ""


@dataclass(frozen=True, slots=True)
class ApiResponse:
    """One route response (arch. 10 §10).

    A handler may also return any JSON-ready value directly: it is then
    served as a ``200`` response body. Returning an explicit
    :class:`ApiResponse` is the way to set the status code or headers.

    Attributes:
        status: HTTP status code of the response (100-599).
        body: JSON-ready response body (validated against the declared
            ``response_schema`` when one exists).
        headers: Extra response headers (the Core keeps the common
            format and its own headers; hop-by-hop headers are dropped).
    """

    status: int = 200
    body: Any = None
    headers: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.status, int) or isinstance(self.status, bool):
            msg = f"ApiResponse.status must be an int, got {self.status!r}"
            raise CapabilityExposeError(msg)
        if not 100 <= self.status <= 599:
            msg = f"ApiResponse.status must be within 100..599, got {self.status}"
            raise CapabilityExposeError(msg)


#: Handler of one registered route: receives an :class:`ApiRequest` and
#: returns an :class:`ApiResponse` or any JSON-ready value. Sync and
#: async handlers are both supported (the Core awaits the async ones).
ApiHandler = Callable[[ApiRequest], Any]


def normalize_route_path(path: str) -> str:
    """Validate and normalize one **relative** route path (API-REG).

    The exposition prefix (``/api/plugins/<id>/<name>/v<major>``)
    belongs to the Core: a plugin path is relative to its surface. The
    normalization enforces exactly that (arch. 10 §3, prompt 07-01 §12):
    a path that would escape the plugin prefix is rejected, never
    silently rebased.

    Args:
        path: The declared path, e.g. ``/pulls`` or
            ``/pulls/{owner}/{repo}/sync``.

    Returns:
        The normalized path (empty segments collapsed, no trailing
        slash, ``/`` for the surface root).

    Raises:
        CapabilityExposeError: On an absolute URL, a missing leading
            ``/``, a ``..`` segment (prefix escape), a brace inside a
            literal segment, a malformed ``{param}`` segment or an
            over-long path.
    """
    if not isinstance(path, str) or not path:
        msg = "A route path must be a non-empty string"
        raise CapabilityExposeError(msg)
    if len(path) > _MAX_PATH_LENGTH:
        msg = f"A route path must stay under {_MAX_PATH_LENGTH} characters"
        raise CapabilityExposeError(msg)
    if not path.startswith("/"):
        msg = f"The route path {path!r} is relative: it must start with '/'"
        raise CapabilityExposeError(msg)
    if path.startswith("//") or "://" in path:
        msg = (
            f"The route path {path!r} must be relative to the plugin prefix: "
            "absolute URLs are rejected (arch. 10 §3)"
        )
        raise CapabilityExposeError(msg)
    if "\\" in path or "?" in path or "#" in path:
        msg = f"The route path {path!r} must not contain '\\', '?' or '#'"
        raise CapabilityExposeError(msg)
    raw_segments = path.split("/")
    segments: list[str] = []
    seen_params: set[str] = set()
    for segment in raw_segments:
        if segment == "":
            continue  # collapse duplicate slashes and the trailing slash
        if segment == ".":
            continue
        if segment == "..":
            msg = (
                f"The route path {path!r} must not contain '..': a route "
                "cannot escape its plugin prefix (arch. 10 §3)"
            )
            raise CapabilityExposeError(msg)
        if _LITERAL_BRACE_RE.search(segment) and _PARAM_SEGMENT_RE.fullmatch(segment) is None:
            msg = (
                f"The path segment {segment!r} mixes braces with literal "
                "characters: a template segment is a whole '{{param}}' (v1)"
            )
            raise CapabilityExposeError(msg)
        match = _PARAM_SEGMENT_RE.fullmatch(segment)
        if match is not None:
            param = match.group(1)
            if param in seen_params:
                msg = f"The path {path!r} declares the parameter {param!r} twice"
                raise CapabilityExposeError(msg)
            seen_params.add(param)
        segments.append(segment)
    if not segments:
        return "/"
    return "/" + "/".join(segments)


class ApiAccess:
    """The SDK proxy for the Core ApiGateway (SDK-001/002)."""

    __slots__ = ("_provider", "_record_registration", "_recorded", "_state")

    def __init__(
        self,
        state: ContextState,
        provider: ApiProvider | None,
        record_registration: Callable[[str, Callable[[], None]], None] | None = None,
    ) -> None:
        self._state = state
        self._provider = provider
        self._record_registration = record_registration
        #: Surfaces already recorded in this activation's ledger: the
        #: ledger carries **one** reversible entry per surface name — its
        #: undo withdraws every major of that name (API-VER-001).
        self._recorded: set[str] = set()

    def register(
        self,
        method: str,
        path: str,
        handler: ApiHandler,
        *,
        name: str,
        version: str = "1.0.0",
        summary: str = "",
        request_schema: Mapping[str, Any] | None = None,
        response_schema: Mapping[str, Any] | None = None,
    ) -> str:
        """Register one route of an API surface during Initialize only
        (API-REG-001, arch. 10 §3).

        The route is attached to the surface ``api:<plugin-id>:<name>@<major>``
        — the surface is exposed by the Core on the first registered
        route of ``(name, major)`` and every further route only extends
        its dispatch table. The Core derives the reference from the
        **verified** plugin identity (PERM-004) and withdraws the whole
        surface before ``on_stop`` (LC-006) and on any activation
        compensation.

        Args:
            method: The HTTP method (``GET``, ``POST``, ``PUT``,
                ``PATCH``, ``DELETE``, ``HEAD`` or ``OPTIONS``).
            path: The **relative** route path (``/pulls`` or
                ``/pulls/{owner}/{repo}/sync``); see
                :func:`normalize_route_path` for the enforced shape.
            handler: The handler invoked by the Core through the
                CORE-006 invocation pipeline (sync or async).
            name: The API surface name — the ``api-name`` URL segment
                and the manifest capability name (arch. 05 §2). The
                surface is the object of grants: ``api:<id>:<name>@<major>``.
            version: Full SemVer of the surface; its **major is part of
                the identity** — ``v1`` and ``v2`` are two distinct
                surfaces, each with its own grants (API-VER-001).
            summary: One-line English description shown in the OpenAPI
                discovery (and as the surface description when it is
                first exposed).
            request_schema: Optional JSON Schema (draft 2020-12) of the
                request body — validated by the Core **before** the
                handler runs (arch. 17 §4). Without a schema the body
                passes through directly (documented behaviour).
            response_schema: Optional JSON Schema of the response body —
                a violating handler result is a contained provider bug.

        Returns:
            The canonical reference of the API surface
            (``api:<plugin-id>:<name>@<major>``) — the object of grants
            and access requests. The route itself is addressed by its
            method and path within the surface.

        Raises:
            PluginUnloadedError: The context is destroyed (SDK-002).
            CapabilityExposeError: Outside the Initialize window
                (API-REG-001), malformed method/path/schemas, or a
                route already taken on the same surface (API-REG-002).
            CapabilityUnavailable: The api registration service is not
                wired in this deployment (e.g. a subprocess Host Agent
                without the route bridge).
        """
        self._state.require_alive()
        if not self._state.initializing:
            raise CapabilityExposeError(
                "ctx.api.register is only available during Initialize "
                "(on_initialize) (API-REG-001, arch. 06 §3.1); late "
                "registration was rejected"
            )
        if not isinstance(method, str) or method.upper() not in ALLOWED_METHODS:
            msg = f"The route method must be one of {sorted(ALLOWED_METHODS)}, got {method!r}"
            raise CapabilityExposeError(msg)
        if not callable(handler):
            msg = "The route handler must be callable (ApiRequest -> response)"
            raise CapabilityExposeError(msg)
        if not name or name.strip() != name:
            msg = "The api surface name must be a non-blank, trimmed string"
            raise CapabilityExposeError(msg)
        if not version or version.strip() != version:
            msg = "The api surface version must be a non-blank SemVer string"
            raise CapabilityExposeError(msg)
        if request_schema is not None and not isinstance(request_schema, Mapping):
            msg = "request_schema must be a JSON Schema mapping (or None)"
            raise CapabilityExposeError(msg)
        if response_schema is not None and not isinstance(response_schema, Mapping):
            msg = "response_schema must be a JSON Schema mapping (or None)"
            raise CapabilityExposeError(msg)
        normalized_path = normalize_route_path(path)
        provider = self._provider
        if provider is None:
            raise CapabilityUnavailable("The api registration service is not wired")
        ref = provider.register_route(
            plugin_id=self._state.identity.plugin_id,
            plugin_version=self._state.identity.plugin_version,
            name=name,
            version=version,
            method=method.upper(),
            path=normalized_path,
            handler=handler,
            summary=summary,
            request_schema=dict(request_schema) if request_schema is not None else None,
            response_schema=dict(response_schema) if response_schema is not None else None,
        )
        if name not in self._recorded:
            # One reversible ledger entry per surface name: the undo
            # withdraws every major of that name, so the compensation
            # covers the whole surface family (API-VER-001) while the
            # generic MANIFEST-001 reconciliation keeps matching the
            # manifest capability names.
            recorder = self._record_registration
            if recorder is not None:
                try:
                    self._recorded.add(name)
                    recorder(
                        name,
                        lambda: provider.withdraw_api(self._state.identity.plugin_id, name),
                    )
                except Exception:
                    self._recorded.discard(name)
                    # Keep the registry and the activation ledger atomic if
                    # the Core refuses to record the undo callback.
                    provider.withdraw_api(self._state.identity.plugin_id, name)
                    raise
        return ref
