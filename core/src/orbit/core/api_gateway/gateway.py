"""ApiGateway — the Core-owned HTTP exposition of the plugin routes
(prompt 07-01, arch. 03 §1 ``IApiGateway``, arch. 10).

One web server, owned by the Core (DEC-V07): plugins never host a
server, they declare handlers. The gateway owns a **dispatch table**
that is deliberately distinct from the framework's routing table
(API-RT-001): the framework only ever matches the single generic
pattern ``/api/plugins/{...}`` and every resolution of
``(plugin_id, api_name, major, path)`` happens here, in the Core. The
framework's route table is therefore **never** manipulated at runtime —
activations and deactivations only mutate this table.

Architecture (the 06-01 precedent, one level up):

- **One API surface = one ``kind: api`` capability** (arch. 11 §2):
  ``api:<plugin-id>:<name>@<major>``. The surface is exposed through
  the generic :meth:`SdkCapabilitiesProvider.expose_capability`
  (verified identity stamp PERM-004, CapabilityRegistry, activation
  ledger undo → withdrawal **before** ``on_stop`` LC-006, manifest
  reconciliation). Routes are the runtime sub-entries of the surface —
  kept in this table only, never persisted (the table is rebuilt from
  the registrations at every activation).
- **Every invocation traverses the CORE-006 pipeline** (prompt 05-02,
  never re-implemented): identification (the principal is derived at
  the boundary — the local loopback principal for a direct HTTP call,
  the verified plugin identity for an inter-plugin call through
  ``ctx.capabilities``) → authorization (PermissionManager, no cache) →
  liveness (CapabilityRegistry: withdrawn surface → 404, paused/
  stopping provider → 503) → encadrement (quotas, request-schema
  validation **before** the handler, timeout) → audit.
- **The surface dispatcher is the capability handler**: the pipeline
  resolves it by reference and runs it under its timeout. The
  dispatcher matches the route inside the surface, validates the body
  against the route's declared schema (arch. 17 §4 — the plugin code
  never sees an invalid payload), builds the request envelope and
  returns the normalized response envelope. A plugin handler exception
  is contained by the pipeline into :class:`~orbit.sdk.errors.RouteError`
  → HTTP ``PLUGIN_ERROR`` + ``request_id`` (API-ERR-001/002: never a raw
  exception, never a stack trace or a system path in a response).
- **States** (arch. 10 §4): an unknown or disabled plugin is a 404; a
  present but non-serving plugin (paused, stopping, stopped, failed,
  transient) is a 503 with ``Retry-After``. The liveness of the
  capability inventory (a surface withdrawn mid-stop) still produces
  the canonical 404 through the pipeline, so a Stop never serves a
  half-removed route.
- **Discovery ≠ authorization** (ARCH-004): the inventory and the
  OpenAPI documents are wide reads of the *active* routes; invoking is
  a separate, always re-checked decision (CAP-005).

Subprocess providers (API-IPC-001): the registration is relayed by the
Host Agent bridge over the published ``registry/registerRoute`` IPC
method, and the route invoker is a **remote stub** — the same pipeline,
with one extra failure mode: a dead satellite process is an unreachable
provider (HTTP 503).
"""

from __future__ import annotations

import asyncio
import inspect
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from jsonschema import Draft202012Validator

from orbit.core.api_gateway.models import (
    ApiRoute,
    ApiSurface,
    compile_route_pattern,
    normalize_route_path,
)
from orbit.core.errors import (
    CapabilityUnavailableError,
    InternalError,
    NotFoundError,
    OrbitTimeoutError,
    PermissionDeniedError,
    PluginError,
    PluginInactiveError,
    RateLimitedError,
    ValidationError,
)
from orbit.core.events.bus import (
    EventBus,
    EventBusNotRunningError,
    InvalidEventPayloadError,
)
from orbit.core.events.model import UnknownEventTypeError
from orbit.core.permissions.audit import AuditLog
from orbit.core.permissions.capabilities import CapabilityRegistry
from orbit.core.permissions.manager import PermissionManager
from orbit.core.permissions.quotas import QuotaEnforcer, QuotaOptions
from orbit.core.permissions.refs import CapabilityRef, CapabilityRefError
from orbit.core.plugins.lifecycle.manager import LifecycleReconciliationGap
from orbit.core.plugins.registry.registry import PluginRegistry
from orbit.core.plugins.registry.states import PluginState
from orbit.core.sdkhost.capabilities import SdkCapabilitiesProvider
from orbit.core.sdkhost.invocation import CapabilityInvocationPipeline, InvocationOptions
from orbit.core.services import Service, ServiceState
from orbit.sdk._host import ApiProvider
from orbit.sdk.api import ApiRequest, ApiResponse
from orbit.sdk.capabilities import CapabilityDefinition as SdkCapabilityDefinition
from orbit.sdk.errors import (
    CapabilityExposeError,
    CapabilityNotFound,
    CapabilityUnavailable,
    OperationTimeout,
    PermissionDenied,
    QuotaExceeded,
    RouteError,
    SdkError,
    ValidationFailed,
)

__all__ = ["RETRY_AFTER_SECONDS", "ApiGateway", "ApiOutcome"]

logger = logging.getLogger("orbit.core.api_gateway")

#: ``Retry-After`` header value of every 503 (arch. 10 §4). A single,
#: deliberately modest constant in v1: the calibration (per-state, maybe
#: per-plugin) is a decision left to the orchestrator (prompt 07-01
#: §10) — the header itself is what the contract requires.
RETRY_AFTER_SECONDS: int = 5

#: Plugin states that serve requests: ``Active`` and the active-but-
#: failing ``Degraded`` (arch. 06 §1.2 — degraded is an active provider;
#: the health policy, not the gateway, decides its fate).
_SERVING_STATES = frozenset({PluginState.ACTIVE, PluginState.DEGRADED})


@dataclass(frozen=True, slots=True)
class ApiOutcome:
    """One successful route invocation, ready for the HTTP boundary."""

    status: int
    body: Any
    headers: dict[str, str]


class ApiGateway(Service, ApiProvider):
    """The Core dispatch table and invocation engine of the plugin routes.

    The gateway is also the Core-side implementation of the SDK
    ``ApiProvider`` contract (arch. 07 §3.4): it is handed to every
    activation bundle by the :class:`~orbit.core.sdkhost.factory.SdkContextFactory`
    and answers the IPC-relayed registrations of the subprocess Host
    Agents through the same ``register_route`` entry point.
    """

    def __init__(
        self,
        *,
        capability_registry: CapabilityRegistry,
        permission_manager: PermissionManager,
        audit_log: AuditLog,
        plugin_registry: PluginRegistry,
        event_bus: EventBus | None = None,
        quota_options: QuotaOptions | None = None,
        quota_enforcer: QuotaEnforcer | None = None,
    ) -> None:
        super().__init__(
            name="api-gateway",
            dependencies=(
                "capability-registry",
                "permission-manager",
                "audit-log",
                "plugin-registry",
            ),
        )
        self._capability_registry = capability_registry
        self._permission_manager = permission_manager
        self._audit_log = audit_log
        self._plugin_registry = plugin_registry
        self._event_bus = event_bus
        self._producer = event_bus.create_producer("core.api") if event_bus else None
        self._quota_options = quota_options
        self._quota_enforcer = quota_enforcer
        # Runtime dispatch table (API-RT-001): rebuilt from the
        # registrations at every activation — never persisted.
        self._surfaces: dict[tuple[str, str, int], ApiSurface] = {}
        self._capabilities_provider: SdkCapabilitiesProvider | None = None
        self._host_loop: asyncio.AbstractEventLoop | None = None
        self._pipeline: CapabilityInvocationPipeline | None = None

    # ------------------------------------------------------------- service ---

    async def start(self) -> None:
        self._set_state(ServiceState.RUNNING)

    async def stop(self) -> None:
        self._set_state(ServiceState.STOPPED)

    # -------------------------------------------------------------- wiring ---

    def set_capabilities_provider(self, provider: SdkCapabilitiesProvider) -> None:
        """Bind the Core-side capability provider that owns the runtime
        handlers (the surface dispatcher is registered alongside the
        capability; the pipeline resolves it by reference)."""
        self._capabilities_provider = provider
        self._pipeline = None

    def set_host_loop(self, host_loop: asyncio.AbstractEventLoop) -> None:
        """Bind the Core asyncio loop used to run the handlers (DEC-P02)."""
        self._host_loop = host_loop
        self._pipeline = None

    # ---------------------------------------------------------- registration --

    def register_route(
        self,
        *,
        plugin_id: str,
        plugin_version: str,
        name: str,
        version: str,
        method: str,
        path: str,
        handler: Any,
        summary: str = "",
        request_schema: Mapping[str, Any] | None = None,
        response_schema: Mapping[str, Any] | None = None,
    ) -> str:
        """Register one route of the **verified** provider (PERM-004).

        The route joins the surface ``api:<plugin-id>:<name>@<major>``:
        the surface capability is exposed on the first route of
        ``(name, major)`` (the generic registry and its LC-006 withdrawal
        apply unchanged); further routes only extend the dispatch table.
        The handler is stored as the Core-side **invoker**: either the
        wrapped plugin handler (in-process) or the remote stub supplied
        by the Host Agent bridge (subprocess, API-IPC-001) — the
        dispatcher treats both uniformly.

        Raises:
            CapabilityExposeError: Malformed method/path/schemas, or a
                route already taken on the same surface (API-REG-002).
            CapabilityUnavailable: The capability exposure is not wired.
        """
        provider = self._capabilities_provider
        if provider is None:
            raise CapabilityUnavailable("The api registration is not wired in this deployment")
        if not callable(handler):
            msg = "The route handler must be callable (ApiRequest -> response)"
            raise CapabilityExposeError(msg)
        normalized_path = normalize_route_path(path)
        # The surface major is part of the identity (API-VER-001): the
        # head of the declared SemVer. A non-numeric head is a typed
        # refusal — the reference grammar needs ``@<major>``.
        version_head = version.split(".")[0]
        if not version_head.isdigit() or int(version_head) < 1:
            msg = f"The api surface version must be a SemVer string, got {version!r}"
            raise CapabilityExposeError(msg)
        major = int(version_head)
        try:
            definition = SdkCapabilityDefinition(
                kind="api",
                name=name,
                version=version,
                description=summary or f"HTTP API surface {name} (v{version_head})",
            )
        except CapabilityExposeError:
            raise
        except ValueError as error:
            # The SDK definition validates the shape; a raw ValueError
            # never crosses the SDK boundary (GLOB-003).
            raise CapabilityExposeError(str(error)) from error
        surface_key = (plugin_id, name, major)
        surface = self._surfaces.get(surface_key)
        route_key = (method.upper(), normalized_path)
        if surface is not None and route_key in surface.routes:
            msg = (
                f"The route {route_key[0]} {route_key[1]} of the api surface "
                f"{name}@{major} is already registered (API-REG-002)"
            )
            raise CapabilityExposeError(msg)
        if surface is None:
            # API-VER-001: every major of a name is a distinct surface
            # and a distinct capability. The dispatcher closure is the
            # capability handler — one per surface, resolved by the
            # pipeline at every invocation.
            ref = provider.expose_capability(
                plugin_id=plugin_id,
                plugin_version=plugin_version,
                definition=definition,
                handler=self._make_dispatcher(surface_key),
            )
            surface = ApiSurface(
                plugin_id=plugin_id,
                name=name,
                major=major,
                version=version,
                ref=ref,
            )
            self._surfaces[surface_key] = surface
        surface.routes[route_key] = ApiRoute(
            method=route_key[0],
            path=normalized_path,
            pattern=compile_route_pattern(normalized_path),
            invoker=self._make_invoker(handler),
            summary=summary,
            request_schema=dict(request_schema) if request_schema else None,
            response_schema=dict(response_schema) if response_schema else None,
        )
        logger.info(
            "Registered route %s %s of plugin %r (surface %s)",
            route_key[0],
            normalized_path,
            plugin_id,
            surface.ref,
        )
        return surface.ref

    def withdraw_api(self, plugin_id: str, name: str) -> None:
        """Withdraw every surface major of one api name (LC-006: before
        ``on_stop``, and on any activation compensation). Idempotent —
        the compensation may run the undo of an already-withdrawn
        surface."""
        provider = self._capabilities_provider
        for surface_key in [key for key in self._surfaces if key[:2] == (plugin_id, name)]:
            surface = self._surfaces.pop(surface_key)
            if provider is not None:
                provider.withdraw_capability(plugin_id, surface.ref)

    # -------------------------------------------------------------- dispatch --

    def _make_dispatcher(
        self, surface_key: tuple[str, str, int]
    ) -> Callable[[Mapping[str, Any]], Any]:
        """Build the stable capability handler of one surface: the
        pipeline resolves it by reference and runs it (async) under its
        timeout — for an HTTP request as for an inter-plugin
        ``ctx.capabilities.invoke``."""

        async def _dispatch(envelope: Mapping[str, Any]) -> dict[str, Any]:
            return await self._dispatch_request(surface_key, envelope)

        return _dispatch

    @staticmethod
    def _make_invoker(handler: Any) -> Callable[[dict[str, Any]], Any]:
        """Wrap one registered handler into the uniform invoker contract
        (envelope in, response envelope out).

        An in-process plugin handler receives its :class:`ApiRequest`;
        a remote stub (subprocess) already speaks the envelope wire form.
        Sync work never runs on the Core loop (DEC-P02): a sync plugin
        handler and the blocking IPC round trip are offloaded to the
        default executor, bounded by the pipeline timeout.
        """

        async def _invoke(envelope: dict[str, Any]) -> dict[str, Any]:
            if _is_remote_stub(handler):
                return dict(await asyncio.to_thread(handler, envelope))
            request = _request_from_envelope(envelope)
            if asyncio.iscoroutinefunction(handler):
                result = await handler(request)
            else:
                result = await asyncio.to_thread(handler, request)
            return _normalize_response(result)

        return _invoke

    async def _dispatch_request(
        self, surface_key: tuple[str, str, int], envelope: Mapping[str, Any]
    ) -> dict[str, Any]:
        """Run one invocation inside a surface (the CORE-006 handler step).

        The authorization, the liveness, the quotas and the timeout are
        already enforced by the pipeline around this dispatch; here the
        route is resolved **in the Core table** (API-RT-001) and the
        payload is validated **before** any plugin code runs (arch. 17
        §4). Canonical SDK errors cross back unchanged (GLOB-003).
        """
        surface = self._surfaces.get(surface_key)
        if surface is None:  # withdrawn mid-flight (LC-006)
            raise CapabilityNotFound(f"The api surface {surface_key} was withdrawn")
        method = str(envelope.get("method", "")).upper()
        path = _normalize_incoming_path(str(envelope.get("path", "")))
        route, path_params = _match_route(surface, method, path)
        if route is None:
            raise CapabilityNotFound(
                f"No route {method} {path} on the api surface "
                f"{surface.name}@{surface.major} of plugin {surface.plugin_id!r}"
            )
        body = envelope.get("body")
        if body is None:
            body = {}
        if not isinstance(body, Mapping):
            raise ValidationFailed(f"The request body of {method} {path} must be a JSON object")
        if route.request_schema:
            _validate_body(route.request_schema, body, f"{method} {path}")
        result = route.invoker(
            {
                "method": method,
                "path": route.path,
                "path_params": path_params,
                "query": dict(envelope.get("query") or {}),
                "headers": {
                    str(key): str(value)
                    for key, value in dict(envelope.get("headers") or {}).items()
                },
                "body": dict(body),
                "request_id": str(envelope.get("request_id", "")),
            }
        )
        if inspect.isawaitable(result):
            result = await result
        if not isinstance(result, Mapping) or not {"status", "headers", "body"} <= set(result):
            msg = f"The route {method} {path} returned a malformed response envelope"
            raise RouteError(msg)
        response = dict(result)
        if route.response_schema is not None:
            _validate_body(
                route.response_schema,
                response.get("body"),
                f"the response of {method} {path}",
            )
        return response

    # ------------------------------------------------------------ HTTP entry --

    def invoke_request(
        self,
        *,
        plugin_id: str,
        api_name: str,
        major: int,
        method: str,
        path: str,
        query: Mapping[str, Any],
        headers: Mapping[str, str],
        body: Any,
        request_id: str,
        principal: str = "user",
    ) -> ApiOutcome:
        """Resolve and invoke one route for an authenticated HTTP client
        (arch. 10 §4 — the Core half of the generic pattern).

        The principal is derived at the boundary, never read from the
        request: the local loopback principal for a direct HTTP call in
        v1 (07-02 derives the external ``http-client:<name>`` principals
        — until then a request without the local token never reaches
        this method). The full CORE-006 sequence runs through the
        pipeline; the provider states produce the documented answers:

        - unknown or disabled plugin → ``NOT_FOUND`` (404);
        - present but not serving (paused, stopping, stopped, failed,
          transient) → 503 (the boundary adds ``Retry-After``);
        - everything else is decided by the pipeline (authorization,
          liveness, quotas, validation, timeout, handler containment).

        Raises:
            OrbitError: The typed, common-format failure of the request.
        """
        record = self._plugin_registry.get(plugin_id)
        if record is None:
            msg = f"Unknown plugin {plugin_id!r}: no route is served under its prefix"
            raise NotFoundError(msg, plugin_id=plugin_id)
        state = record.state
        if state is PluginState.DISABLED:
            msg = f"Plugin {plugin_id!r} is disabled: its routes are not served"
            raise NotFoundError(msg, plugin_id=plugin_id)
        if state not in _SERVING_STATES:
            if state is PluginState.PAUSED:
                msg = f"Plugin {plugin_id!r} is paused: retry after resume."
                raise CapabilityUnavailableError(msg, plugin_id=plugin_id)
            msg = f"Plugin {plugin_id!r} is not serving requests (state: {state.value})."
            raise PluginInactiveError(msg, plugin_id=plugin_id)
        try:
            ref = CapabilityRef(kind="api", provider=plugin_id, name=api_name, major=major)
        except CapabilityRefError as error:
            msg = f"Unknown api surface {api_name!r} v{major} of plugin {plugin_id!r}"
            raise NotFoundError(msg, plugin_id=plugin_id) from error
        envelope: dict[str, Any] = {
            "method": str(method).upper(),
            "path": _normalize_incoming_path(str(path)),
            "path_params": {},
            "query": dict(query),
            "headers": {str(key): str(value) for key, value in dict(headers).items()},
            "body": body,
            "request_id": str(request_id),
        }
        pipeline = self._ensure_pipeline()
        try:
            result = pipeline.invoke(
                consumer=principal,
                ref=str(ref),
                payload=envelope,
                handler_error=RouteError,
            )
        except PermissionDenied as error:
            raise PermissionDeniedError(str(error), plugin_id=plugin_id) from error
        except CapabilityNotFound as error:
            raise NotFoundError(str(error), plugin_id=plugin_id) from error
        except CapabilityUnavailable as error:
            raise CapabilityUnavailableError(str(error), plugin_id=plugin_id) from error
        except ValidationFailed as error:
            raise ValidationError(str(error), plugin_id=plugin_id) from error
        except QuotaExceeded as error:
            raise RateLimitedError(str(error), plugin_id=plugin_id) from error
        except OperationTimeout as error:
            raise OrbitTimeoutError(str(error), plugin_id=plugin_id) from error
        except RouteError as error:
            # API-ERR-001: a plugin handler exception never crosses raw —
            # the body carries PLUGIN_ERROR + request_id, the details stay
            # in the Core logs (correlated by the same request_id).
            raise PluginError(str(error), plugin_id=plugin_id) from error
        except SdkError as error:
            raise InternalError(str(error), plugin_id=plugin_id) from error
        return ApiOutcome(
            status=int(result["status"]),
            body=result["body"],
            headers={str(key): str(value) for key, value in dict(result["headers"]).items()},
        )

    # -------------------------------------------------------------- pipeline --

    def _ensure_pipeline(self) -> CapabilityInvocationPipeline:
        if self._capabilities_provider is None or self._host_loop is None:
            raise CapabilityUnavailable("The api invocation is not wired in this deployment")
        if self._pipeline is None:
            self._pipeline = CapabilityInvocationPipeline(
                capability_registry=self._capability_registry,
                permission_manager=self._permission_manager,
                audit_log=self._audit_log,
                quota_enforcer=(
                    self._quota_enforcer
                    if self._quota_enforcer is not None
                    else QuotaEnforcer(self._quota_options)
                ),
                handler_for=self._capabilities_provider.handler_for_ref,
                host_loop=self._host_loop,
                options=InvocationOptions(quota_options=self._quota_options),
            )
        return self._pipeline

    # ---------------------------------------------------------- reconciliation --

    def reconcile_configured_apis(
        self, plugin_id: str, declared: tuple[tuple[str, int], ...]
    ) -> dict[str, tuple[tuple[str, int], ...]]:
        """MANIFEST-001 api reconciliation, version-aware (prompt 07-01).

        The generic lifecycle reconciliation matches capability **names**
        (a surface family registers one ledger entry per name — the undo
        withdraws every major). This pass adds the version precision of
        API-VER-001:

        - a surface major declared in the manifest but never registered
          is a **blocking** gap (the activation fails and is compensated
          — same contract as the generic rule);
        - a registered major with no matching declaration is an
          inventory discrepancy: signalled (warning +
          ``core.api.reconciliation``) without refusing the activation,
          exactly like the tool reconciliation of 06-01.
        """
        registered = {(key[1], key[2]) for key in self._surfaces if key[0] == plugin_id}
        declared_set = set(declared)
        missing = tuple(sorted(declared_set - registered))
        undeclared = tuple(sorted(registered - declared_set))
        if missing:
            msg = (
                "MANIFEST-001 reconciliation failed: the api surfaces "
                f"{missing!r} are declared in the manifest but were not "
                "registered during Initialize"
            )
            raise LifecycleReconciliationGap(msg)
        if undeclared:
            logger.warning(
                "MANIFEST-001 api reconciliation for plugin %r: registered=%s "
                "declared=%s undeclared=%s",
                plugin_id,
                tuple(sorted(registered)),
                tuple(sorted(declared_set)),
                undeclared,
            )
            self._publish(
                "core.api.reconciliation",
                {
                    "plugin_id": plugin_id,
                    "registered": [f"{name}@{major}" for name, major in sorted(registered)],
                    "declared": [f"{name}@{major}" for name, major in sorted(declared_set)],
                    "undeclared": [f"{name}@{major}" for name, major in undeclared],
                    "missing": [f"{name}@{major}" for name, major in missing],
                },
            )
        return {
            "registered": tuple(sorted(registered)),
            "declared": tuple(sorted(declared_set)),
            "undeclared": undeclared,
            "missing": missing,
        }

    # --------------------------------------------------------------- discovery --

    def active_surfaces_of(self, plugin_id: str) -> list[ApiSurface]:
        """The active surfaces of one plugin, sorted by name then major."""
        return [self._surfaces[key] for key in sorted(self._surfaces) if key[0] == plugin_id]

    def api_inventory(self) -> list[dict[str, Any]]:
        """Inventory of the **active** plugins and their api surfaces
        (arch. 10 §7 — a wide read: discovery is never authorization,
        ARCH-004; non-serving plugins are simply absent, their routes
        are withdrawn)."""
        rows: list[dict[str, Any]] = []
        for summary in self._plugin_registry.list_summaries():
            if summary.state not in _SERVING_STATES:
                continue
            rows.append(
                {
                    "plugin_id": summary.plugin_id,
                    "name": summary.name,
                    "version": summary.version,
                    "state": summary.state.value,
                    "execution_mode": summary.execution_mode,
                    "apis": [
                        {
                            "name": surface.name,
                            "major": surface.major,
                            "version": surface.version,
                            "ref": surface.ref,
                            "routes": [
                                {
                                    "method": route.method,
                                    "path": route.path,
                                    "summary": route.summary,
                                }
                                for route in sorted(
                                    surface.routes.values(),
                                    key=lambda route: (route.path, route.method),
                                )
                            ],
                        }
                        for surface in self.active_surfaces_of(summary.plugin_id)
                    ],
                }
            )
        return rows

    def plugin_openapi(self, plugin_id: str) -> dict[str, Any]:
        """The OpenAPI document of one plugin, generated from the
        declared route schemas (arch. 10 §7)."""
        record = self._plugin_registry.get(plugin_id)
        if record is None:
            msg = f"Unknown plugin {plugin_id!r}: no OpenAPI document is available"
            raise NotFoundError(msg, plugin_id=plugin_id)
        paths: dict[str, Any] = {}
        for surface in self.active_surfaces_of(plugin_id):
            for route in surface.routes.values():
                paths.setdefault(_openapi_path(surface, route), {})[route.method.lower()] = (
                    _openapi_operation(surface, route)
                )
        return {
            "openapi": "3.1.0",
            "info": {
                "title": f"Plugin {plugin_id} API",
                "version": record.version or "0.0.0",
                "description": (
                    "Generated by the Orbit Core from the routes declared by "
                    "the plugin (arch. 10 §7)."
                ),
            },
            "paths": paths,
        }

    def plugin_openapi_paths(self) -> dict[str, Any]:
        """The plugin paths of the aggregated Core document
        (``GET /api/core/openapi.json``, arch. 10 §7)."""
        serving = {
            summary.plugin_id
            for summary in self._plugin_registry.list_summaries()
            if summary.state in _SERVING_STATES
        }
        paths: dict[str, Any] = {}
        for surface_key in sorted(self._surfaces):
            surface = self._surfaces[surface_key]
            if surface.plugin_id not in serving:
                continue
            for route in surface.routes.values():
                paths.setdefault(_openapi_path(surface, route), {})[route.method.lower()] = (
                    _openapi_operation(surface, route)
                )
        return paths

    # --------------------------------------------------------------- internals --

    def _publish(self, event_type: str, data: dict[str, Any]) -> None:
        """Publish one gateway event; a bus failure is logged and never
        compromises the dispatch truth (GLOB-004)."""
        if self._event_bus is None or self._producer is None:
            return
        try:
            self._event_bus.publish_threadsafe(event_type, data, producer=self._producer)
        except (EventBusNotRunningError, InvalidEventPayloadError, UnknownEventTypeError) as error:
            logger.error("Cannot publish %s: %s", event_type, error)


# ------------------------------------------------------------------- helpers ---

#: Marker attribute set by the Host Agent bridge on the remote stubs:
#: the invoker then speaks the envelope wire form (API-IPC-001).
REMOTE_STUB_MARKER = "__orbit_remote_route__"


def _is_remote_stub(handler: Any) -> bool:
    """Whether the registered handler already speaks the envelope wire
    form (a subprocess remote stub built by the Host Agent bridge)."""
    return getattr(handler, REMOTE_STUB_MARKER, False) is True


def _request_from_envelope(envelope: Mapping[str, Any]) -> ApiRequest:
    """Build the SDK :class:`ApiRequest` from the JSON-ready envelope."""
    return ApiRequest(
        method=str(envelope["method"]),
        path=str(envelope["path"]),
        path_params=dict(envelope.get("path_params") or {}),
        query=dict(envelope.get("query") or {}),
        headers={
            str(key): str(value) for key, value in dict(envelope.get("headers") or {}).items()
        },
        body=envelope.get("body"),
        request_id=str(envelope.get("request_id", "")),
    )


def _normalize_response(result: Any) -> dict[str, Any]:
    """Normalize one handler result into the response envelope."""
    if isinstance(result, ApiResponse):
        return {"status": result.status, "headers": dict(result.headers), "body": result.body}
    return {"status": 200, "headers": {}, "body": result}


def _normalize_incoming_path(path: str) -> str:
    """Lenient normalization of an incoming request path: collapse the
    duplicate and trailing slashes. Malformed input simply matches no
    route (→ the canonical 404), never an error."""
    if not path:
        return "/"
    if not path.startswith("/"):
        path = "/" + path
    segments = [segment for segment in path.split("/") if segment not in ("", ".")]
    return "/" + "/".join(segments) if segments else "/"


def _match_route(
    surface: ApiSurface, method: str, path: str
) -> tuple[ApiRoute | None, dict[str, str]]:
    """Resolve ``(method, path)`` inside one surface, Core-side only
    (API-RT-001): a static twin first, then the templates in
    registration order (a plugin registers its specific routes before
    the generic ones)."""
    static = surface.routes.get((method, path))
    if static is not None and "{" not in static.path:
        return static, {}
    for route in surface.routes.values():
        if route.method != method:
            continue
        match = route.pattern.match(path)
        if match is not None:
            return route, {key: str(value) for key, value in match.groupdict().items()}
    return None, {}


def _validate_body(schema: Mapping[str, Any], body: Any, what: str) -> None:
    """Validate one payload against a declared JSON Schema — **before**
    any plugin code runs (arch. 17 §4). The message names the offending
    fields, never an internal traceback."""
    validator = Draft202012Validator(dict(schema))
    errors = sorted(validator.iter_errors(body), key=lambda error: list(error.path))
    if errors:
        details = "; ".join(
            f"{'.'.join(str(part) for part in error.path) or '<root>'}: {error.message}"
            for error in errors
        )
        raise ValidationFailed(f"Invalid payload for {what}: {details}")


def _openapi_path(surface: ApiSurface, route: ApiRoute) -> str:
    """The full URL path of one route (arch. 10 §4)."""
    suffix = "" if route.path == "/" else route.path
    return f"/api/plugins/{surface.plugin_id}/{surface.name}/v{surface.major}{suffix}"


def _openapi_operation(surface: ApiSurface, route: ApiRoute) -> dict[str, Any]:
    """One OpenAPI operation, generated from the declared schemas."""
    operation: dict[str, Any] = {
        "summary": route.summary or f"{route.method} {route.path}",
        "tags": [surface.plugin_id],
        "x-orbit-capability": surface.ref,
        "responses": {"200": {"description": "Successful route invocation"}},
    }
    if route.request_schema:
        operation["requestBody"] = {
            "content": {"application/json": {"schema": route.request_schema}},
        }
    if route.response_schema:
        operation["responses"]["200"]["content"] = {
            "application/json": {"schema": route.response_schema},
        }
    return operation
