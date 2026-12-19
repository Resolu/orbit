"""CoreAdminApi — the administration component backing ``/api/core/*``
(prompt 04-04).

A thin Core component (prompt 01-02 registry) that wires the pieces the
admin routes need:

- the ``PluginManager`` facade (prompt 02-06, arch. 03 §8) — the **only**
  administration entry point: routes never bypass it to reach the
  LifecycleManager (CORE-002);
- the EventBus (prompt 01-03) — through the :class:`UiEventHub` for the
  WebSocket channel;
- the UiBridge (prompt 03-02) — read-only projection of the navigation
  registrations of each plugin;
- the loopback token store (DEC-V23) — local authentication, refusal by
  default (API-AUTH-001).

Asynchronous lifecycle actions (arch. 06 §4) are **accepted, never awaited**:
the route returns ``202`` with an operation handle immediately; the
facade/transition runs as a background task and the outcome is observed
through the WebSocket (LC-004) and the GET reconciliation (DEC-T13). The
component keeps a bounded ledger of the last operations (log correlation
only — no state duplication of the registry, LC-004).
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import hashlib
import json
import logging
import os
import platform
import re
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from fastapi import Request, WebSocket
from pydantic import ValidationError

from orbit.core.api.auth import (
    LOCAL_PRINCIPAL,
    LoopbackTokenStore,
    bearer_token_from_request,
    is_loopback_client,
    token_from_websocket,
)
from orbit.core.api.events_ws import (
    DEFAULT_HEARTBEAT_SECONDS,
    UiEventHub,
    new_operation_id,
    run_connection,
)
from orbit.core.api.keys import (
    ApiKey,
    ApiKeyNameError,
    ApiKeyNotFoundError,
    ApiKeyStore,
    DuplicateApiKeyNameError,
)
from orbit.core.api.models import (
    AccessRequestDecisionResponse,
    AccessRequestListResponse,
    AccessRequestModel,
    ActionAcceptedResponse,
    ActionRequestListResponse,
    ActionRequestModel,
    ActionRequestResponse,
    AdminCapabilityCatalogItem,
    AdminCapabilityCatalogResponse,
    AdminCapabilityListResponse,
    AdminCapabilityModel,
    ApiKeyCreatedResponse,
    ApiKeyCreateRequest,
    ApiKeyListResponse,
    ApiKeyModel,
    AuditEntryModel,
    AuditListResponse,
    CapabilityAccessModel,
    CapabilityAvailabilityModel,
    CapabilityConsumerModel,
    CapabilityDetailModel,
    CapabilityMetadataModel,
    CapabilityProviderModel,
    ConfigurationSnapshotResponse,
    ConfigurationUpdateResponse,
    GrantCreateRequest,
    GrantListResponse,
    GrantModel,
    GrantMutationResponse,
    HealthIncidentListResponse,
    HealthIncidentModel,
    HealthLimitsModel,
    HealthPolicyModel,
    InstallPackageModel,
    InstallPreflightResponse,
    InstallResponse,
    LogEntryModel,
    LogListResponse,
    LogSourcesResponse,
    ManifestMetadataModel,
    McpCallModel,
    McpClientModel,
    McpClientRevokeResponse,
    McpClientTokenModel,
    McpEntryModel,
    McpErrorModel,
    McpExposureDetailModel,
    McpExposureModel,
    McpGrantModel,
    McpOverviewResponse,
    McpProviderModel,
    McpServerModel,
    McpSessionActionResponse,
    NavigationSnapshotResponse,
    NotificationBulkReadResponse,
    NotificationCountersResponse,
    NotificationListResponse,
    NotificationModel,
    NotificationReadResponse,
    PermissionCheckResponse,
    PluginConfigSnapshotResponse,
    PluginConfigUpdateRequest,
    PluginConfigUpdateResponse,
    PluginDataSummary,
    PluginDetailResponse,
    PluginHealthOverviewListResponse,
    PluginHealthOverviewModel,
    PluginHealthResponse,
    PluginHealthSample,
    PluginListItem,
    PluginListResponse,
    PluginViewRegistration,
    PurgeDataRequest,
    RestartResponse,
    SystemInfoResponse,
    ToolCatalogItem,
    ToolCatalogResponse,
    ToolConsumerModel,
    ToolDetailModel,
    ToolInvocationStampModel,
    ToolProviderModel,
    ToolRecommendationGroupModel,
    ToolRecommendationModel,
    ToolRecommendationsResponse,
    UninstallRequest,
    UpdateCheckResponse,
)
from orbit.core.config.errors import (
    ConfigurationConflictError,
    ConfigurationError,
    ConfigurationValidationError,
    ConfigurationWriteError,
)
from orbit.core.config.manager import (
    ConfigurationManager,
    plugin_config_revision,
    redact_plugin_config,
    select_plugin_config_paths,
)
from orbit.core.config.schema import OrbitConfig, model_defaults
from orbit.core.config.writer import ConfigWriteError, write_config_file
from orbit.core.errors import ErrorCode, NotFoundError, OrbitError
from orbit.core.events.bus import EventBus
from orbit.core.mcp.consumption import McpConsumptionManager
from orbit.core.mcp.gateway import McpGateway
from orbit.core.notifications import (
    ActionRequestForbiddenError,
    ActionRequestManager,
    ActionRequestNotFoundError,
    ActionRequestRecord,
    ActionRequestStateError,
    ActionRequestTargetError,
    ActionRequestValidationError,
    Notification,
    NotificationCategory,
    NotificationCenter,
    NotificationLevel,
    NotificationNotFoundError,
    NotificationPriority,
    NotificationRequestState,
)
from orbit.core.permissions.audit import AuditAction, AuditLog
from orbit.core.permissions.authorization import AuthorizationRegistry, GrantRequest, GrantState
from orbit.core.permissions.capabilities import CapabilityRegistry, CapabilityStatus
from orbit.core.permissions.errors import (
    AccessRequestNotFoundError,
    AccessRequestStateError,
    CapabilityRefError,
    DuplicateGrantError,
    GrantNotFoundError,
    GrantStateError,
    PermissionLayerError,
)
from orbit.core.permissions.manager import PermissionManager
from orbit.core.permissions.refs import (
    CapabilityRef,
    parse_capability_ref,
    parse_config_write_object,
)
from orbit.core.permissions.requests import AccessRequestRegistry, AccessRequestState
from orbit.core.plugins.manager.manager import PluginManager
from orbit.core.plugins.manager.results import Result
from orbit.core.plugins.registry.registry import PluginNotFoundError
from orbit.core.plugins.registry.states import FAILURE_STATES, TRANSIENT_STATES, PluginState
from orbit.core.services import Service
from orbit.core.tools.manager import ToolManager
from orbit.core.tools.registry import ToolRegistry
from orbit.core.ui.bridge import RegisteredView, UiBridge
from orbit.core.version import ORBIT_CORE_VERSION, ORBIT_SDK_VERSION

logger = logging.getLogger("orbit.core.api")

#: Settings whose change is only applied by a Core restart (arch. 15 §5):
#: the bind address/port are consumed at HTTP-server construction, the log
#: level/retention at LoggingSystem construction and the event buffer at
#: EventBus construction. Everything else is read from the active
#: ConfigurationManager at use time (CUI-1403 restart badge).
RESTART_REQUIRED_PATHS: Final[tuple[str, ...]] = (
    "server.host",
    "server.port",
    "events.subscriber_buffer",
    "logs.level",
    "logs.retention_days",
)

#: Bounded ledger of the last accepted operations (log correlation only).
OPERATION_LEDGER_SIZE: Final[int] = 256

#: Default/max bounds for the logs projection (ui 12, CUI-1201).
DEFAULT_LOG_LIMIT: Final[int] = 500
MAX_LOG_LIMIT: Final[int] = 10000

#: Logger namespace roots (01-05): source is derived from this, never from
#: a plugin-supplied field (CUI-1202).
PLUGIN_LOGGER_PREFIX: Final[str] = "orbit.plugins."
CORE_LOGGER_PREFIX: Final[str] = "orbit.core."

#: Structured log keys emitted by StructuredJsonFormatter (01-05).
_LOG_KNOWN_KEYS: Final[frozenset[str]] = frozenset(
    {
        "ts",
        "level",
        "logger",
        "message",
        "component",
        "plugin_id",
        "request_id",
        "invocation_id",
        "exception",
    }
)

_LOG_LEVEL_NORMALIZE: Final[dict[str, str]] = {
    "TRACE": "trace",
    "DEBUG": "debug",
    "INFO": "info",
    "WARNING": "warn",
    "WARN": "warn",
    "ERROR": "error",
    "CRITICAL": "error",
    "FATAL": "error",
}


#: Default pagination bounds (arch. 10 §10).
DEFAULT_PAGE_LIMIT: Final[int] = 50
MAX_PAGE_LIMIT: Final[int] = 200

#: Bounded health history per plugin (arch. 16 §7: history borné).
PLUGIN_HEALTH_HISTORY_LIMIT: Final[int] = 20


class ActionRefusedError(OrbitError):
    """An administration action was refused before any transition ran.

    Carries the HTTP status the route must answer with (409 for the LC-001
    refusals) while keeping a canonical :class:`ErrorCode` — the common
    error format of arch. 10 §9 is unchanged."""

    def __init__(
        self,
        message: str,
        *,
        code: str | ErrorCode = ErrorCode.VALIDATION_FAILED,
        plugin_id: str | None = None,
        details: dict[str, Any] | None = None,
        http_status: int = 409,
    ) -> None:
        super().__init__(message, code=code, plugin_id=plugin_id, details=details)
        self.http_status = http_status


@dataclass(frozen=True, slots=True)
class _OperationRecord:
    """One accepted administration operation (bounded ledger entry)."""

    operation_id: str
    plugin_id: str
    operation: str
    accepted_at: str
    outcome: str | None = None
    completed_at: str | None = None
    result_code: str | None = None
    state: str | None = None
    detail: str | None = None


@dataclass(slots=True)
class _Dependencies:
    """Resolved collaborators of the admin API (all wired by the bootstrap)."""

    plugin_manager: PluginManager
    event_bus: EventBus
    ui_bridge: UiBridge | None
    plugins_data_dir: Path
    # Prompt 05-03: the authorization truth behind the access-request
    # administration endpoints (arch. 12 §6 — the UI/CLI administration
    # surface, never the SDK). ``None`` keeps the endpoints answering
    # CAPABILITY_UNAVAILABLE instead of silently skipping the checks.
    authorization_registry: AuthorizationRegistry | None = None
    access_request_registry: AccessRequestRegistry | None = None
    # Prompt 05-04: the remaining permission-truth collaborators behind the
    # permissions-page endpoints (arch. 12 §6/§7) — the active capability
    # inventory (modal select, CAP-001), the append-only AuditLog (history
    # tab, CUI-805) and the PermissionManager (no-cache consultation for the
    # navigation permission evaluation, CUI-317/CUI-318). ``None`` keeps the
    # endpoints answering CAPABILITY_UNAVAILABLE.
    capability_registry: CapabilityRegistry | None = None
    audit_log: AuditLog | None = None
    permission_manager: PermissionManager | None = None
    # Prompt 06-01: the ToolManager behind the /tools recommendations
    # endpoint and the risk markers of the tool capabilities (arch. 14
    # §4/§5). ``None`` keeps the endpoint answering
    # CAPABILITY_UNAVAILABLE instead of answering without the registry.
    tool_manager: ToolManager | None = None
    # Prompt 06-03: the ToolRegistry behind the /tools catalogue/detail
    # endpoints (the tool-specific contract fields: risk, forced audit,
    # default timeout — arch. 14 §2). Read-only consumption; the
    # ToolManager/ToolRegistry themselves are never modified here.
    tool_registry: ToolRegistry | None = None
    # Prompt 08-03: the MCP gateway and its consumption half behind the
    # /mcp page endpoints. Read-only projections and the two confirmed
    # session actions; ``None`` keeps the endpoints answering
    # CAPABILITY_UNAVAILABLE instead of pretending the gateway exists.
    mcp_gateway: McpGateway | None = None
    mcp_consumption: McpConsumptionManager | None = None
    # Prompt 04-11: the settings page reads/writes the active global
    # configuration through the ConfigurationManager (CFG-001/CFG-002) and
    # reports the resolved directories of the environment.
    configuration: ConfigurationManager | None = None
    plugins_dir: Path | None = None
    #: Set by the bootstrap: asks the application to restart itself. The
    #: CLI performs a graceful shutdown then a process re-exec (no internal
    #: supervisor is required).
    restart_callback: Callable[[], None] | None = None
    heartbeat_seconds: float = DEFAULT_HEARTBEAT_SECONDS
    # Prompt 09-01: the NotificationCenter behind the /notifications
    # administration endpoints. ``None`` keeps them answering
    # CAPABILITY_UNAVAILABLE instead of pretending the centre exists.
    notification_center: NotificationCenter | None = None
    #: Prompt 09-02: the action-request lifecycle behind the response,
    #: cancellation and listing endpoints. ``None`` keeps them answering
    #: CAPABILITY_UNAVAILABLE.
    action_request_manager: ActionRequestManager | None = None
    #: Prompt 10-01: the HealthMonitor behind the health endpoints. ``None``
    #: keeps the 04-04 projection (lifecycle events only).
    health_monitor: Any = None


def plugin_health_status(state: PluginState) -> str:
    """Map a plugin state to the health vocabulary of arch. 16 §7."""
    if state is PluginState.ACTIVE:
        return "healthy"
    if state in FAILURE_STATES:
        return "degraded" if state is PluginState.DEGRADED else "failed"
    if state in TRANSIENT_STATES:
        return "unknown"
    return "offline"


def _normalize_log_level(value: str) -> str:
    name = str(value).strip().upper()
    return _LOG_LEVEL_NORMALIZE.get(name, name.lower() or "info")


def _plugin_id_from_logger(logger_name: str) -> str | None:
    if logger_name.startswith(PLUGIN_LOGGER_PREFIX):
        rest = logger_name[len(PLUGIN_LOGGER_PREFIX) :]
        plugin_id = rest.split(".", 1)[0].strip()
        return plugin_id or None
    return None


def _log_source_from_logger(logger_name: str) -> tuple[str, str | None]:
    plugin_id = _plugin_id_from_logger(logger_name)
    if plugin_id is not None:
        return ("plugins", plugin_id)
    return ("core", None)


def _parse_iso8601(value: str | None) -> datetime | None:
    if not value:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _clamp_log_limit(limit: int | None) -> int:
    if limit is None:
        return DEFAULT_LOG_LIMIT
    return max(1, min(int(limit), MAX_LOG_LIMIT))


def _log_file_sort_key(path: Path) -> tuple[int, str]:
    # orbit.log (active) first, then .1 newest rotation, ..., then others.
    name = path.name
    if name == "orbit.log":
        return (0, name)
    suffix = name.rsplit(".", 1)[-1]
    if suffix.isdigit():
        return (1, f"{int(suffix):06d}")
    return (2, name)


def _coerce_log_str(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return str(value)


def _log_entry_from_record(record: dict[str, Any]) -> LogEntryModel | None:
    logger_name = _coerce_log_str(record.get("logger")) or "orbit"
    message = _coerce_log_str(record.get("message")) or ""
    ts = _coerce_log_str(record.get("ts")) or ""
    level = _normalize_log_level(_coerce_log_str(record.get("level")) or "INFO")
    source, plugin_id = _log_source_from_logger(logger_name)

    # CUI-1202: source identity comes from logger namespace only.
    # Never trust a plugin-supplied "source" field; keep it as data if present.
    correlation: dict[str, str] = {}
    for key in ("request_id", "invocation_id"):
        value = record.get(key)
        if isinstance(value, str) and value:
            correlation[key] = value

    known = set(_LOG_KNOWN_KEYS) | {"_file", "_line", "source"}
    fields: dict[str, Any] = {}
    for key, value in record.items():
        if key in known:
            continue
        fields[key] = value
    # Preserve a plugin-supplied source field as inert data for forensics, but
    # do not use it as identity.
    if "source" in record and _coerce_log_str(record.get("source")) not in (
        None,
        source,
        plugin_id,
    ):
        fields["reported_source"] = record.get("source")

    exception = _coerce_log_str(record.get("exception"))
    file_name = _coerce_log_str(record.get("_file")) or "orbit.log"
    line_no = record.get("_line")
    stable = f"{file_name}:{line_no}:{ts}:{logger_name}:{level}:{message}"
    entry_id = hashlib.sha1(stable.encode("utf-8", errors="replace")).hexdigest()[:16]
    return LogEntryModel(
        id=entry_id,
        ts=ts,
        level=level,
        logger=logger_name,
        source=source,
        plugin_id=plugin_id,
        message=message,
        correlation=correlation,
        fields=fields,
        exception=exception,
    )


def _log_entry_matches(entry: LogEntryModel, query: str) -> bool:
    haystacks = [entry.message, entry.logger, entry.source, entry.plugin_id or "", entry.level]
    haystacks.extend(entry.correlation.values())
    for key, value in entry.fields.items():
        haystacks.append(str(key))
        haystacks.append(str(value))
    if entry.exception:
        haystacks.append(entry.exception)
    return any(query in str(value).lower() for value in haystacks)


class CoreAdminApi(Service):
    """Administration component of the Core (name ``core-admin-api``).

    Registers after ``plugin-manager`` and ``event_bus``; starting it
    resolves the loopback token and subscribes the WebSocket hub to the
    event bus.
    """

    def __init__(
        self,
        *,
        home: Path,
        plugin_manager: PluginManager,
        event_bus: EventBus,
        ui_bridge: UiBridge | None = None,
        plugins_data_dir: Path,
        authorization_registry: AuthorizationRegistry | None = None,
        access_request_registry: AccessRequestRegistry | None = None,
        capability_registry: CapabilityRegistry | None = None,
        audit_log: AuditLog | None = None,
        permission_manager: PermissionManager | None = None,
        tool_manager: ToolManager | None = None,
        tool_registry: ToolRegistry | None = None,
        mcp_gateway: McpGateway | None = None,
        mcp_consumption: McpConsumptionManager | None = None,
        configuration: ConfigurationManager | None = None,
        plugins_dir: Path | None = None,
        restart_callback: Callable[[], None] | None = None,
        started_at: datetime | None = None,
        heartbeat_seconds: float = DEFAULT_HEARTBEAT_SECONDS,
        state_coalesce_seconds: float = 0.1,
        log_retention_days: int = 14,
        token_store: LoopbackTokenStore | None = None,
        api_key_store: ApiKeyStore | None = None,
        notification_center: NotificationCenter | None = None,
        action_request_manager: ActionRequestManager | None = None,
        health_monitor: Any = None,
    ) -> None:
        super().__init__(
            name="core-admin-api",
            dependencies=("event_bus", "plugin-manager"),
        )
        self._deps = _Dependencies(
            plugin_manager=plugin_manager,
            event_bus=event_bus,
            ui_bridge=ui_bridge,
            plugins_data_dir=plugins_data_dir,
            authorization_registry=authorization_registry,
            access_request_registry=access_request_registry,
            capability_registry=capability_registry,
            audit_log=audit_log,
            permission_manager=permission_manager,
            tool_manager=tool_manager,
            tool_registry=tool_registry,
            mcp_gateway=mcp_gateway,
            mcp_consumption=mcp_consumption,
            configuration=configuration,
            plugins_dir=plugins_dir,
            restart_callback=restart_callback,
            heartbeat_seconds=heartbeat_seconds,
            notification_center=notification_center,
            action_request_manager=action_request_manager,
            health_monitor=health_monitor,
        )
        self._token_store = token_store if token_store is not None else LoopbackTokenStore(home)
        self._api_key_store = api_key_store
        self._hub = UiEventHub(state_coalesce_seconds=state_coalesce_seconds)
        self._started_at = started_at or datetime.now(UTC)
        self._ledger: deque[_OperationRecord] = deque(maxlen=OPERATION_LEDGER_SIZE)
        self._tasks: set[asyncio.Task[None]] = set()
        self._log_retention_days = max(1, int(log_retention_days))
        self._home = home

    # ------------------------------------------------------------- service ---

    @property
    def token_store(self) -> LoopbackTokenStore:
        """The loopback token store (for the CLI/tests to surface the path)."""
        return self._token_store

    @property
    def loopback_token(self) -> str:
        """The resolved loopback token (never logged)."""
        return self._token_store.resolve()

    @property
    def api_key_store(self) -> ApiKeyStore | None:
        """The named external key store, when wired (prompt 07-02)."""
        return self._api_key_store

    @property
    def hub(self) -> UiEventHub:
        """The WebSocket fan-out hub."""
        return self._hub

    async def start(self) -> None:
        """Resolve the loopback token and subscribe the hub to the bus."""
        self._token_store.resolve()
        self._hub.start(self._deps.event_bus)

    async def stop(self) -> None:
        """Unsubscribe the hub, disconnect the clients, cancel the pending
        operation tasks (their transitions are owned by the LifecycleManager
        and keep running under its own timeouts)."""
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
        self._hub.stop()

    # ---------------------------------------------------------------- auth ---

    def authenticate_request(self, request: Request) -> None:
        """Verify the **local** loopback token of an admin HTTP request.

        The administration surface is reserved to the local UI: named external
        keys are refused here (they only reach the plugin gateway). The local
        token itself is loopback-only (prompt 07-02 §12). Refusal by default
        (API-AUTH-001); an authentication refusal is journalised.

        Raises:
            OrbitError: ``UNAUTHENTICATED`` when the credential is missing,
                wrong, or presented from a non-loopback client.
        """
        started = time.perf_counter()
        route = request.url.path
        if self._local_token_valid(request):
            logger.debug("Auth ok: principal=%s route=%s", LOCAL_PRINCIPAL, route)
            return
        self._audit_auth_denial(request, route=route, started=started)
        logger.warning(
            "Auth refused: principal=anonymous route=%s decision=deny (API-AUTH-001)",
            route,
        )
        msg = "Missing or invalid loopback token (local authentication, DEC-V23)."
        raise OrbitError(msg, code=ErrorCode.UNAUTHENTICATED)

    def authenticate_gateway_request(self, request: Request) -> str:
        """Resolve the principal of one plugin-gateway request (prompt 07-02).

        Two distinct credentials are accepted at the gateway boundary:

        - the **local loopback token**, from a loopback client only, attributed
          to the internal ``user`` principal;
        - a **named API key**, attributed to ``http-client:<name>``.

        Resolving a principal only authenticates the caller: authorizing the
        route stays the PermissionManager's decision on every invocation
        (API-AUTH-001 — a valid key is never a right). The resolved principal
        is stored on ``request.state.principal`` for the dispatch.

        Returns:
            The Core-resolved principal (never caller-declared).

        Raises:
            OrbitError: ``UNAUTHENTICATED`` (401) when no credential resolves.
        """
        started = time.perf_counter()
        route = request.url.path
        principal = self._resolve_principal(request)
        if principal is None:
            self._audit_auth_denial(request, route=route, started=started)
            logger.warning(
                "Auth refused: principal=anonymous route=%s decision=deny (API-AUTH-001)",
                route,
            )
            msg = "Missing or invalid API credential (API-AUTH-001)."
            raise OrbitError(msg, code=ErrorCode.UNAUTHENTICATED)
        request.state.principal = principal
        request.state.auth_started_at = started
        logger.debug("Auth ok: principal=%s route=%s", principal, route)
        return principal

    def authenticate_websocket(self, websocket: WebSocket) -> None:
        """Verify the local loopback token of a WebSocket handshake.

        Browsers cannot set custom headers on a WebSocket handshake, so the
        token may travel in ``?token=``; the loopback-only rule still applies.

        Raises:
            OrbitError: ``UNAUTHENTICATED`` when the credential is missing,
                wrong, or presented from a non-loopback client.
        """
        started = time.perf_counter()
        candidate = token_from_websocket(websocket)
        if is_loopback_client(websocket) and self._token_store.verify(candidate):
            logger.debug("Auth ok (ws): principal=%s", LOCAL_PRINCIPAL)
            return
        self._audit_auth_denial(websocket, route="/api/core/events", started=started)
        logger.warning("Auth refused (ws): principal=anonymous decision=deny (API-AUTH-001)")
        msg = "Missing or invalid loopback token (local authentication, DEC-V23)."
        raise OrbitError(msg, code=ErrorCode.UNAUTHENTICATED)

    def _local_token_valid(self, request: Request) -> bool:
        """The local token, **only** from a loopback client."""
        candidate = bearer_token_from_request(request)
        return (
            bool(candidate) and is_loopback_client(request) and self._token_store.verify(candidate)
        )

    def _resolve_principal(self, request: Request) -> str | None:
        """Resolve the gateway principal from the presented credential."""
        if self._local_token_valid(request):
            return LOCAL_PRINCIPAL
        candidate = bearer_token_from_request(request)
        if candidate and self._api_key_store is not None:
            return self._api_key_store.authenticate(candidate)
        return None

    def _audit_auth_denial(
        self, request: Request | WebSocket, *, route: str, started: float
    ) -> None:
        """Journal one authentication refusal (never fails the refusal)."""
        audit = self._deps.audit_log
        if audit is None:
            return
        request_id = getattr(getattr(request, "state", None), "request_id", "") or None
        latency_ms = max(0.0, (time.perf_counter() - started) * 1000.0)
        try:
            audit.append(
                principal="anonymous",
                object=route,
                action=AuditAction.AUTHENTICATION_DENIED,
                result="denied",
                request_id=request_id,
                details={
                    "route": route,
                    "decision": "deny",
                    "cause": "unauthenticated",
                    "latency_ms": round(latency_ms, 3),
                },
            )
        except Exception:  # auditing never breaks authentication
            logger.exception("Cannot journal the authentication refusal for %s", route)

    # ------------------------------------------------------ api keys (07-02) ---

    def list_api_keys(self) -> ApiKeyListResponse:
        """Every named external key in every state (prompt 07-02, ui 09 §6).

        Never reveals a secret (only the metadata and the revoked state).
        """
        store = self._require_api_key_store()
        items = [_api_key_model(key) for key in store.list_keys()]
        return ApiKeyListResponse(items=items, total=len(items))

    def create_api_key(
        self, body: ApiKeyCreateRequest, *, request_id: str = ""
    ) -> ApiKeyCreatedResponse:
        """Create one named key and reveal its secret once (CUI-905).

        The key is only a credential: it grants no route by itself (a grant in
        the AuthorizationRegistry is a separate human decision, API-AUTH-001).

        Raises:
            OrbitError: ``VALIDATION_FAILED`` for a malformed name,
                ``CAPABILITY_UNAVAILABLE`` when unwired,
                ``ActionRefusedError`` (409) when an active key carries the name.
        """
        store = self._require_api_key_store()
        try:
            key, secret = store.create(body.name, created_by=LOCAL_PRINCIPAL)
        except ApiKeyNameError as error:
            raise OrbitError(str(error), code=ErrorCode.VALIDATION_FAILED) from error
        except DuplicateApiKeyNameError as error:
            raise ActionRefusedError(
                str(error),
                code=ErrorCode.VALIDATION_FAILED,
                details={"name": body.name.strip()},
            ) from error
        except PermissionLayerError as error:
            raise OrbitError(
                f"The api key creation failed: {error}", code=ErrorCode.INTERNAL
            ) from error
        self._journal_key_change(key, AuditAction.API_KEY_CREATED, request_id=request_id)
        logger.info("Api key %s created through the admin API (request %s)", key.name, request_id)
        return ApiKeyCreatedResponse(secret=secret, **_api_key_model(key).model_dump())

    def revoke_api_key(self, key_id: str, *, request_id: str = "") -> ApiKeyModel:
        """Revoke one named key; effective at the next request (prompt 07-02).

        Revocation is a state, never a deletion: the row and the audit history
        stay consultable, and the key's next authentication is refused.

        Raises:
            NotFoundError: No key carries this identifier.
            OrbitError: ``CAPABILITY_UNAVAILABLE`` when unwired.
        """
        store = self._require_api_key_store()
        try:
            key = store.revoke(key_id, revoked_by=LOCAL_PRINCIPAL)
        except ApiKeyNotFoundError as error:
            raise NotFoundError(str(error)) from error
        except PermissionLayerError as error:
            raise OrbitError(
                f"The api key revocation failed: {error}", code=ErrorCode.INTERNAL
            ) from error
        self._journal_key_change(key, AuditAction.API_KEY_REVOKED, request_id=request_id)
        logger.info("Api key %s revoked through the admin API (request %s)", key.name, request_id)
        return _api_key_model(key)

    def _journal_key_change(self, key: ApiKey, action: AuditAction, *, request_id: str) -> None:
        """Journal a key creation/revocation (who, when, which key)."""
        audit = self._deps.audit_log
        if audit is None:
            return
        try:
            audit.append(
                principal=LOCAL_PRINCIPAL,
                object=key.principal,
                action=action,
                result="committed",
                request_id=request_id or None,
                details={
                    "key_id": key.key_id,
                    "name": key.name,
                    "principal": key.principal,
                    "state": key.state,
                },
            )
        except Exception:  # auditing never breaks the key operation
            logger.exception("Cannot journal the api key change for %s", key.key_id)

    def journal_api_request(
        self,
        *,
        principal: str,
        route: str,
        decision: str,
        status: int,
        request_id: str,
        latency_ms: float,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Journal one authenticated gateway request (prompt 07-02 task 4).

        Every request that reached the gateway boundary is recorded in the
        append-only AuditLog with its principal, route, decision and the
        Core-measured latency (arch. 12 §7) — a refusal never relies on the
        LoggingSystem alone (PERM-007). The latency is measured here, around
        the Core dispatch, never copied from a client metric.
        """
        audit = self._deps.audit_log
        if audit is None:
            return
        payload: dict[str, Any] = {
            "route": route,
            "decision": decision,
            "status": status,
            "latency_ms": round(max(0.0, latency_ms), 3),
        }
        if details:
            payload.update(details)
        try:
            audit.append(
                principal=principal,
                object=route,
                action=AuditAction.API_REQUEST,
                result=decision,
                request_id=request_id or None,
                details=payload,
            )
        except Exception:  # auditing never breaks the request
            logger.exception("Cannot journal the api request %s for %s", route, principal)

    # ------------------------------------------------------------- queries ---

    def list_plugins(self, *, limit: int | None, cursor: str | None) -> PluginListResponse:
        """Paginated projection of ``PluginManager.list_plugins`` (sorted by
        plugin id; opaque offset cursor, arch. 10 §10)."""
        summaries = sorted(self._deps.plugin_manager.list_plugins(), key=lambda s: s.plugin_id)
        offset = _decode_cursor(cursor)
        page_limit = _clamp_limit(limit)
        window = summaries[offset : offset + page_limit]
        next_offset = offset + page_limit
        next_cursor = _encode_cursor(next_offset) if next_offset < len(summaries) else None
        return PluginListResponse(
            items=[
                PluginListItem(
                    plugin_id=summary.plugin_id,
                    name=summary.name,
                    version=summary.version,
                    state=summary.state,
                    cause=summary.cause,
                    execution_mode=summary.execution_mode,
                    installed_at=summary.installed_at,
                    state_changed_at=summary.state_changed_at,
                )
                for summary in window
            ],
            total=len(summaries),
            next_cursor=next_cursor,
        )

    def plugin_detail(self, plugin_id: str) -> PluginDetailResponse:
        """Detail of one plugin: summary + diagnostics + views + data size.

        Raises:
            NotFoundError: The plugin is not registered (``Absent``).
        """
        manager = self._deps.plugin_manager
        try:
            diagnostics = manager.diagnostics(plugin_id)
        except Exception as error:
            raise _not_found(plugin_id, error) from error
        # Manifest metadata projection (prompt 04-06, CUI-507): read-only,
        # ``None`` when the manifest cannot be read at all (never fatal for
        # the detail of an ``InstalledInvalid`` plugin).
        manifest = manager.manifest_metadata(plugin_id)
        summary = next(
            (item for item in manager.list_plugins() if item.plugin_id == plugin_id),
            None,
        )
        if summary is None:  # pragma: no cover - registry invariant
            raise _not_found(plugin_id, None)
        return PluginDetailResponse(
            plugin_id=diagnostics.plugin_id,
            name=summary.name,
            version=summary.version,
            state=diagnostics.state,
            cause=summary.cause,
            execution_mode=summary.execution_mode,
            installed_at=summary.installed_at,
            state_changed_at=summary.state_changed_at,
            transition_in_progress=diagnostics.transition_in_progress,
            error_cause=(
                diagnostics.error_cause.model_dump(mode="json")
                if diagnostics.error_cause is not None
                else None
            ),
            active_registrations=list(diagnostics.active_registrations),
            recent_events=[event.model_dump(mode="json") for event in diagnostics.recent_events],
            load_warnings=list(diagnostics.load_warnings),
            partial_unload=diagnostics.partial_unload,
            partial_unload_message=diagnostics.partial_unload_message,
            views=[
                PluginViewRegistration(
                    view_id=view.view_id,
                    label=view.label,
                    icon=view.icon,
                    route=view.route,
                    section=view.section,
                    permission=view.permission,
                    title=view.title,
                    description=view.description,
                    ui_version=view.ui_version,
                    renderer=view.renderer,
                    web_entry=view.web_entry,
                )
                for view in self._registered_views(plugin_id)
            ],
            data=self._data_summary(plugin_id),
            manifest=(
                ManifestMetadataModel(
                    description=manifest.description,
                    author=manifest.author,
                    license=manifest.license,
                    homepage=manifest.homepage,
                    execution_mode=manifest.execution_mode,
                    orbit_min=manifest.orbit_min,
                    orbit_max=manifest.orbit_max,
                    sdk_min=manifest.sdk_min,
                    capabilities=[
                        CapabilityMetadataModel(
                            kind=capability.kind,
                            name=capability.name,
                            description=capability.description,
                        )
                        for capability in manifest.capabilities
                    ],
                    recommended_permissions=list(manifest.recommended_permissions),
                    recommended_tools=list(manifest.recommended_tools),
                    config_schema_path=manifest.config_schema_path,
                )
                if manifest is not None
                else None
            ),
        )

    def navigation_snapshot(self) -> NavigationSnapshotResponse:
        """Read-only snapshot of the UiBridge registry (prompt 03-02).

        Reconciliation source of a (re)connecting UI client (DEC-T13): the
        client rebuilds its navigation by GET, then applies the live
        ``ui.navigation.changed`` events (CUI-308). Navigation metadata
        only, never view content (CUI-1502).
        """
        bridge = self._deps.ui_bridge
        registered = bridge.views() if bridge is not None else ()
        return NavigationSnapshotResponse(
            views=[
                PluginViewRegistration(
                    view_id=view.view_id,
                    label=view.label,
                    icon=view.icon,
                    route=view.route,
                    section=view.section,
                    permission=view.permission,
                    title=view.title,
                    description=view.description,
                    ui_version=view.ui_version,
                    renderer=view.renderer,
                    web_entry=view.web_entry,
                )
                for view in registered
            ],
            plugins={
                item.plugin_id: item.state for item in self._deps.plugin_manager.list_plugins()
            },
        )

    def plugin_health(self, plugin_id: str) -> PluginHealthResponse:
        """Health + bounded history of one plugin (arch. 16 §7).

        Raises:
            NotFoundError: The plugin is not registered (``Absent``).
        """
        manager = self._deps.plugin_manager
        try:
            state = manager.get_state(plugin_id)
        except Exception as error:
            raise _not_found(plugin_id, error) from error
        prefix = f"plugin.{plugin_id}."
        history: list[PluginHealthSample] = []
        for event in self._deps.event_bus.recent_events():
            if not event.type.startswith(prefix):
                continue
            if event.type not in (
                f"plugin.{plugin_id}.state.changed",
                f"plugin.{plugin_id}.process_killed",
            ):
                continue
            new_state = event.data.get("new_state")
            status = (
                plugin_health_status(PluginState(str(new_state)))
                if new_state is not None
                else ("failed" if event.type.endswith("process_killed") else "unknown")
            )
            history.append(
                PluginHealthSample(
                    timestamp=event.meta.timestamp.isoformat(),
                    event_type=event.type,
                    status=status,
                    cause=event.data.get("cause"),
                )
            )
        monitor = self._deps.health_monitor
        if monitor is None:
            return PluginHealthResponse(
                plugin_id=plugin_id,
                status=plugin_health_status(state),
                state=state,
                timestamp=datetime.now(UTC).isoformat(),
                history=history[-PLUGIN_HEALTH_HISTORY_LIMIT:],
            )
        # Prompt 10-01: the HealthMonitor is the health source of truth; the
        # 04-04 lifecycle-event projection stays as the bounded raw history.
        snapshot = monitor.snapshot(plugin_id)
        policy = monitor.policy_for(plugin_id)
        incidents = monitor.history(plugin_id, limit=PLUGIN_HEALTH_HISTORY_LIMIT)
        limits = monitor.limits()
        return PluginHealthResponse(
            plugin_id=plugin_id,
            status=snapshot.status.value,
            state=state,
            timestamp=datetime.now(UTC).isoformat(),
            history=history[-PLUGIN_HEALTH_HISTORY_LIMIT:],
            cause=snapshot.cause,
            consecutive_failures=snapshot.consecutive_failures,
            policy=HealthPolicyModel(
                heartbeat_interval=policy.heartbeat_interval,
                check_interval=policy.check_interval,
                miss_tolerance=policy.miss_tolerance,
                on_degraded=policy.on_degraded.value,
                on_failure=policy.on_failure.value,
                restart_backoff=policy.restart_backoff,
                restart_backoff_max=policy.restart_backoff_max,
                max_consecutive_failures=policy.max_consecutive_failures,
                configured=monitor.policy_is_configured(plugin_id),
            ),
            incidents=[
                HealthIncidentModel(
                    incident_id=incident.incident_id,
                    timestamp=incident.timestamp,
                    plugin_id=incident.plugin_id,
                    kind=incident.kind.value,
                    severity=incident.severity,
                    cause=incident.message,
                    details=dict(incident.details),
                    invocation_id=incident.invocation_id,
                    action=incident.action,
                    result=incident.result,
                    consecutive_failures=incident.consecutive_failures,
                )
                for incident in incidents
            ],
            limits=HealthLimitsModel(
                mode=limits.mode,
                best_effort=limits.best_effort,
                notes=list(limits.notes),
                subprocess_recommended=limits.subprocess_recommended,
            ),
        )

    def health_summary(self) -> Any:
        """HealthMonitor summary for the global health endpoint (10-01).

        ``None`` when the monitor is not wired: the 04-04 report is unchanged.
        """
        monitor = self._deps.health_monitor
        if monitor is None:
            return None
        from orbit.core.api.models import GlobalHealthSummaryModel

        summary = monitor.global_summary()
        limits = summary.get("limits")
        return GlobalHealthSummaryModel(
            plugins_tracked=int(summary.get("plugins_tracked", 0)),
            healthy=int(summary.get("healthy", 0)),
            degraded=int(summary.get("degraded", 0)),
            failed=int(summary.get("failed", 0)),
            incidents_total=int(summary.get("incidents_total", 0)),
            limits=HealthLimitsModel(
                mode=limits.mode,
                best_effort=limits.best_effort,
                notes=list(limits.notes),
                subprocess_recommended=limits.subprocess_recommended,
            )
            if limits is not None
            else HealthLimitsModel(),
        )

    def health_incidents(
        self,
        *,
        plugin_id: str | None = None,
        severity: str | None = None,
        since: str | None = None,
        limit: int = 200,
    ) -> HealthIncidentListResponse:
        """Incidents across plugins for the monitoring page (prompt 10-02).

        Additive read of the 10-01 history: no monitor means an empty page
        (the 04-04 projection stays valid), never a fabricated incident.
        """
        monitor = self._deps.health_monitor
        if monitor is None:
            return HealthIncidentListResponse()
        bounded = max(1, min(int(limit), MAX_PAGE_LIMIT * 5))
        incidents = monitor.list_incidents(
            plugin_id=plugin_id, severity=severity, since=since, limit=bounded
        )
        total = monitor.count_incidents(plugin_id=plugin_id, severity=severity, since=since)
        limits = monitor.limits()
        return HealthIncidentListResponse(
            items=[_incident_model(incident) for incident in incidents],
            total=int(total),
            limits=_limits_model(limits),
        )

    def health_plugins(self) -> PluginHealthOverviewListResponse:
        """Health of every registered plugin in one read (prompt 10-02).

        One failing plugin never hides the others: its line carries an
        ``error`` (rendered as a precise tooltip, EMPTY-007) instead of being
        dropped.
        """
        monitor = self._deps.health_monitor
        items: list[PluginHealthOverviewModel] = []
        for summary in self._deps.plugin_manager.list_plugins():
            plugin_id = summary.plugin_id
            state = summary.state
            last_transition = summary.state_changed_at
            if monitor is None:
                items.append(
                    PluginHealthOverviewModel(
                        plugin_id=plugin_id,
                        state=state,
                        status=plugin_health_status(state),
                        policy=None,
                        last_transition=last_transition,
                    )
                )
                continue
            try:
                snapshot = monitor.snapshot(plugin_id)
                policy = monitor.policy_for(plugin_id)
                recent = monitor.history(plugin_id, limit=1)
                items.append(
                    PluginHealthOverviewModel(
                        plugin_id=plugin_id,
                        state=state,
                        status=snapshot.status.value,
                        cause=snapshot.cause,
                        consecutive_failures=snapshot.consecutive_failures,
                        restart_attempts=snapshot.restart_attempts,
                        policy=_policy_model(monitor, plugin_id, policy),
                        last_transition=last_transition,
                        last_incident_at=recent[0].timestamp if recent else None,
                    )
                )
            except Exception as error:  # defensive: one plugin never hides the rest
                items.append(
                    PluginHealthOverviewModel(
                        plugin_id=plugin_id,
                        state=state,
                        last_transition=last_transition,
                        error=(
                            f"Health of plugin {plugin_id!r} is unavailable "
                            f"({type(error).__name__})"
                        ),
                    )
                )
        limits = _limits_model(monitor.limits()) if monitor is not None else None
        return PluginHealthOverviewListResponse(items=items, limits=limits)

    # ------------------------------------------------- access requests (05-03) --

    def list_access_requests(
        self,
        *,
        state: str | None = None,
        consumer: str | None = None,
    ) -> AccessRequestListResponse:
        """The access requests (prompt 05-03 task 3, arch. 11 §4): the
        read side of the decision UI (ui 08 §2 tab "Demandes en attente",
        ui 08 §4 — CUI-803/CUI-804 semantics). A read-only projection: no
        decision is taken here.

        Raises:
            OrbitError: ``CAPABILITY_UNAVAILABLE`` when the permission
                truth is not wired in this deployment.
        """
        registry = self._deps.access_request_registry
        if registry is None:
            raise OrbitError(
                "The access-request administration is not wired in this deployment.",
                code=ErrorCode.CAPABILITY_UNAVAILABLE,
            )
        requested_state = AccessRequestState(state) if state is not None else None
        requests = registry.list(consumer=consumer, state=requested_state)
        items = [AccessRequestModel(**_request_model(request)) for request in requests]
        return AccessRequestListResponse(items=items, total=len(items))

    def decide_access_request(
        self, request_id: str, *, granted: bool, dangerous_confirmed: bool = False
    ) -> AccessRequestDecisionResponse:
        """Apply the **human** decision on one access request (prompt
        05-03 task 3, CAP-004/PERM-002, CUI-804): a grant creates an
        ``active`` grant through ``IAuthorizationRegistry.grant`` (naming
        ``granted_by`` and the request reason, arch. 12 §6); a rejection
        leaves the request consultable in state ``rejected``. Both outcomes
        are audited and published (``core.grant.changed`` /
        ``core.access.request.decided``).

        Prompt 06-03: the granting branch enforces the same server-side
        ``dangerous`` confirmation as the spontaneous grant (CUI-604 —
        the decision on a request targeting a dangerous tool carries the
        traced confirmation too, never a UI-only dialogue).

        Raises:
            NotFoundError: The request does not exist.
            ActionRefusedError: The request was already decided (409 — the
                decision is final, CUI-804) or a grant already covers the
                pair (409 — revoke it first).
            OrbitError: ``VALIDATION_FAILED`` (422) when the request
                capability is a dangerous tool without the confirmation;
                ``CAPABILITY_UNAVAILABLE`` when the permission truth is
                not wired in this deployment.
        """
        registry = self._deps.access_request_registry
        if registry is None:
            raise OrbitError(
                "The access-request administration is not wired in this deployment.",
                code=ErrorCode.CAPABILITY_UNAVAILABLE,
            )
        if granted:
            # CUI-604/CONFIRM-002: check the request capability **before**
            # the decision runs — the grant is never created without the
            # traced confirmation (CUI-1701).
            try:
                request = registry.get(request_id)
            except AccessRequestNotFoundError as error:
                raise NotFoundError(str(error)) from error
            try:
                ref = parse_capability_ref(request.capability)
            except CapabilityRefError:
                # A request whose stored capability is not canonical anymore:
                # the decide() path below surfaces its own typed failure.
                pass
            else:
                self._enforce_dangerous_confirmation(ref, confirmed=dangerous_confirmed)
        try:
            decided = registry.decide(request_id, granted=granted, decided_by=LOCAL_PRINCIPAL)
        except AccessRequestNotFoundError as error:
            raise NotFoundError(str(error)) from error
        except (AccessRequestStateError, DuplicateGrantError) as error:
            raise ActionRefusedError(
                str(error), code=ErrorCode.VALIDATION_FAILED, details={"request_id": request_id}
            ) from error
        except Exception as error:  # pragma: no cover - defensive (GLOB-003)
            raise OrbitError(
                f"The access-request decision failed: {error}",
                code=ErrorCode.INTERNAL,
            ) from error
        return AccessRequestDecisionResponse(
            request=AccessRequestModel(**_request_model(decided)),
            grant_id=decided.grant_id,
        )

    # --------------------------------------- permissions page (05-04) ---

    def list_grants(
        self,
        *,
        state: str | None = None,
        consumer: str | None = None,
        provider: str | None = None,
        capability: str | None = None,
    ) -> GrantListResponse:
        """The grants in **every** state (prompt 05-04 task 1, ui 08 §2,
        CUI-801): the read side of the grants tab. A suspended or revoked
        grant is never removed from the projection — the UI renders it
        ``offline``/``cancelled`` with its explanation.

        Raises:
            OrbitError: ``VALIDATION_FAILED`` for an unknown state value,
                ``CAPABILITY_UNAVAILABLE`` when the permission truth is not
                wired in this deployment.
        """
        registry = self._require_authorization_registry()
        try:
            grant_state = GrantState(state) if state is not None else None
        except ValueError as error:
            raise OrbitError(
                f"Unknown grant state {state!r} (active | suspended | revoked).",
                code=ErrorCode.VALIDATION_FAILED,
            ) from error
        grants = registry.list(
            consumer=consumer or None,
            provider=provider or None,
            capability=capability or None,
            state=grant_state,
        )
        items = [GrantModel(**_grant_model(grant)) for grant in grants]
        return GrantListResponse(items=items, total=len(items))

    def create_grant(
        self, body: GrantCreateRequest, *, request_id: str = ""
    ) -> GrantMutationResponse:
        """Apply the **human** grant decision of the modal (prompt 05-04
        task 3, PERM-002, CUI-803/806): the registry creates the ``active``
        grant, names ``granted_by`` (the local principal) and journals the
        change (``grant.created`` + ``core.grant.changed``). The capability
        must be a canonical reference — a malformed one is refused before
        anything is written (DEC-V11 never turns the modal into a grant of
        an invented object).

        Raises:
            ActionRefusedError: A grant already covers the pair (409 —
                revoke it first, arch. 12 §6).
            OrbitError: ``VALIDATION_FAILED`` for a malformed reference or
                consumer, ``CAPABILITY_UNAVAILABLE`` when unwired.
        """
        registry = self._require_authorization_registry()
        consumer = body.consumer.strip()
        if not consumer:
            raise OrbitError(
                "The consumer principal must be a non-blank string.",
                code=ErrorCode.VALIDATION_FAILED,
            )
        try:
            ref = parse_capability_ref(body.capability.strip())
        except CapabilityRefError as error:
            # 15-10: `config:write:<plugin-id>` is a service object of the same
            # registry (a human decision, default deny), not a capability.
            target = parse_config_write_object(body.capability.strip())
            if target is None:
                raise OrbitError(
                    f"Malformed capability reference {body.capability!r}: {error}",
                    code=ErrorCode.VALIDATION_FAILED,
                ) from error
            try:
                grant = registry.grant_service(
                    consumer=consumer,
                    object=body.capability.strip(),
                    provider=target,
                    granted_by=LOCAL_PRINCIPAL,
                    reason=body.reason.strip(),
                    scope=dict(body.scope),
                )
            except DuplicateGrantError as duplicate:
                raise ActionRefusedError(
                    str(duplicate),
                    code=ErrorCode.VALIDATION_FAILED,
                    details={"consumer": consumer, "capability": body.capability},
                ) from duplicate
            logger.info(
                "Service grant %s created through the admin API (request %s)",
                grant.grant_id,
                request_id or "-",
            )
            return GrantMutationResponse(grant=GrantModel(**_grant_model(grant)))
        # CUI-604/CONFIRM-002 (prompt 06-03): the reinforced confirmation of
        # a dangerous tool is enforced **server-side** and journalised —
        # the UI dialogue is never the protection (CUI-1701).
        self._enforce_dangerous_confirmation(
            ref, confirmed=body.dangerous_confirmed, request_id=request_id
        )
        try:
            grant = registry.grant(
                GrantRequest(
                    consumer=consumer,
                    capability=ref,
                    granted_by=LOCAL_PRINCIPAL,
                    reason=body.reason.strip(),
                    scope=dict(body.scope),
                )
            )
        except DuplicateGrantError as error:
            raise ActionRefusedError(
                str(error),
                code=ErrorCode.VALIDATION_FAILED,
                details={"consumer": consumer, "capability": body.capability},
            ) from error
        except PermissionLayerError as error:
            raise OrbitError(
                f"The grant creation failed: {error}", code=ErrorCode.INTERNAL
            ) from error
        logger.info(
            "Grant %s created through the admin API (request %s)",
            grant.grant_id,
            request_id or "-",
        )
        return GrantMutationResponse(grant=GrantModel(**_grant_model(grant)))

    def revoke_grant(self, grant_id: str, *, request_id: str = "") -> GrantMutationResponse:
        """Revoke one grant — immediate (prompt 05-04 task 2, PERM-005,
        CUI-802): the next invocation is denied because every check re-reads
        the grants (no cache). The revocation is journalised Core-side
        (``grant.revoked`` + ``core.grant.changed``), never applied by the UI
        (CUI-806/CUI-1701).

        Raises:
            NotFoundError: The grant does not exist (404).
            ActionRefusedError: The grant is already revoked (409).
            OrbitError: ``CAPABILITY_UNAVAILABLE`` when unwired.
        """
        registry = self._require_authorization_registry()
        try:
            grant = registry.revoke(grant_id)
        except GrantNotFoundError as error:
            raise NotFoundError(str(error)) from error
        except GrantStateError as error:
            raise ActionRefusedError(
                str(error), code=ErrorCode.VALIDATION_FAILED, details={"grant_id": grant_id}
            ) from error
        except PermissionLayerError as error:
            raise OrbitError(
                f"The grant revocation failed: {error}", code=ErrorCode.INTERNAL
            ) from error
        logger.info(
            "Grant %s revoked through the admin API (request %s)",
            grant_id,
            request_id or "-",
        )
        return GrantMutationResponse(grant=GrantModel(**_grant_model(grant)))

    def list_admin_capabilities(self) -> AdminCapabilityListResponse:
        """The **active** capability inventory (prompt 05-04 task 3, ui 08
        §4 — the modal select; CAP-001: discovery, never authorization).
        The tool ``risk`` marker is filled from the ToolRegistry since
        prompt 06-01 (``safe``/``effectful``/``dangerous``); it stays
        ``None`` for the other kinds and when the tool surface is not
        wired (arch. 14 §2, CUI-604).

        Raises:
            OrbitError: ``CAPABILITY_UNAVAILABLE`` when unwired.
        """
        registry = self._deps.capability_registry
        if registry is None:
            raise OrbitError(
                "The capability inventory is not wired in this deployment.",
                code=ErrorCode.CAPABILITY_UNAVAILABLE,
            )
        tool_manager = self._deps.tool_manager
        items = [
            AdminCapabilityModel(
                ref=str(record.ref),
                kind=record.ref.kind,
                provider_id=record.provider_id,
                name=record.ref.name,
                major=record.ref.major if record.ref.major is not None else 1,
                version=record.version,
                description=record.description,
                status=record.status.value,
                risk=(
                    tool_manager.risk_of(str(record.ref))
                    if tool_manager is not None and record.ref.kind == "tool"
                    else None
                ),
            )
            for record in registry.list()
        ]
        return AdminCapabilityListResponse(items=items, total=len(items))

    def list_tool_recommendations(
        self, *, plugin_id: str | None = None
    ) -> ToolRecommendationsResponse:
        """The manifest ``recommends.tools`` projected as activation
        suggestions (prompt 06-01 task 5, arch. 14 §4, CUI-506).

        Reads every registered plugin's manifest (optional ``plugin_id``
        filter) and, for each recommendation, states whether the tool is
        currently registered and the plugin's fresh authorization state.
        A suggestion **creates no right** (PERM-002, ARCH-004): the
        effective activation is the human decision taken through the
        grants endpoints of prompt 05-04 — this projection never calls the
        AuthorizationRegistry.

        Raises:
            OrbitError: ``CAPABILITY_UNAVAILABLE`` when the tool surface is
                not wired in this deployment.
        """
        tool_manager = self._deps.tool_manager
        if tool_manager is None:
            raise OrbitError(
                "The tool system is not wired in this deployment.",
                code=ErrorCode.CAPABILITY_UNAVAILABLE,
            )
        manager = self._deps.plugin_manager
        items: list[ToolRecommendationGroupModel] = []
        for summary in manager.list_plugins():
            if plugin_id is not None and summary.plugin_id != plugin_id:
                continue
            metadata = manager.manifest_metadata(summary.plugin_id)
            recommended = list(metadata.recommended_tools) if metadata is not None else []
            if not recommended:
                continue
            items.append(
                ToolRecommendationGroupModel(
                    plugin_id=summary.plugin_id,
                    plugin_name=summary.name or summary.plugin_id,
                    state=summary.state.value,
                    tools=[
                        ToolRecommendationModel(**row)
                        for row in tool_manager.describe_recommendations(
                            summary.plugin_id, recommended
                        )
                    ],
                )
            )
        return ToolRecommendationsResponse(items=items, total=len(items))

    # ------------------------------------------------------ tools (06-03) ---
    #
    # Administration surface consumed by the /tools page (prompt 06-03,
    # arch. 14 §2/§4/§5, ui 06 CUI-601..604): the catalogue with the
    # tool-specific contract fields, the detail with the « Accès par
    # consommateur » union (CUI-603), and the **server-side** dangerous
    # confirmation guard (CUI-604/CONFIRM-002 — the refusal is Core-side
    # and journalised, whatever the client did, CUI-1701). Read-only
    # consumption of the ToolRegistry/ToolManager (06-01): every write
    # still goes through the grants endpoints of prompt 05-04.

    #: The audit action of a refused dangerous grant (CUI-604 guard).
    #: ``AuditLog.append`` accepts a plain action string by design (05-01,
    #: ``action: str | AuditAction``), so the administration journals its
    #: own refusal through the append-only API without touching the
    #: permission-layer surface.
    DANGEROUS_GRANT_REFUSED_ACTION: Final[str] = "grant.refused"

    def list_tools(
        self,
        *,
        provider: str | None = None,
        risk: str | None = None,
        status: str | None = None,
        query: str | None = None,
    ) -> ToolCatalogResponse:
        """The tools catalogue with the tool-specific contract fields
        (prompt 06-03 task 1, ui 06 §2 — CUI-601/602).

        One row per major version over the active CapabilityRegistry
        (kind ``tool``), projected with the risk marker, the forced-audit
        flag, the default timeout and the CUI-602 availability (a tool
        whose provider is stopping/stopped renders ``withdrawn`` — never
        an active ghost). Discovery only, never an authorization
        (ARCH-004/CUI-104).

        Raises:
            OrbitError: ``VALIDATION_FAILED`` for an unknown risk/status
                value, ``CAPABILITY_UNAVAILABLE`` when the registries are
                not wired in this deployment.
        """
        cap_registry = self._require_capability_registry()
        auth_registry = self._require_authorization_registry()
        req_registry = self._require_access_request_registry()
        if risk is not None and risk not in {"safe", "effectful", "dangerous"}:
            raise OrbitError(
                f"Unknown tool risk {risk!r} (safe | effectful | dangerous).",
                code=ErrorCode.VALIDATION_FAILED,
            )
        if status is not None and status not in {"available", "unavailable", "withdrawn"}:
            raise OrbitError(
                f"Unknown tool status {status!r} (available | unavailable | withdrawn).",
                code=ErrorCode.VALIDATION_FAILED,
            )
        term = (query or "").strip().lower()
        items: list[ToolCatalogItem] = []
        for record in cap_registry.list(kind="tool", provider=provider or None):
            base = self._tool_catalog_item(record, auth_registry, req_registry)
            if risk is not None and (base.risk or "") != risk:
                continue
            if status is not None and base.availability.status != status:
                continue
            ref_text = base.ref.lower()
            if term and term not in ref_text and term not in base.description.lower():
                continue
            items.append(base)
        return ToolCatalogResponse(items=items, total=len(items))

    def get_tool_detail(self, tool_ref: str) -> ToolDetailModel:
        """Detail projection of one tool (ui 06 §3, CUI-603).

        The reference is accepted with or without its ``@major`` segment
        (the CUI-312 route ``/tools/{provider}/{name}`` carries no major):
        the major-less form is resolved against the active inventory —
        CAP-006 guarantees at most one active major per identity, and an
        ambiguous/unknown reference answers ``NOT_FOUND`` (a partial
        reference is never silently normalised into a guess).

        Raises:
            OrbitError: ``VALIDATION_FAILED`` for a malformed reference,
                ``NOT_FOUND`` for an unknown tool, ``CAPABILITY_UNAVAILABLE``
                when the registries are not wired.
        """
        cap_registry = self._require_capability_registry()
        auth_registry = self._require_authorization_registry()
        req_registry = self._require_access_request_registry()
        record = self._resolve_tool_record(cap_registry, tool_ref)
        base = self._tool_catalog_item(record, auth_registry, req_registry)
        consumers = self._tool_consumers(record, auth_registry, req_registry)
        return ToolDetailModel(
            ref=base.ref,
            name=base.name,
            provider=base.provider,
            major=base.major,
            version=base.version,
            description=base.description,
            risk=base.risk,
            audited=base.audited,
            idempotent=base.idempotent,
            timeout_default=base.timeout_default,
            availability=base.availability,
            access=base.access,
            consumers=consumers,
            input_schema=dict(record.input_schema),
            output_schema=dict(record.output_schema),
            registered_at=record.registered_at,
            updated_at=record.updated_at,
        )

    def _tool_catalog_item(
        self,
        record: Any,
        auth_registry: AuthorizationRegistry,
        req_registry: AccessRequestRegistry,
    ) -> ToolCatalogItem:
        """One catalogue row: the generic availability/access projection
        plus the tool-specific contract fields of arch. 14 §2."""
        provider_state = self._provider_state(record.provider_id)
        provider_name = self._provider_name(record.provider_id)
        grants = auth_registry.list(capability=str(record.ref))
        active_grants = [grant for grant in grants if grant.state == GrantState.ACTIVE]
        requests = req_registry.list(capability=str(record.ref), state=AccessRequestState.PENDING)
        risk: str | None = None
        audited = False
        timeout_default = 10.0
        tool_registry = self._deps.tool_registry
        tool = tool_registry.get_optional(record.ref) if tool_registry is not None else None
        if tool is not None:
            risk = tool.risk.value
            audited = tool.audited
            timeout_default = tool.timeout_default
        elif self._deps.tool_manager is not None:
            # Degraded deployment (no ToolRegistry wired): at least keep the
            # risk marker honest through the 06-01 consultation surface.
            risk = self._deps.tool_manager.risk_of(str(record.ref))
        return ToolCatalogItem(
            ref=str(record.ref),
            name=record.ref.name,
            provider=ToolProviderModel(
                plugin_id=record.provider_id,
                plugin_name=provider_name,
                plugin_state=provider_state,
                is_core=record.provider_id == "core",
            ),
            major=record.ref.major if record.ref.major is not None else 1,
            version=record.version,
            description=record.description,
            risk=risk,
            audited=audited,
            idempotent=record.idempotent,
            timeout_default=timeout_default,
            availability=self._tool_availability(record, provider_state),
            access=CapabilityAccessModel(
                grants_active=len(active_grants),
                requests_pending=len(requests),
            ),
        )

    def _tool_availability(self, record: Any, provider_state: str) -> CapabilityAvailabilityModel:
        """CUI-602 semantics: a tool of a stopping/stopped provider stays
        listed as ``withdrawn`` while its deactivation is in progress and
        is never rendered active by error — the record then leaves the
        active inventory (LC-006) and disappears from the catalogue."""
        stopping = record.status is CapabilityStatus.STOPPING or provider_state in {
            "stopping",
            "pausing",
            "unloading",
        }
        if stopping:
            return CapabilityAvailabilityModel(
                status="withdrawn",
                label="Withdrawn — provider stopping",
                reason="Provider stopped",
                updated_at=record.updated_at,
                provider_state=provider_state,
            )
        if provider_state in {"uninstalled_data", "absent"}:
            return CapabilityAvailabilityModel(
                status="withdrawn",
                label="Withdrawn — provider uninstalled",
                reason="Provider uninstalled",
                updated_at=record.updated_at,
                provider_state=provider_state,
            )
        if provider_state != "active":
            # Durable non-active provider (installed/disabled/failed…): the
            # withdrawal normally already removed the record; if one is
            # still observed it is rendered withdrawn, never available.
            return CapabilityAvailabilityModel(
                status="withdrawn",
                label=f"Withdrawn — provider {provider_state}",
                reason="Provider stopped",
                updated_at=record.updated_at,
                provider_state=provider_state,
            )
        if record.status is CapabilityStatus.PAUSED:
            return CapabilityAvailabilityModel(
                status="unavailable",
                label="Unavailable — provider paused",
                reason="The provider plugin is paused.",
                updated_at=record.updated_at,
                provider_state=provider_state,
            )
        if record.status is CapabilityStatus.AVAILABLE:
            return CapabilityAvailabilityModel(
                status="available",
                label="Available",
                reason=None,
                updated_at=record.updated_at,
                provider_state=provider_state,
            )
        return CapabilityAvailabilityModel(
            status="unavailable",
            label=f"Unavailable — {record.status.value}",
            reason=f"The tool status is {record.status.value}.",
            updated_at=record.updated_at,
            provider_state=provider_state,
        )

    def _resolve_tool_record(self, cap_registry: CapabilityRegistry, raw: str) -> Any:
        """Resolve one tool record from a canonical or major-less reference
        (the CUI-312 route ``/tools/{provider}/{name}`` carries no major).

        A major-less :class:`CapabilityRef` is **never constructed**: the
        major is part of the identity (arch. 11 §2) and the validating
        constructor rejects ``major=None``. The major-less form is
        resolved directly against the active inventory — CAP-006
        guarantees at most one active major per identity, so an ambiguous
        or unknown reference answers ``NOT_FOUND`` (never a guess)."""
        stripped = raw.strip()
        try:
            ref = parse_capability_ref(stripped)
        except CapabilityRefError as error:
            match = re.fullmatch(r"tool:([a-z][a-z0-9-]*):([a-z0-9][a-z0-9._-]*)", stripped)
            if match is None:
                raise OrbitError(
                    f"Malformed tool reference {raw!r}: expected 'tool:<provider>:<name>' "
                    "or the canonical form 'tool:<provider>:<name>@<major>'.",
                    code=ErrorCode.VALIDATION_FAILED,
                ) from error
            matches = [
                record
                for record in cap_registry.list(kind="tool", provider=match.group(1))
                if record.ref.name == match.group(2)
            ]
            if len(matches) != 1:
                raise NotFoundError(
                    f"Unknown tool {stripped!r}: no active tool matches this reference."
                ) from error
            return matches[0]
        if ref.kind != "tool":
            raise OrbitError(
                f"The reference {stripped!r} is not a tool reference.",
                code=ErrorCode.VALIDATION_FAILED,
            )
        try:
            return cap_registry.get(ref)
        except Exception as error:
            raise NotFoundError(
                f"Unknown tool {stripped!r}: it is not registered (never exposed or withdrawn)."
            ) from error

    def _tool_consumers(
        self,
        record: Any,
        auth_registry: AuthorizationRegistry,
        req_registry: AccessRequestRegistry,
    ) -> list[ToolConsumerModel]:
        """The « Accès par consommateur » union (CUI-603): grants (any
        state), access requests, audited invokers, and the known **active
        plugin consumers** (every active plugin is a legitimate grant
        candidate — ``mcp-client:*`` principals appear as soon as they
        exist through grants/requests/audit, without special-casing)."""
        grants = auth_registry.list(capability=str(record.ref))
        requests = req_registry.list(capability=str(record.ref))
        rows: dict[str, ToolConsumerModel] = {}
        last_usage = self._last_usage_by_consumer(str(record.ref))

        for grant in grants:
            if grant.state == GrantState.ACTIVE:
                rows[grant.consumer] = ToolConsumerModel(
                    consumer=grant.consumer,
                    state="granted",
                    grant_id=grant.grant_id,
                    granted_at=grant.granted_at,
                    granted_by=grant.granted_by,
                    last_invocation=last_usage.get(grant.consumer),
                )
            elif grant.consumer not in rows:
                rows[grant.consumer] = ToolConsumerModel(
                    consumer=grant.consumer,
                    state="not_authorized",
                    grant_id=grant.grant_id,
                    last_invocation=last_usage.get(grant.consumer),
                )

        for request in requests:
            stamp = last_usage.get(request.consumer)
            if request.state == AccessRequestState.PENDING:
                rows[request.consumer] = ToolConsumerModel(
                    consumer=request.consumer,
                    state="request_pending",
                    request_id=request.request_id,
                    reason=request.reason,
                    requested_at=request.created_at,
                    last_invocation=stamp,
                )
            elif request.consumer not in rows:
                rows[request.consumer] = ToolConsumerModel(
                    consumer=request.consumer,
                    state="not_authorized",
                    request_id=request.request_id,
                    reason=request.reason,
                    requested_at=request.created_at,
                    last_invocation=stamp,
                )

        # Consumers that used the tool without (or after losing) a grant:
        # their latest audited usage keeps the row honest (CUI-104).
        for consumer, stamp in last_usage.items():
            if consumer not in rows:
                rows[consumer] = ToolConsumerModel(
                    consumer=consumer,
                    state="not_authorized",
                    last_invocation=stamp,
                )

        # The known active plugin consumers (CUI-603 « consommateurs actifs
        # connus »): they complete the grant surface of the section.
        for summary in self._deps.plugin_manager.list_plugins():
            principal = f"plugin:{summary.plugin_id}"
            if summary.state is PluginState.ACTIVE and principal not in rows:
                rows[principal] = ToolConsumerModel(consumer=principal, state="not_authorized")

        order = {"request_pending": 0, "granted": 1, "not_authorized": 2}
        return sorted(rows.values(), key=lambda row: (order.get(row.state, 9), row.consumer))

    def _last_usage_by_consumer(self, ref: str) -> dict[str, ToolInvocationStampModel]:
        """Latest audited usage per consumer for one tool (read-only
        AuditLog projection — the entries are never copied anywhere)."""
        audit = self._deps.audit_log
        if audit is None:
            return {}
        stamps: dict[str, ToolInvocationStampModel] = {}
        for entry in audit.query(object=ref, limit=400):
            if entry.action not in {
                AuditAction.ACCESS_GRANTED.value,
                AuditAction.ACCESS_DENIED.value,
                AuditAction.TOOL_INVOKED.value,
            }:
                continue
            current = stamps.get(entry.principal)
            if current is None or entry.ts >= current.ts:
                stamps[entry.principal] = ToolInvocationStampModel(
                    ts=entry.ts,
                    result=entry.result,
                    invocation_id=entry.invocation_id,
                    action=entry.action,
                )
        return stamps

    def _enforce_dangerous_confirmation(
        self, ref: CapabilityRef, *, confirmed: bool, request_id: str = ""
    ) -> None:
        """CUI-604/CONFIRM-002, **server-side** (prompt 06-03 §12): refuse
        the creation/revision of a grant on a ``dangerous`` tool without
        the explicit confirmation flag, and journalise the refusal in the
        append-only audit journal.

        The guard deliberately lives in the administration API — not in
        the ToolManager (06-01, consumption only) — and the refusal is
        audited, so a bypassed or manipulated UI leaves a trace
        (CUI-1701: the Core refuses and journals, whatever the client
        did). The confirmation flag itself is the **traced** decision
        marker: the created grant keeps its own ``grant.created`` audit
        entry (PERM-007), and the refusal its ``grant.refused`` one.

        Raises:
            OrbitError: ``VALIDATION_FAILED`` (HTTP 422) when the tool is
                flagged ``dangerous`` and the request does not carry
                ``dangerous_confirmed=true``.
        """
        if confirmed or ref.kind != "tool":
            return
        tool_manager = self._deps.tool_manager
        if tool_manager is None or tool_manager.risk_of(str(ref)) != "dangerous":
            return
        audit = self._deps.audit_log
        if audit is not None:
            audit.append(
                principal=LOCAL_PRINCIPAL,
                object=str(ref),
                action=self.DANGEROUS_GRANT_REFUSED_ACTION,
                result="dangerous_confirmation_required",
                request_id=request_id or None,
                details={
                    "capability": str(ref),
                    "risk": "dangerous",
                    "confirmation_required": True,
                },
            )
        raise OrbitError(
            f"The tool {ref} is marked dangerous: granting it requires the "
            "explicit reinforced confirmation (CUI-604 — invocations are "
            "always audited).",
            code=ErrorCode.VALIDATION_FAILED,
            details={
                "capability": str(ref),
                "risk": "dangerous",
                "dangerous_confirmation_required": True,
            },
        )

    # ------------------------------------------------------------ mcp (08-03) ---
    #
    # Administration surface consumed by the /mcp page (prompt 08-03, ui 10,
    # CUI-1001..1006). The two roles stay **separate** (CUI-1001): the
    # exposure projection reads the CapabilityRegistry (kind ``mcp``) and the
    # consumption projection reads the live session snapshots of 08-02. The
    # UI is never a security frontier (CUI-1701): every write is confirmed
    # client-side **and** journalised here, and no secret value ever crosses
    # this API (CUI-1003).

    def mcp_overview(self) -> McpOverviewResponse:
        """The whole /mcp page in one read (ui 10 §2-§6).

        Raises:
            OrbitError: ``CAPABILITY_UNAVAILABLE`` when the permission truth
                layer is not wired in this deployment.
        """
        cap_registry = self._require_capability_registry()
        auth_registry = self._require_authorization_registry()
        audit = self._require_audit_log()
        entries = audit.query(limit=2000)
        errors = self._mcp_error_rows(entries)
        return McpOverviewResponse(
            gateway_state=(
                self._deps.mcp_gateway.state.value
                if self._deps.mcp_gateway is not None
                else "unavailable"
            ),
            exposure=self._mcp_exposure_rows(cap_registry.list(kind="mcp")),
            servers=self._mcp_server_rows(entries, errors),
            clients=self._mcp_client_rows(auth_registry, entries),
            errors=errors,
        )

    def mcp_exposure_detail(self, plugin_id: str) -> McpExposureDetailModel:
        """Side-panel detail of one exposed interface (ui 10 §3).

        Raises:
            OrbitError: ``NOT_FOUND`` for a provider without MCP entries,
                ``CAPABILITY_UNAVAILABLE`` when unwired.
        """
        cap_registry = self._require_capability_registry()
        auth_registry = self._require_authorization_registry()
        audit = self._require_audit_log()
        records = cap_registry.list(kind="mcp", provider=plugin_id)
        if not records:
            raise OrbitError(
                f"The plugin {plugin_id!r} exposes no MCP interface.",
                code=ErrorCode.NOT_FOUND,
            )
        base = self._mcp_exposure_rows(records)[0]
        grants: dict[str, McpGrantModel] = {}
        for record in records:
            for grant in auth_registry.list(capability=str(record.ref)):
                grants[grant.grant_id] = McpGrantModel(
                    grant_id=grant.grant_id,
                    consumer=grant.consumer,
                    capability=grant.capability,
                    state=grant.state.value,
                    granted_at=grant.granted_at,
                )
        calls = [
            McpCallModel(
                timestamp=entry.ts,
                principal=entry.principal,
                object=entry.object,
                result=entry.result,
            )
            for entry in audit.query(limit=1000)
            if _mcp_entry_belongs_to(entry, plugin_id)
        ][-20:]
        calls.reverse()
        return McpExposureDetailModel(
            plugin_id=base.plugin_id,
            provider=base.provider,
            status=base.status,
            tools=base.tools,
            resources=base.resources,
            prompts=base.prompts,
            entries=[self._mcp_entry_model(record) for record in records],
            grants=sorted(grants.values(), key=lambda grant: (grant.consumer, grant.capability)),
            recent_calls=calls,
        )

    def stop_mcp_session(
        self, plugin_id: str, session_id: str, *, request_id: str = ""
    ) -> McpSessionActionResponse:
        """``POST …/sessions/{plugin}/{session}/stop`` (CUI-1004/CUI-1006).

        The consumer plugin's session is closed (MCP-CONS-002) and the
        action is journalised before the answer.
        """
        consumption = self._require_mcp_consumption()
        snapshot = consumption.session_snapshot(plugin_id, session_id)
        consumption.close(plugin_id, session_id)
        self._journal_mcp_action(
            "mcp.session.stop",
            object=f"mcp:session:{session_id}",
            result="stopped",
            request_id=request_id,
            details={"plugin_id": plugin_id, "server": snapshot.server},
        )
        return McpSessionActionResponse(
            plugin_id=plugin_id,
            session_id=session_id,
            action="stop",
            state="disconnected",
            request_id=request_id,
        )

    def reconnect_mcp_session(
        self, plugin_id: str, session_id: str, *, request_id: str = ""
    ) -> McpSessionActionResponse:
        """``POST …/sessions/{plugin}/{session}/reconnect`` (CUI-1004)."""
        consumption = self._require_mcp_consumption()
        snapshot = consumption.session_snapshot(plugin_id, session_id)
        consumption.reconnect(plugin_id, session_id)
        state = consumption.session_snapshot(plugin_id, session_id).state
        self._journal_mcp_action(
            "mcp.session.reconnect",
            object=f"mcp:session:{session_id}",
            result=state,
            request_id=request_id,
            details={"plugin_id": plugin_id, "server": snapshot.server},
        )
        return McpSessionActionResponse(
            plugin_id=plugin_id,
            session_id=session_id,
            action="reconnect",
            state=state,
            request_id=request_id,
        )

    def revoke_mcp_client(
        self, client_name: str, *, request_id: str = ""
    ) -> McpClientRevokeResponse:
        """``POST …/clients/{name}/revoke`` (OQ-05, CUI-1006).

        v1 has no MCP client token (stdio loopback): revoking a client
        revokes **its grants**, which is the actual authorization, and the
        revocation is journalised by the AuthorizationRegistry itself. The
        client stays consultable in state ``revoked``.

        Raises:
            OrbitError: ``VALIDATION_FAILED`` for a malformed name,
                ``NOT_FOUND`` when the client holds no grant,
                ``CAPABILITY_UNAVAILABLE`` when unwired.
        """
        name = (client_name or "").strip().lower()
        if not _MCP_CLIENT_NAME_RE.fullmatch(name):
            raise OrbitError(
                "An MCP client name must be a lowercase identifier (letters, digits, dashes).",
                code=ErrorCode.VALIDATION_FAILED,
            )
        auth_registry = self._require_authorization_registry()
        audit = self._require_audit_log()
        principal = f"mcp-client:{name}"
        grants = auth_registry.list(consumer=principal)
        if not grants:
            raise OrbitError(
                f"The MCP client {principal!r} holds no grant.",
                code=ErrorCode.NOT_FOUND,
            )
        revoked = 0
        for grant in grants:
            if grant.state is GrantState.ACTIVE:
                auth_registry.revoke(grant.grant_id)
                revoked += 1
        self._journal_mcp_action(
            "mcp.client.revoke",
            object=f"mcp:client:{name}",
            result="revoked",
            request_id=request_id,
            details={"principal": principal, "revoked_grants": revoked},
        )
        client = self._mcp_client_model(principal, auth_registry, audit.query(limit=2000))
        return McpClientRevokeResponse(client=client, revoked_grants=revoked, request_id=request_id)

    def _mcp_exposure_rows(self, records: list[Any]) -> list[McpExposureModel]:
        by_plugin: dict[str, list[Any]] = {}
        for record in records:
            by_plugin.setdefault(record.provider_id, []).append(record)
        rows: list[McpExposureModel] = []
        for plugin_id, items in sorted(by_plugin.items()):
            provider_state = self._provider_state(plugin_id)
            statuses = {item.status for item in items}
            if provider_state == "paused" or CapabilityStatus.PAUSED in statuses:
                status = "paused"
            elif (
                provider_state not in {"active", "degraded"}
                or CapabilityStatus.STOPPING in statuses
            ):
                status = "withdrawn"
            else:
                status = "available"
            counts = {"tool": 0, "resource": 0, "prompt": 0}
            for item in items:
                kind = item.ref.name.split(".", 1)[0]
                if kind in counts:
                    counts[kind] += 1
            rows.append(
                McpExposureModel(
                    plugin_id=plugin_id,
                    provider=McpProviderModel(
                        plugin_id=plugin_id,
                        plugin_name=self._provider_name(plugin_id),
                        plugin_state=provider_state,
                    ),
                    status=status,
                    tools=counts["tool"],
                    resources=counts["resource"],
                    prompts=counts["prompt"],
                )
            )
        return rows

    def _mcp_entry_model(self, record: Any) -> McpEntryModel:
        kind, _, name = record.ref.name.partition(".")
        return McpEntryModel(
            kind=kind,
            name=name or record.ref.name,
            ref=str(record.ref),
            version=record.version,
            description=record.description,
            input_schema=dict(record.input_schema),
            output_schema=dict(record.output_schema),
        )

    def _mcp_server_rows(
        self, audit_entries: list[Any], errors: list[McpErrorModel]
    ) -> list[McpServerModel]:
        consumption = self._deps.mcp_consumption
        if consumption is None:
            return []
        now = datetime.now(UTC)
        rows: list[McpServerModel] = []
        for snapshot in consumption.list_sessions():
            plugin_id = snapshot.plugin_id
            permission = next(
                (
                    grant.capability
                    for grant in self._require_authorization_registry().list(
                        consumer=f"plugin:{plugin_id}"
                    )
                    if grant.state is GrantState.ACTIVE
                    and grant.capability.startswith("mcp:consume:")
                ),
                None,
            )
            env_updated_at = next(
                (
                    entry.ts
                    for entry in reversed(audit_entries)
                    if entry.details.get("session_id") == snapshot.session_id
                    and entry.details.get("event") == "secret_transmission"
                ),
                None,
            )
            errors_24h = sum(
                1
                for error in errors
                if error.session_id == snapshot.session_id
                and _within_hours(error.timestamp, now, 24)
            )
            rows.append(
                McpServerModel(
                    plugin_id=plugin_id,
                    plugin_name=self._provider_name(plugin_id),
                    plugin_state=self._provider_state(plugin_id),
                    session_id=snapshot.session_id,
                    server=snapshot.server,
                    transport=snapshot.transport,
                    command=list(snapshot.command),
                    env_keys=list(snapshot.env_keys),
                    env_updated_at=env_updated_at,
                    state=snapshot.state,
                    attempts=snapshot.attempts,
                    max_attempts=snapshot.max_attempts,
                    pid=snapshot.pid,
                    uptime_seconds=snapshot.uptime_seconds,
                    tools=list(snapshot.tools) if snapshot.tools is not None else None,
                    last_error=snapshot.last_error,
                    permission=permission,
                    errors_24h=errors_24h,
                )
            )
        return rows

    def _mcp_client_rows(
        self, auth_registry: AuthorizationRegistry, audit_entries: list[Any]
    ) -> list[McpClientModel]:
        principals = {
            grant.consumer
            for grant in auth_registry.list()
            if grant.consumer.startswith("mcp-client:")
        }
        principals.update(
            entry.principal for entry in audit_entries if entry.principal.startswith("mcp-client:")
        )
        return [
            self._mcp_client_model(principal, auth_registry, audit_entries)
            for principal in sorted(principals)
        ]

    def _mcp_client_model(
        self, principal: str, auth_registry: AuthorizationRegistry, audit_entries: list[Any]
    ) -> McpClientModel:
        grants = auth_registry.list(consumer=principal)
        active = [grant for grant in grants if grant.state is GrantState.ACTIVE]
        if active:
            state = "active"
        elif grants and all(grant.state is GrantState.REVOKED for grant in grants):
            state = "revoked"
        else:
            state = "inactive"
        last_used = next(
            (entry.ts for entry in reversed(audit_entries) if entry.principal == principal),
            None,
        )
        name = principal.split(":", 1)[1]
        return McpClientModel(
            name=name,
            principal=principal,
            transport="stdio",
            # OQ-05: no per-client token exists in v1; only the mask would
            # ever cross this API, never a value.
            token=McpClientTokenModel(present=False, masked=None, revocable=bool(grants)),
            grants_active=len(active),
            grants_total=len(grants),
            last_used=last_used,
            state=state,
        )

    def _mcp_error_rows(self, audit_entries: list[Any]) -> list[McpErrorModel]:
        rows: list[McpErrorModel] = []
        for entry in audit_entries:
            details = entry.details
            is_mcp = str(entry.action) in {
                AuditAction.MCP_CONNECTION.value,
                AuditAction.ACCESS_DENIED.value,
            } and (
                entry.object.startswith("mcp:") or "session_id" in details or "server" in details
            )
            if not is_mcp:
                continue
            code = _mcp_orbit_code(entry)
            if code is None:
                continue
            plugin_id = details.get("plugin_id")
            if not isinstance(plugin_id, str) and entry.principal.startswith("plugin:"):
                plugin_id = entry.principal.split(":", 1)[1]
            server = details.get("server")
            session_id = details.get("session_id")
            mcp_error = details.get("error") or details.get("mcp_error")
            rows.append(
                McpErrorModel(
                    timestamp=entry.ts,
                    principal=entry.principal,
                    plugin_id=plugin_id if isinstance(plugin_id, str) else None,
                    server=server if isinstance(server, str) else None,
                    session_id=session_id if isinstance(session_id, str) else None,
                    mcp_error=str(mcp_error) if mcp_error else None,
                    orbit_code=code,
                    result=entry.result,
                    message=f"{entry.object} — {entry.result}",
                )
            )
        rows.reverse()
        return rows

    def _require_mcp_consumption(self) -> McpConsumptionManager:
        consumption = self._deps.mcp_consumption
        if consumption is None:
            raise OrbitError(
                "The external MCP consumption is not wired in this deployment.",
                code=ErrorCode.CAPABILITY_UNAVAILABLE,
            )
        return consumption

    def _require_audit_log(self) -> AuditLog:
        audit = self._deps.audit_log
        if audit is None:
            raise OrbitError(
                "The audit journal is not wired in this deployment.",
                code=ErrorCode.CAPABILITY_UNAVAILABLE,
            )
        return audit

    def _journal_mcp_action(
        self,
        action: str,
        *,
        object: str,
        result: str,
        request_id: str,
        details: dict[str, Any],
    ) -> None:
        self._require_audit_log().append(
            principal="user",
            object=object,
            action=action,
            result=result,
            request_id=request_id or None,
            details=details,
        )

    def check_permission(self, *, consumer: str, capability: str) -> PermissionCheckResponse:
        """The no-cache consultation of the PermissionManager (prompt 05-04,
        CUI-317/CUI-318 — UI-EVOL-03): the UI masks an unsatisfied view
        permission, the Core revalidates at every navigation. A consultation
        is **never** audited (prompt 05-02: ``evaluate``, not ``check``).

        Raises:
            OrbitError: ``CAPABILITY_UNAVAILABLE`` when unwired.
        """
        manager = self._deps.permission_manager
        if manager is None:
            raise OrbitError(
                "The permission evaluation is not wired in this deployment.",
                code=ErrorCode.CAPABILITY_UNAVAILABLE,
            )
        decision = manager.evaluate(consumer, capability)
        return PermissionCheckResponse(
            allowed=decision.allowed,
            cause=decision.cause.value,
            reason=decision.reason,
            consumer=decision.consumer,
            capability=decision.capability,
        )

    def query_audit(
        self,
        *,
        action: str | None = None,
        principal: str | None = None,
        limit: int = 500,
    ) -> AuditListResponse:
        """The authorization-domain entries of the AuditLog (prompt 05-04
        task 5, ui 08 §5 — CUI-805/PERM-007): a **read-only** projection,
        filtered on the permission domain only; an out-of-domain or unknown
        action is refused, never silently returned.

        Raises:
            OrbitError: ``VALIDATION_FAILED`` for an out-of-domain action,
                ``CAPABILITY_UNAVAILABLE`` when unwired.
        """
        audit = self._deps.audit_log
        if audit is None:
            raise OrbitError(
                "The audit journal is not wired in this deployment.",
                code=ErrorCode.CAPABILITY_UNAVAILABLE,
            )
        requested = action or None
        if requested is not None and requested not in AUDIT_DOMAIN_ACTIONS:
            raise OrbitError(
                f"The action {requested!r} is outside the authorization domain.",
                code=ErrorCode.VALIDATION_FAILED,
            )
        entries = audit.query(principal=principal or None, action=requested, limit=limit)
        items = [
            AuditEntryModel(
                entry_id=entry.entry_id,
                ts=entry.ts,
                principal=entry.principal,
                object=entry.object,
                action=entry.action,
                result=entry.result,
                request_id=entry.request_id,
                invocation_id=entry.invocation_id,
                details=dict(entry.details),
            )
            for entry in entries
        ]
        return AuditListResponse(items=items, total=len(items))

    # ---------------------------------------------------------------- logs ---

    def list_logs(
        self,
        *,
        level: list[str] | tuple[str, ...] | None = None,
        source: list[str] | tuple[str, ...] | None = None,
        q: str | None = None,
        since: str | None = None,
        until: str | None = None,
        limit: int | None = None,
        order: str = "desc",
    ) -> LogListResponse:
        """Read-only projection of the structured JSONL logs (ui 12).

        Reads `<orbit-home>/logs/orbit.log*` (active + rotated). Source identity is
        derived from the logger namespace (CUI-1202), never from plugin fields.
        Invalid JSON lines are ignored. Secrets are already masked at write time by
        the LoggingSystem (SEC-004); this endpoint does not expose file paths.
        """
        requested_levels = {_normalize_log_level(v) for v in (level or ()) if v}
        requested_sources = {v.strip().lower() for v in (source or ()) if v and v.strip()}
        query = (q or "").strip().lower()
        since_dt = _parse_iso8601(since) if since else None
        until_dt = _parse_iso8601(until) if until else None
        limit_value = _clamp_log_limit(limit)

        entries: list[LogEntryModel] = []
        for record in self._read_log_records():
            entry = _log_entry_from_record(record)
            if entry is None:
                continue
            if requested_levels and entry.level not in requested_levels:
                continue
            source_name = (
                entry.plugin_id if entry.source == "plugins" and entry.plugin_id else "core"
            )
            source_selected = (
                source_name.lower() in requested_sources
                or entry.source.lower() in requested_sources
            )
            if requested_sources and not source_selected:
                continue
            if since_dt or until_dt:
                ts = _parse_iso8601(entry.ts)
                if ts is None:
                    continue
                if since_dt and ts < since_dt:
                    continue
                if until_dt and ts > until_dt:
                    continue
            if query and not _log_entry_matches(entry, query):
                continue
            entries.append(entry)

        # default anti-chronological (CUI-1201). 'asc' supports follow polling.
        entries.sort(key=lambda entry: (entry.ts, entry.id), reverse=(order != "asc"))
        total = len(entries)
        truncated = total > limit_value
        items = entries[:limit_value]
        return LogListResponse(
            items=items,
            total=total,
            truncated=truncated,
            sources=self.list_log_sources().sources,
            retention_days=self._log_retention_days,
        )

    def list_log_sources(self) -> LogSourcesResponse:
        """Known sources for the filter: `core` + registered plugin ids."""
        plugin_ids = sorted({item.plugin_id for item in self._deps.plugin_manager.list_plugins()})
        # also include plugin ids seen in logs (uninstalled/failed may still have logs)
        for record in self._read_log_records(limit_files=2):
            logger_name = str(record.get("logger") or "")
            plugin_id = _plugin_id_from_logger(logger_name)
            if plugin_id and plugin_id not in plugin_ids:
                plugin_ids.append(plugin_id)
        plugin_ids = sorted(set(plugin_ids))
        return LogSourcesResponse(sources=["core", *plugin_ids], plugins=plugin_ids)

    def _logs_dir(self) -> Path:
        return self._home / "logs"

    def _read_log_records(self, *, limit_files: int | None = None) -> list[dict[str, Any]]:
        """Read JSONL records from orbit.log and its rotations.

        Tolerant: invalid JSON lines are ignored. Never raises for a missing
        logs dir (empty state).
        """
        logs_dir = self._home / "logs"
        if not logs_dir.is_dir():
            return []
        files = sorted(logs_dir.glob("orbit.log*"), key=_log_file_sort_key)
        if limit_files is not None:
            files = files[:limit_files]
        records: list[dict[str, Any]] = []
        for path in files:
            try:
                with path.open("r", encoding="utf-8", errors="replace") as handle:
                    for line_no, line in enumerate(handle, start=1):
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            payload = json.loads(line)
                        except Exception:
                            continue
                        if not isinstance(payload, dict):
                            continue
                        payload.setdefault("_file", path.name)
                        payload.setdefault("_line", line_no)
                        records.append(payload)
            except OSError:
                continue
        return records

    def _require_authorization_registry(self) -> AuthorizationRegistry:
        """The authorization truth or the explicit unwired answer."""
        registry = self._deps.authorization_registry
        if registry is None:
            raise OrbitError(
                "The grant administration is not wired in this deployment.",
                code=ErrorCode.CAPABILITY_UNAVAILABLE,
            )
        return registry

    def _require_api_key_store(self) -> ApiKeyStore:
        """The named key store or the explicit unwired answer (prompt 07-02)."""
        store = self._api_key_store
        if store is None:
            raise OrbitError(
                "The api key administration is not wired in this deployment.",
                code=ErrorCode.CAPABILITY_UNAVAILABLE,
            )
        return store

    # ------------------------------------------------ notifications (09-01) ---

    def list_notifications(
        self,
        *,
        category: str | None = None,
        level: str | None = None,
        priority: str | None = None,
        source: str | None = None,
        request_state: str | None = None,
        read: bool | None = None,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> NotificationListResponse:
        """Filtered, paginated history (CUI-1305) + the live counters."""
        center = self._require_notification_center()
        try:
            items, next_cursor = center.list(
                category=NotificationCategory(category) if category else None,
                level=NotificationLevel(level) if level else None,
                priority=NotificationPriority(priority) if priority else None,
                source=source,
                request_state=NotificationRequestState(request_state) if request_state else None,
                read=read,
                limit=limit or DEFAULT_PAGE_LIMIT,
                cursor=cursor,
            )
        except ValueError as error:
            raise OrbitError(str(error), code=ErrorCode.VALIDATION_FAILED) from error
        return NotificationListResponse(
            items=[_notification_model(item) for item in items],
            next_cursor=next_cursor,
            unread_count=center.unread_count(),
            pending_critical_requests=center.pending_critical_requests(),
        )

    def get_notification(self, notification_id: str) -> NotificationModel:
        """One notification of the centre.

        Raises:
            NotFoundError: Unknown identifier.
        """
        center = self._require_notification_center()
        try:
            return _notification_model(center.get(notification_id))
        except NotificationNotFoundError as error:
            raise NotFoundError(str(error)) from error

    def mark_notification_read(self, notification_id: str) -> NotificationReadResponse:
        """Mark one notification read and publish ``core.notification.read``.

        Raises:
            NotFoundError: Unknown identifier.
        """
        center = self._require_notification_center()
        try:
            notification = center.mark_read(notification_id)
        except NotificationNotFoundError as error:
            raise NotFoundError(str(error)) from error
        return NotificationReadResponse(
            notification=_notification_model(notification),
            unread_count=center.unread_count(),
        )

    def mark_all_notifications_read(self) -> NotificationBulkReadResponse:
        """Mark every unread notification read (global action, CUI-1303)."""
        center = self._require_notification_center()
        marked = center.mark_all_read()
        return NotificationBulkReadResponse(marked=marked, unread_count=center.unread_count())

    def notification_counters(self) -> NotificationCountersResponse:
        """The bell badge and the pending-critical danger badge (CUI-1303)."""
        center = self._require_notification_center()
        return NotificationCountersResponse(
            unread_count=center.unread_count(),
            pending_critical_requests=center.pending_critical_requests(),
        )

    # ------------------------------------------------- action requests (09-02) ---

    def list_action_requests(
        self,
        *,
        state: str | None = None,
        source: str | None = None,
        limit: int = 50,
    ) -> ActionRequestListResponse:
        """Requests filtered by state/source, newest first (CUI-1311)."""
        manager = self._require_action_requests()
        try:
            parsed_state = NotificationRequestState(state) if state else None
        except ValueError as error:
            raise OrbitError(str(error), code=ErrorCode.VALIDATION_FAILED) from error
        records = manager.list(state=parsed_state, source=source, limit=limit)
        return ActionRequestListResponse(
            items=[_action_request_model(record) for record in records]
        )

    def get_action_request(self, request_id: str) -> ActionRequestModel:
        """Detail of one request: lifecycle, decision history and target.

        The target is resolved against the live registry; an invalid target is
        reported (``target_valid=False``) and never followed (CUI-1317).
        """
        manager = self._require_action_requests()
        try:
            record = manager.get(request_id)
        except ActionRequestNotFoundError as error:
            raise NotFoundError(str(error)) from error
        target = None
        if record.target_valid:
            try:
                target = manager.resolve_target(request_id).as_dict()
            except ActionRequestTargetError:
                target = None
        notification = None
        center = self._deps.notification_center
        if center is not None:
            try:
                notification = _notification_model(center.get(request_id))
            except NotificationNotFoundError:
                notification = None
        return _action_request_model(record, notification=notification, target=target)

    def respond_action_request(
        self,
        request_id: str,
        *,
        action_id: str,
        decision: str = "accepted",
        answered_by: str = "user",
    ) -> ActionRequestResponse:
        """Record the single human answer (accept/reject, idempotent CUI-1309).

        The Core never executes the action (CUI-1308): it relays the response
        to the emitter plugin and the decision is audited (PERM-007).
        """
        manager = self._require_action_requests()
        if decision not in ("accepted", "rejected"):
            raise OrbitError(
                f"Unknown decision {decision!r}: accepted or rejected expected",
                code=ErrorCode.VALIDATION_FAILED,
            )
        try:
            resolution = manager.respond(
                request_id,
                action_id=action_id,
                accepted=decision == "accepted",
                answered_by=answered_by,
            )
        except ActionRequestNotFoundError as error:
            raise NotFoundError(str(error)) from error
        except ActionRequestValidationError as error:
            raise OrbitError(str(error), code=ErrorCode.VALIDATION_FAILED) from error
        except ActionRequestStateError as error:
            raise OrbitError(str(error), code=ErrorCode.VALIDATION_FAILED) from error
        return ActionRequestResponse(
            request=_action_request_model(resolution.request),
            changed=resolution.changed,
            relayed=resolution.relayed,
        )

    def cancel_action_request(self, request_id: str, *, plugin_id: str) -> ActionRequestResponse:
        """Cancel a pending request on behalf of its emitter only (CUI-1310).

        Exposed for the SDK host path and the administration tests: a human
        never cancels a request, and a foreign plugin is refused.
        """
        manager = self._require_action_requests()
        try:
            resolution = manager.cancel(request_id, plugin_id=plugin_id)
        except ActionRequestNotFoundError as error:
            raise NotFoundError(str(error)) from error
        except ActionRequestForbiddenError as error:
            raise OrbitError(str(error), code=ErrorCode.PERMISSION_DENIED) from error
        except ActionRequestStateError as error:
            raise OrbitError(str(error), code=ErrorCode.VALIDATION_FAILED) from error
        return ActionRequestResponse(
            request=_action_request_model(resolution.request),
            changed=resolution.changed,
            relayed=resolution.relayed,
        )

    def _require_action_requests(self) -> ActionRequestManager:
        """The action-request manager or the explicit unwired answer (09-02)."""
        manager = self._deps.action_request_manager
        if manager is None:
            raise OrbitError(
                "The action-request administration is not wired in this deployment.",
                code=ErrorCode.CAPABILITY_UNAVAILABLE,
            )
        return manager

    def _require_notification_center(self) -> NotificationCenter:
        """The NotificationCenter or the explicit unwired answer (09-01)."""
        center = self._deps.notification_center
        if center is None:
            raise OrbitError(
                "The notification administration is not wired in this deployment.",
                code=ErrorCode.CAPABILITY_UNAVAILABLE,
            )
        return center

    # ------------------------------------------------ capabilities (04-09) ---

    def list_capabilities(
        self,
        *,
        kind: str | None = None,
        provider: str | None = None,
        query: str | None = None,
    ) -> AdminCapabilityCatalogResponse:
        """Catalogue projection of the CapabilityRegistry (prompt 04-09,
        arch. 11 §1, ui 07 CUI-701..706).

        Read-only: no registration, no decision, no grant change. Discovery
        is not authorization (ARCH-004). One row per major version (CUI-705)
        comes naturally from the registry identity (ref includes ``@major``).

        Raises:
            OrbitError: ``CAPABILITY_UNAVAILABLE`` when registries are not
                wired, ``VALIDATION_FAILED`` for an unknown kind.
        """
        cap_registry = self._require_capability_registry()
        auth_registry = self._require_authorization_registry()
        req_registry = self._require_access_request_registry()
        if kind is not None and kind not in {"api", "tool", "mcp", "generic", "event"}:
            raise OrbitError(
                f"Unknown capability kind {kind!r}.",
                code=ErrorCode.VALIDATION_FAILED,
            )
        records = cap_registry.list(kind=kind, provider=provider)
        term = (query or "").strip().lower()
        items: list[AdminCapabilityCatalogItem] = []
        for record in records:
            ref_text = str(record.ref).lower()
            if term and term not in ref_text and term not in record.description.lower():
                continue
            items.append(self._capability_catalog_item(record, auth_registry, req_registry))
        return AdminCapabilityCatalogResponse(items=items, total=len(items))

    def get_capability_detail(self, capability_ref: str) -> CapabilityDetailModel:
        """Detail projection of one capability (ui 07 §3, CUI-703/704).

        Raises:
            OrbitError: ``VALIDATION_FAILED`` for a malformed ref,
                ``NOT_FOUND`` for an unknown capability, ``CAPABILITY_UNAVAILABLE``
                when registries are not wired.
        """
        cap_registry = self._require_capability_registry()
        auth_registry = self._require_authorization_registry()
        req_registry = self._require_access_request_registry()
        try:
            ref = parse_capability_ref(capability_ref.strip())
        except CapabilityRefError as error:
            raise OrbitError(
                f"Malformed capability reference {capability_ref!r}: {error}",
                code=ErrorCode.VALIDATION_FAILED,
            ) from error
        try:
            record = cap_registry.get(ref)
        except Exception as error:
            raise NotFoundError(
                f"Unknown capability {capability_ref!r}: it is not registered.",
            ) from error
        base = self._capability_catalog_item(record, auth_registry, req_registry)
        consumers = self._capability_consumers(record, auth_registry, req_registry)
        return CapabilityDetailModel(
            ref=base.ref,
            kind=base.kind,
            provider=base.provider,
            name=base.name,
            major=base.major,
            version=base.version,
            description=base.description,
            availability=base.availability,
            access=base.access,
            consumers=consumers,
            input_schema=dict(record.input_schema),
            output_schema=dict(record.output_schema),
            idempotent=record.idempotent,
            registered_at=record.registered_at,
            updated_at=record.updated_at,
        )

    def _require_capability_registry(self) -> CapabilityRegistry:
        registry = self._deps.capability_registry
        if registry is None:
            raise OrbitError(
                "The capability inventory is not wired in this deployment.",
                code=ErrorCode.CAPABILITY_UNAVAILABLE,
            )
        return registry

    def _require_access_request_registry(self) -> AccessRequestRegistry:
        registry = self._deps.access_request_registry
        if registry is None:
            raise OrbitError(
                "The access-request registry is not wired in this deployment.",
                code=ErrorCode.CAPABILITY_UNAVAILABLE,
            )
        return registry

    def _capability_catalog_item(
        self,
        record: Any,
        auth_registry: AuthorizationRegistry,
        req_registry: AccessRequestRegistry,
    ) -> AdminCapabilityCatalogItem:
        provider_state = self._provider_state(record.provider_id)
        provider_name = self._provider_name(record.provider_id)
        grants = auth_registry.list(capability=str(record.ref))
        active_grants = [grant for grant in grants if grant.state == GrantState.ACTIVE]
        requests = req_registry.list(capability=str(record.ref), state=AccessRequestState.PENDING)
        availability = self._capability_availability(record, provider_state)
        return AdminCapabilityCatalogItem(
            ref=str(record.ref),
            kind=record.ref.kind,
            provider=CapabilityProviderModel(
                plugin_id=record.provider_id,
                plugin_name=provider_name,
                plugin_state=provider_state,
            ),
            name=record.ref.name,
            major=record.ref.major if record.ref.major is not None else 1,
            version=record.version,
            description=record.description,
            availability=availability,
            access=CapabilityAccessModel(
                grants_active=len(active_grants),
                requests_pending=len(requests),
            ),
        )

    def _provider_state(self, plugin_id: str) -> str:
        # DEC-P12 (06-02): the virtual provider ``core`` is not a plugin —
        # no plugin transition can touch it and it is active whenever the
        # Core runs (``test_the_core_provider_is_not_a_plugin``). Without
        # this branch every native tool would render ``withdrawn`` through
        # the "absent" fallback of the plugin registry.
        if plugin_id == "core":
            return "active"
        try:
            return self._deps.plugin_manager.get_state(plugin_id).value
        except Exception:
            return "absent"

    def _provider_name(self, plugin_id: str) -> str | None:
        for item in self._deps.plugin_manager.list_plugins():
            if item.plugin_id == plugin_id:
                return item.name
        return None

    def _capability_availability(
        self, record: Any, provider_state: str
    ) -> CapabilityAvailabilityModel:
        # CUI-704: availability reflects provider lifecycle (arch. 11 §6).
        if provider_state == "paused":
            label = "Unavailable — provider paused"
            status = "unavailable"
            reason = "The provider plugin is paused."
        elif provider_state in {"stopping", "unloading"}:
            label = "Unavailable — provider stopping"
            status = "unavailable"
            reason = "The provider plugin is stopping."
        elif provider_state in {"uninstalled_data", "absent"}:
            label = "Withdrawn — provider uninstalled"
            status = "withdrawn"
            reason = "The provider plugin was uninstalled."
        elif provider_state != "active":
            label = f"Unavailable — provider {provider_state}"
            status = "unavailable"
            reason = f"The provider plugin is {provider_state}."
        elif record.status.value == "available":
            label = "Available"
            status = "available"
            reason = None
        else:
            label = f"Unavailable — {record.status.value}"
            status = "unavailable"
            reason = f"The capability status is {record.status.value}."
        return CapabilityAvailabilityModel(
            status=status,
            label=label,
            reason=reason,
            updated_at=record.updated_at,
            provider_state=provider_state,
        )

    def _capability_consumers(
        self,
        record: Any,
        auth_registry: AuthorizationRegistry,
        req_registry: AccessRequestRegistry,
    ) -> list[CapabilityConsumerModel]:
        # CUI-703: consumers in 3 states (granted / not_authorized / request_pending).
        grants = auth_registry.list(capability=str(record.ref))
        requests = req_registry.list(capability=str(record.ref))
        consumers: dict[str, CapabilityConsumerModel] = {}

        for grant in grants:
            if grant.state == GrantState.ACTIVE:
                consumers[grant.consumer] = CapabilityConsumerModel(
                    consumer=grant.consumer,
                    state="granted",
                    grant_id=grant.grant_id,
                    granted_at=grant.granted_at,
                    granted_by=grant.granted_by,
                )
            elif grant.consumer not in consumers:
                consumers[grant.consumer] = CapabilityConsumerModel(
                    consumer=grant.consumer,
                    state="not_authorized",
                    grant_id=grant.grant_id,
                )

        for request in requests:
            if request.state == AccessRequestState.PENDING:
                consumers[request.consumer] = CapabilityConsumerModel(
                    consumer=request.consumer,
                    state="request_pending",
                    request_id=request.request_id,
                    reason=request.reason,
                    requested_at=request.created_at,
                )
            elif request.consumer not in consumers:
                consumers[request.consumer] = CapabilityConsumerModel(
                    consumer=request.consumer,
                    state="not_authorized",
                    request_id=request.request_id,
                    reason=request.reason,
                    requested_at=request.created_at,
                )
        # stable order: pending first, then granted, then not_authorized, then name
        order = {"request_pending": 0, "granted": 1, "not_authorized": 2}
        return sorted(consumers.values(), key=lambda c: (order.get(c.state, 9), c.consumer))

    # ------------------------------------------------------------ install ---

    def install_preflight(self, archive: bytes) -> InstallPreflightResponse:
        """SEC-005 report of an archive installation, **before** acceptance
        (prompt 04-06, UI 05 §2.3, CUI-505): pure inspection through the
        facade — the plugins directory, the registry and the lifecycle are
        never touched.

        Raises:
            ActionRefusedError: The archive cannot be inspected (readable
                cause; HTTP 400, code ``VALIDATION_FAILED``).
        """
        manager = self._deps.plugin_manager
        try:
            report = manager.install_preflight(archive)
        except Exception as error:
            msg = f"The plugin archive cannot be inspected: {error}"
            raise ActionRefusedError(
                msg, code=ErrorCode.VALIDATION_FAILED, http_status=400
            ) from error
        return InstallPreflightResponse(
            plugin_id=report.plugin_id,
            name=report.name,
            version=report.version,
            description=report.description,
            author=report.author,
            license=report.license,
            execution_mode=report.execution_mode,
            sha256=report.sha256,
            packages=[
                InstallPackageModel(
                    name=package.name, version=package.version, optional=package.optional
                )
                for package in report.packages
            ],
            recommended_permissions=list(report.recommended_permissions),
            recommended_tools=list(report.recommended_tools),
            tools=list(report.tools),
            capabilities=list(report.capabilities),
            manifest_valid=report.manifest_valid,
            manifest_issues=list(report.manifest_issues),
            dependencies_ok=report.dependencies_ok,
            dependency_conflicts=list(report.dependency_conflicts),
            packages_checked=list(report.packages_checked),
            dependency_warning=report.dependency_warning,
            blocking=report.blocking,
            blocked_reason=report.blocked_reason,
        )

    async def install_archive(self, archive: bytes) -> InstallResponse:
        """Install a plugin from an archive through the facade (prompt
        04-06, DEC-V21): the same pipeline as a folder drop — same
        validation, same RT-005 blocking report (never a partial
        installation), same auto-activation policy.

        Raises:
            ActionRefusedError: The archive is unreadable (400) or the
                installation was blocked (409, explicit report in
                ``details``).
        """
        manager = self._deps.plugin_manager
        try:
            result = await manager.install_archive(archive)
        except Exception as error:
            msg = f"The plugin archive cannot be installed: {error}"
            raise ActionRefusedError(
                msg, code=ErrorCode.VALIDATION_FAILED, http_status=400
            ) from error
        if not result.ok:
            raise ActionRefusedError(
                result.message or "The archive installation was refused.",
                code=(
                    ErrorCode.VALIDATION_FAILED
                    if result.code.value == "refused-dependency-conflict"
                    else ErrorCode.PLUGIN_ERROR
                ),
                plugin_id=result.plugin_id or None,
                details=result.details,
                http_status=409,
            )
        return InstallResponse(
            plugin_id=result.plugin_id or None,
            state=result.state.value if result.state is not None else None,
            activated=bool(result.details.get("activated", False)),
            message=result.message,
        )

    def plugins_by_state(self) -> dict[str, int]:
        """Census of the registered plugins by state (health report)."""
        census: dict[str, int] = {}
        for summary in self._deps.plugin_manager.list_plugins():
            census[summary.state.value] = census.get(summary.state.value, 0) + 1
        return census

    @property
    def started_at(self) -> datetime:
        """UTC instant the Core started (uptime of the health report)."""
        return self._started_at

    # ------------------------------------------------------------- actions ---

    def request_action(
        self,
        plugin_id: str,
        operation: str,
        *,
        request_id: str,
        body: UninstallRequest | PurgeDataRequest | None = None,
    ) -> ActionAcceptedResponse:
        """Accept an asynchronous lifecycle action (arch. 06 §4).

        The transition is delegated to the ``PluginManager`` facade in a
        background task (never awaited by the HTTP request — the timeouts
        of arch. 06 §4 are transition-owned) and ``202`` is answered at once
        with the operation handle. The outcome is observed through the
        WebSocket ``plugin.<id>.state.changed`` events (LC-004) and the GET
        reconciliation.

        Raises:
            NotFoundError: Unknown plugin.
            ActionRefusedError: The purge request misses its confirmation
                (LC-008) or another documented refusal applies.
        """
        manager = self._deps.plugin_manager
        try:
            manager.get_state(plugin_id)
        except Exception as error:
            raise _not_found(plugin_id, error) from error

        call = self._action_call(manager, plugin_id, operation, body)
        operation_id = new_operation_id()
        accepted_at = datetime.now(UTC).isoformat()
        record = _OperationRecord(
            operation_id=operation_id,
            plugin_id=plugin_id,
            operation=operation,
            accepted_at=accepted_at,
        )
        self._ledger.append(record)

        task = asyncio.create_task(
            self._run_operation(record, call),
            name=f"orbit-admin-op-{operation_id}",
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        logger.info(
            "Admin operation accepted: operation=%s plugin=%s operation_id=%s "
            "(async — outcome via WebSocket/GET, arch. 06 §4)",
            operation,
            plugin_id,
            operation_id,
        )
        return ActionAcceptedResponse(
            operation_id=operation_id,
            plugin_id=plugin_id,
            operation=operation,
            status="accepted",
        )

    def _action_call(
        self,
        manager: PluginManager,
        plugin_id: str,
        operation: str,
        body: UninstallRequest | PurgeDataRequest | None,
    ) -> Callable[[], Awaitable[Result]]:
        """Resolve the facade call of ``operation`` — the API takes **no**
        transition decision itself (CORE-002): everything goes through the
        facade's documented, idempotent operations."""
        if operation == "activate":
            return functools.partial(manager.activate, plugin_id)
        if operation == "deactivate":
            return functools.partial(manager.deactivate, plugin_id)
        if operation == "stop":
            return functools.partial(manager.stop_plugin, plugin_id)
        if operation == "resume":
            return functools.partial(manager.resume, plugin_id)
        if operation == "purge-data":
            # Both request models carry the same `confirmed` flag (the union
            # coerces to the first member — the flag is what matters here).
            confirmed = bool(body.confirmed) if body is not None else False
            if not confirmed:
                msg = (
                    f"Data purge of plugin {plugin_id!r} requires confirmed=true "
                    "(irreversible, LC-008/DATA-001)."
                )
                raise ActionRefusedError(msg, code=ErrorCode.VALIDATION_FAILED, plugin_id=plugin_id)
            return functools.partial(manager.purge_data, plugin_id, confirmed=True)
        if operation == "uninstall":
            uninstall_body = body if isinstance(body, UninstallRequest) else None
            purge_data = bool(uninstall_body.purge_data) if uninstall_body is not None else False
            confirmed = bool(uninstall_body.confirmed) if uninstall_body is not None else False
            if purge_data and not confirmed:
                msg = (
                    f"Data purge of plugin {plugin_id!r} requires confirmed=true "
                    "(irreversible, LC-008/DATA-001)."
                )
                raise ActionRefusedError(msg, code=ErrorCode.VALIDATION_FAILED, plugin_id=plugin_id)
            return functools.partial(
                manager.uninstall, plugin_id, purge_data=purge_data, confirmed=confirmed
            )
        msg = f"Unknown administration operation {operation!r}."
        raise NotFoundError(msg, plugin_id=plugin_id)

    async def _run_operation(
        self,
        record: _OperationRecord,
        call: Callable[[], Awaitable[Result]],
    ) -> None:
        """Execute one accepted operation and journal its outcome (the HTTP
        client already got its ``202``; nothing here can change it)."""
        try:
            result = await call()
        except Exception as error:  # defensive: the facade converts its own
            logger.exception(  # errors; this guards the ledger only
                "Admin operation %s (%s/%s) raised unexpectedly",
                record.operation_id,
                record.operation,
                record.plugin_id,
            )
            self._complete(record, outcome="error", result_code="internal", detail=str(error))
            return
        self._complete(
            record,
            outcome="ok" if result.ok else "refused_or_failed",
            result_code=result.code.value,
            state=result.state.value if result.state is not None else None,
            detail=result.message,
        )
        level = logging.INFO if result.ok else logging.WARNING
        logger.log(
            level,
            "Admin operation %s (%s/%s) finished: code=%s state=%s",
            record.operation_id,
            record.operation,
            record.plugin_id,
            result.code.value,
            result.state.value if result.state is not None else None,
        )

    def _complete(
        self,
        record: _OperationRecord,
        *,
        outcome: str,
        result_code: str,
        state: str | None = None,
        detail: str | None = None,
    ) -> None:
        # The ledger is a frozen deque of immutable records: replace the tail.
        with contextlib.suppress(ValueError):
            self._ledger.remove(record)
        self._ledger.append(
            _OperationRecord(
                operation_id=record.operation_id,
                plugin_id=record.plugin_id,
                operation=record.operation,
                accepted_at=record.accepted_at,
                outcome=outcome,
                completed_at=datetime.now(UTC).isoformat(),
                result_code=result_code,
                state=state,
                detail=detail,
            )
        )

    # ------------------------------------------------------------ websocket ---

    async def serve_events(self, websocket: WebSocket) -> None:
        """Serve one already-authenticated, accepted ``/api/core/events``
        client (the route performs the token check, then ``accept()``).

        The client MAY send ``{"type": "resume", "last_seq": N}`` to
        continue its sequence numbering (DEC-T13); its state is rebuilt by
        GET — the hub never replays events.
        """
        connection = self._hub.register(websocket)
        await run_connection(
            connection,
            heartbeat_seconds=self._deps.heartbeat_seconds,
            hub=self._hub,
        )

    # ---------------------------------------------- configuration (04-11) ---

    def get_configuration(self) -> ConfigurationSnapshotResponse:
        """``GET /api/core/config`` — active configuration + schema defaults.

        Secrets never exist in the schema (CFG-003), so the projection is
        exhaustive. ``restart_required_fields`` is the fixed list of settings
        consumed at construction time (CUI-1403).
        """
        manager = self._require_configuration()
        config = manager.get_global()
        return ConfigurationSnapshotResponse(
            config=config.model_dump(mode="json"),
            defaults=model_defaults(OrbitConfig),
            config_path=str(manager.config_path),
            schema_version=config.schema_version,
            restart_required_fields=list(RESTART_REQUIRED_PATHS),
        )

    def update_configuration(
        self, payload: dict[str, Any], *, request_id: str = ""
    ) -> ConfigurationUpdateResponse:
        """``PUT /api/core/config`` — validate, write, revalidate (CFG-002).

        The write goes through :func:`orbit.core.config.writer.write_config_file`
        (atomic replace, deterministic TOML); the ConfigurationManager is
        never bypassed for validation. On a failed revalidation the previous
        file bytes are restored and the previous configuration stays active
        (CFG-002), then a validation error is returned.
        """
        manager = self._require_configuration()
        try:
            candidate = OrbitConfig.model_validate(payload)
        except ValidationError as error:
            raise OrbitError(
                "The configuration is invalid: unknown fields or out-of-range values.",
                code=ErrorCode.VALIDATION_FAILED,
                details={"violations": _validation_violations(error)},
            ) from error

        path = manager.config_path
        previous_file = path.read_bytes() if path.is_file() else None
        previous = manager.get_global()
        try:
            write_config_file(path, candidate)
        except ConfigWriteError as error:
            logger.exception("Configuration write failed (request_id=%s)", request_id)
            msg = "The configuration file could not be written."
            raise OrbitError(msg, code=ErrorCode.INTERNAL) from error
        try:
            manager.reload()
        except ConfigurationError as error:  # defensive: reload journals, never raises
            _restore_config_file(path, previous_file)
            manager.reload()
            raise OrbitError(
                "The configuration was refused by the Core; the previous one stays active.",
                code=ErrorCode.VALIDATION_FAILED,
                details={"violations": _configuration_violations(error)},
            ) from error

        effective = manager.get_global()
        changed = _diff_config_paths(
            previous.model_dump(mode="json"), effective.model_dump(mode="json")
        )
        restart_fields = [path_ for path_ in changed if path_ in RESTART_REQUIRED_PATHS]
        logger.info(
            "Configuration saved through the settings API (request_id=%s, changed=%s)",
            request_id,
            ", ".join(changed) or "<none>",
        )
        return ConfigurationUpdateResponse(
            config=effective.model_dump(mode="json"),
            changed=changed,
            restart_required=bool(restart_fields),
            restart_required_fields=restart_fields,
            config_path=str(path),
        )

    # ------------------------------------ plugin configuration (15-10) ---

    def _plugin_config_declaration(self, plugin_id: str) -> Any:
        """Manifest schema/defaults, with an unknown plugin mapped to 404."""
        manager = self._deps.plugin_manager
        try:
            return manager.config_declaration(plugin_id)
        except PluginNotFoundError as error:
            raise NotFoundError(str(error)) from error

    def get_plugin_config(
        self, plugin_id: str, *, keys: list[str] | None = None
    ) -> PluginConfigSnapshotResponse:
        """``GET /api/core/plugins/{id}/config`` (prompt 15-10).

        Returns the effective configuration (defaults < file < overrides)
        with every secret masked, its revision, and the manifest schema and
        defaults for the generated form. Optional dotted ``keys`` project the
        answer (≤ 32 paths, ≤ 8 segments each); the whole answer stays
        ≤ 64 Kio.
        """
        configuration = self._require_configuration()
        declaration = self._plugin_config_declaration(plugin_id)
        if keys is not None:
            if len(keys) > 32:
                raise OrbitError(
                    "At most 32 configuration keys can be requested.",
                    code=ErrorCode.VALIDATION_FAILED,
                )
            for key in keys:
                if not key or len(key) > 256 or len(key.split(".")) > 8:
                    raise OrbitError(
                        f"Invalid configuration key {key!r}: at most 8 dotted segments.",
                        code=ErrorCode.VALIDATION_FAILED,
                    )
        try:
            effective = configuration.effective_plugin_config(
                plugin_id,
                schema=declaration.json_schema,
                defaults=declaration.defaults,
            )
        except ConfigurationValidationError as error:
            raise OrbitError(
                "The plugin configuration is invalid.",
                code=ErrorCode.VALIDATION_FAILED,
                details={"violations": _configuration_violations(error)},
            ) from error
        masked = redact_plugin_config(effective, declaration.json_schema)
        selected = select_plugin_config_paths(masked, keys)
        if len(json.dumps(selected, ensure_ascii=False).encode("utf-8")) > 64 * 1024:
            raise OrbitError(
                "The requested configuration projection exceeds 64 KiB.",
                code=ErrorCode.VALIDATION_FAILED,
            )
        return PluginConfigSnapshotResponse(
            plugin_id=plugin_id,
            config=selected,
            revision=plugin_config_revision(effective),
            schema=declaration.json_schema,
            defaults=dict(declaration.defaults),
            source=str(configuration.plugin_config_path(plugin_id)),
        )

    def update_plugin_config(
        self,
        plugin_id: str,
        body: PluginConfigUpdateRequest,
        *,
        request_id: str = "",
    ) -> PluginConfigUpdateResponse:
        """``PUT /api/core/plugins/{id}/config`` (prompt 15-10).

        Validates the merged result against the manifest schema **before**
        the atomic write; a stale ``if_revision`` is a 409 conflict, an
        incompatible plugin state also 409, an invalid patch 422.
        """
        configuration = self._require_configuration()
        declaration = self._plugin_config_declaration(plugin_id)
        try:
            state = self._deps.plugin_manager.get_state(plugin_id)
        except PluginNotFoundError as error:
            raise NotFoundError(str(error)) from error
        if state in (PluginState.UNINSTALLED_DATA, PluginState.INSTALLED_INVALID):
            raise ActionRefusedError(
                f"The plugin {plugin_id!r} is {state.value!r}: its configuration "
                "cannot be edited in this state.",
                code=ErrorCode.VALIDATION_FAILED,
                details={"plugin_id": plugin_id, "state": state.value},
            )
        try:
            result = configuration.save_plugin_config(
                plugin_id,
                body.patch,
                principal=LOCAL_PRINCIPAL,
                schema=declaration.json_schema,
                defaults=declaration.defaults,
                if_revision=body.if_revision,
                request_id=request_id or None,
            )
        except ConfigurationConflictError as error:
            raise ActionRefusedError(
                str(error),
                code=ErrorCode.VALIDATION_FAILED,
                details={
                    "reason": "conflict",
                    "plugin_id": plugin_id,
                    "expected_revision": error.expected,
                    "current_revision": error.current,
                },
            ) from error
        except ConfigurationValidationError as error:
            raise OrbitError(
                "The plugin configuration is invalid; nothing was written.",
                code=ErrorCode.VALIDATION_FAILED,
                details={"violations": _configuration_violations(error)},
            ) from error
        except ConfigurationWriteError as error:
            logger.exception(
                "Plugin configuration write failed (plugin=%s, request_id=%s)",
                plugin_id,
                request_id,
            )
            raise OrbitError(
                "The plugin configuration file could not be written.",
                code=ErrorCode.INTERNAL,
            ) from error
        return PluginConfigUpdateResponse(
            saved=True,
            revision=str(result["revision"]),
            config=dict(result["config"]),
        )

    def system_info(self) -> SystemInfoResponse:
        """``GET /api/core/system/info`` — versions and environment (ui 14 §2)."""
        manager = self._require_configuration()
        home, plugins_dir = self._resolved_paths()
        now = datetime.now(UTC)
        uptime = max((now - self._started_at).total_seconds(), 0.0)
        return SystemInfoResponse(
            core_version=ORBIT_CORE_VERSION,
            sdk_version=ORBIT_SDK_VERSION,
            python_version=platform.python_version(),
            implementation=platform.python_implementation(),
            platform=_platform_label(),
            architecture=platform.machine() or "unknown",
            home=str(home),
            plugins_dir=str(plugins_dir),
            config_path=str(manager.config_path),
            uptime_seconds=round(uptime, 3),
            restart_supported=self._deps.restart_callback is not None,
        )

    def request_restart(self, *, confirmed: bool) -> RestartResponse:
        """``POST /api/core/system/restart`` — graceful restart (CONFIRM-001).

        The bootstrap wires :attr:`_Dependencies.restart_callback` to the
        application, which asks the CLI to stop the Core then re-exec the
        process (no internal supervisor required). A missing callback means
        the embedding does not support restart and is reported explicitly.
        """
        if not confirmed:
            msg = "The restart must be explicitly confirmed (CONFIRM-001)."
            raise ActionRefusedError(msg, code=ErrorCode.VALIDATION_FAILED, http_status=422)
        callback = self._deps.restart_callback
        if callback is None:
            msg = "This Core embedding does not support an in-process restart."
            raise OrbitError(msg, code=ErrorCode.CAPABILITY_UNAVAILABLE)
        callback()
        return RestartResponse(
            accepted=True,
            mode="process-reexec",
            message="The Core will restart after a graceful shutdown.",
        )

    def check_updates(self) -> UpdateCheckResponse:
        """``POST /api/core/system/check-updates`` — honest v1 status.

        No release channel is configured at v1 (ARCH-007): the endpoint
        reports the current version and ``status=unavailable`` instead of
        simulating a network check.
        """
        return UpdateCheckResponse(
            checked=False,
            current_version=ORBIT_CORE_VERSION,
            latest_version=None,
            update_available=False,
            status="unavailable",
            message=(
                "Update checking is not available in this build: no release channel "
                "is configured (v1). The current version is reported."
            ),
        )

    # ------------------------------------------------------------- helpers ---

    def _require_configuration(self) -> ConfigurationManager:
        manager = self._deps.configuration
        if manager is None:
            msg = "The configuration manager is not wired into the admin API."
            raise OrbitError(msg, code=ErrorCode.CAPABILITY_UNAVAILABLE)
        return manager

    def _resolved_paths(self) -> tuple[Path, Path]:
        """The resolved Orbit home and plugins directories."""
        home = self._home
        return home, self._deps.plugins_dir or (home / "plugins")

    def _registered_views(self, plugin_id: str) -> tuple[RegisteredView, ...]:
        bridge = self._deps.ui_bridge
        if bridge is None:
            return ()
        return bridge.views(plugin_id)

    def _data_summary(self, plugin_id: str) -> PluginDataSummary:
        data_dir = self._deps.plugins_data_dir / plugin_id
        exists = data_dir.is_dir()
        return PluginDataSummary(
            data_dir_exists=exists,
            size_bytes=_directory_size(data_dir) if exists else 0,
        )


def _incident_model(incident: Any) -> HealthIncidentModel:
    """API projection of one persisted incident (never a raw stack, ERR-003)."""
    return HealthIncidentModel(
        incident_id=incident.incident_id,
        timestamp=incident.timestamp,
        plugin_id=incident.plugin_id,
        kind=incident.kind.value,
        severity=incident.severity,
        cause=incident.message,
        details=dict(incident.details),
        invocation_id=incident.invocation_id,
        action=incident.action,
        result=incident.result,
        consecutive_failures=incident.consecutive_failures,
    )


def _policy_model(monitor: Any, plugin_id: str, policy: Any) -> HealthPolicyModel:
    """API projection of the effective policy of one plugin (10-01)."""
    return HealthPolicyModel(
        heartbeat_interval=policy.heartbeat_interval,
        check_interval=policy.check_interval,
        miss_tolerance=policy.miss_tolerance,
        on_degraded=policy.on_degraded.value,
        on_failure=policy.on_failure.value,
        restart_backoff=policy.restart_backoff,
        restart_backoff_max=policy.restart_backoff_max,
        max_consecutive_failures=policy.max_consecutive_failures,
        configured=monitor.policy_is_configured(plugin_id),
    )


def _limits_model(limits: Any) -> HealthLimitsModel:
    """API projection of the documented in-process limits (MON-005)."""
    return HealthLimitsModel(
        mode=limits.mode,
        best_effort=limits.best_effort,
        notes=list(limits.notes),
        subprocess_recommended=limits.subprocess_recommended,
    )


def _not_found(plugin_id: str, error: Exception | None) -> OrbitError:
    """``NOT_FOUND`` for an unregistered plugin (arch. 10 §9)."""
    if isinstance(error, OrbitError):
        return error
    msg = f"Unknown plugin {plugin_id!r}: it is not registered."
    return NotFoundError(msg, plugin_id=plugin_id)


def _directory_size(path: Path) -> int:
    """Total size in bytes of a directory tree (0 on unreadable entries)."""
    total = 0
    with contextlib.suppress(OSError), os.scandir(path) as entries:
        for entry in entries:
            try:
                if entry.is_dir(follow_symlinks=False):
                    total += _directory_size(Path(entry.path))
                elif entry.is_file(follow_symlinks=False):
                    total += entry.stat(follow_symlinks=False).st_size
            except OSError:  # pragma: no cover - racing deletion
                continue
    return total


def _clamp_limit(limit: int | None) -> int:
    if limit is None:
        return DEFAULT_PAGE_LIMIT
    return max(1, min(limit, MAX_PAGE_LIMIT))


def _encode_cursor(offset: int) -> str:
    return str(offset)


def _decode_cursor(cursor: str | None) -> int:
    """Decode an opaque cursor; an invalid cursor is a validation failure."""
    if cursor is None:
        return 0
    try:
        offset = int(cursor)
    except ValueError as error:
        msg = f"Invalid pagination cursor {cursor!r}."
        raise OrbitError(msg, code=ErrorCode.VALIDATION_FAILED) from error
    if offset < 0:
        msg = f"Invalid pagination cursor {cursor!r}: must be >= 0."
        raise OrbitError(msg, code=ErrorCode.VALIDATION_FAILED)
    return offset


def _request_model(request: Any) -> dict[str, Any]:
    """JSON-ready projection of one access request for the API models."""
    return {
        "request_id": request.request_id,
        "consumer": request.consumer,
        "capability": request.capability,
        "reason": request.reason,
        "state": request.state.value,
        "created_at": request.created_at,
        "updated_at": request.updated_at,
        "decided_at": request.decided_at,
        "decided_by": request.decided_by,
        "grant_id": request.grant_id,
    }


#: The authorization-domain actions of the audit projection (prompt 05-04,
#: ui 08 §5 — CUI-805): grant changes, request decisions, invocation
#: access decisions, quota exceedances — plus the refused dangerous grant
#: of prompt 06-03 (``grant.refused``: a refused authorization decision is
#: part of the domain, journalised by the admin guard CUI-604). The plugin
#: lifecycle and tool invocation entries stay outside this read-only tab
#: (they belong to the other pages).
AUDIT_DOMAIN_ACTIONS: Final[frozenset[str]] = frozenset(
    action.value
    for action in (
        AuditAction.GRANT_CREATED,
        AuditAction.GRANT_REVOKED,
        AuditAction.GRANT_SUSPENDED,
        AuditAction.GRANT_RESTORED,
        AuditAction.ACCESS_REQUEST_CREATED,
        AuditAction.ACCESS_REQUEST_GRANTED,
        AuditAction.ACCESS_REQUEST_REJECTED,
        AuditAction.ACCESS_GRANTED,
        AuditAction.ACCESS_DENIED,
        AuditAction.QUOTA_EXCEEDED,
    )
) | {CoreAdminApi.DANGEROUS_GRANT_REFUSED_ACTION}


def _api_key_model(key: ApiKey) -> ApiKeyModel:
    """JSON-ready projection of one named key (never the secret)."""
    return ApiKeyModel(
        key_id=key.key_id,
        name=key.name,
        principal=key.principal,
        state=key.state,
        created_at=key.created_at,
        created_by=key.created_by,
        last_used_at=key.last_used_at,
        revoked_at=key.revoked_at,
        revoked_by=key.revoked_by,
    )


def _notification_model(notification: Notification) -> NotificationModel:
    """JSON-ready projection of one persisted notification (ui 13 §1)."""
    payload = notification.as_dict()
    return NotificationModel.model_validate(payload)


def _action_request_model(
    record: ActionRequestRecord,
    *,
    notification: NotificationModel | None = None,
    target: dict[str, Any] | None = None,
) -> ActionRequestModel:
    """JSON-ready projection of one action request (ui 13 §4/§5)."""
    payload = record.as_dict()
    payload["notification"] = notification
    payload["target"] = target
    return ActionRequestModel.model_validate(payload)


def _grant_model(grant: Any) -> dict[str, Any]:
    """JSON-ready projection of one grant for the API models (arch. 12 §1
    shape, never renamed — CUI-801)."""
    return {
        "grant_id": grant.grant_id,
        "consumer": grant.consumer,
        "provider": grant.provider,
        "capability": grant.capability,
        "scope": dict(grant.scope),
        "state": grant.state.value,
        "granted_by": grant.granted_by,
        "granted_at": grant.granted_at,
        "reason": grant.reason,
        "suspended_at": grant.suspended_at,
        "restored_at": grant.restored_at,
        "revoked_at": grant.revoked_at,
        "updated_at": grant.updated_at,
    }


#: MCP client name grammar (arch. 13 §6: ``mcp-client:<name>``).
_MCP_CLIENT_NAME_RE: Final[re.Pattern[str]] = re.compile(r"^[a-z0-9][a-z0-9-]*$")

#: arch. 13 §7 mapping: the MCP error names projected to the canonical
#: Orbit codes shown by the errors tab. Never a raw exception text.
_MCP_ERROR_CODES: Final[dict[str, str]] = {
    "MethodNotFound": "NOT_FOUND",
    "InvalidParams": "VALIDATION_FAILED",
    "CapabilityUnavailable": "CAPABILITY_UNAVAILABLE",
    "PermissionDenied": "PERMISSION_DENIED",
    "OperationTimeout": "TIMEOUT",
    "TimeoutError": "TIMEOUT",
    "McpProtocolError": "VALIDATION_FAILED",
    "McpServerCrashed": "CAPABILITY_UNAVAILABLE",
    "McpConsumptionError": "CAPABILITY_UNAVAILABLE",
}


def _mcp_orbit_code(entry: Any) -> str | None:
    """Canonical Orbit code of one MCP audit entry (arch. 13 §7).

    Only an explicit, mapped error or an explicit refusal yields a code: an
    ordinary successful connection is never turned into a fake error, and a
    refusal is never hidden (MCP-AUTH-001, "jamais silencieuse").
    """
    details = entry.details or {}
    raw = str(details.get("error") or details.get("mcp_error") or "")
    if raw in _MCP_ERROR_CODES:
        return _MCP_ERROR_CODES[raw]
    if str(entry.action) == AuditAction.ACCESS_DENIED.value:
        return "PERMISSION_DENIED"
    result = entry.result
    if result in {"denied", "refused"}:
        return "PERMISSION_DENIED"
    if result == "timeout":
        return "TIMEOUT"
    if result in {
        "failed",
        "reconnecting",
        "reconnect_failed",
        "reconnect_exhausted",
        "disconnected",
        "crash",
    }:
        return "CAPABILITY_UNAVAILABLE"
    return None


def _mcp_entry_belongs_to(entry: Any, plugin_id: str) -> bool:
    """Does one audit entry belong to the MCP interface of ``plugin_id``?"""
    details = entry.details or {}
    if details.get("plugin_id") == plugin_id:
        return True
    return f":{plugin_id}:" in entry.object


def _within_hours(timestamp: str, now: datetime, hours: int) -> bool:
    """Is an ISO 8601 timestamp within the last ``hours`` (UTC)?"""
    parsed = _parse_iso8601(timestamp)
    if parsed is None:
        return False
    return (now - parsed).total_seconds() <= hours * 3600


def _platform_label() -> str:
    """Human-readable OS label (``Linux 6.8``), never a system path."""
    return f"{platform.system()} {platform.release()}".strip() or "unknown"


def _diff_config_paths(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """Flat list of changed dotted paths between two JSON-ready configs."""
    changes: list[str] = []

    def walk(left: dict[str, Any], right: dict[str, Any], prefix: str) -> None:
        for key in sorted(set(left) | set(right)):
            path = f"{prefix}.{key}" if prefix else key
            old_value = left.get(key)
            new_value = right.get(key)
            if isinstance(old_value, dict) and isinstance(new_value, dict):
                walk(old_value, new_value, path)
            elif old_value != new_value:
                changes.append(path)

    walk(old, new, "")
    return changes


def _validation_violations(error: ValidationError) -> list[dict[str, Any]]:
    """Safe projection of pydantic errors (path + rule + message only)."""
    violations: list[dict[str, Any]] = []
    for entry in error.errors():
        violations.append(
            {
                "path": ".".join(str(part) for part in entry.get("loc", ())),
                "rule": str(entry.get("type", "invalid")),
                "message": str(entry.get("msg", "invalid value")),
            }
        )
    return violations


def _configuration_violations(error: ConfigurationError) -> list[str]:
    if isinstance(error, ConfigurationValidationError):
        return [str(violation) for violation in error.violations]
    return [str(error)]


def _restore_config_file(path: Path, previous: bytes | None) -> None:
    """Best-effort restoration of the previous config bytes (CFG-002)."""
    try:
        if previous is None:
            path.unlink(missing_ok=True)
        else:
            path.write_bytes(previous)
    except OSError:  # pragma: no cover - defensive (permissions)
        logger.exception("Could not restore the previous configuration file")
