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
import logging
import os
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from fastapi import Request, WebSocket

from orbit.core.api.auth import (
    LOCAL_PRINCIPAL,
    LoopbackTokenStore,
    bearer_token_from_request,
    token_from_websocket,
)
from orbit.core.api.events_ws import (
    DEFAULT_HEARTBEAT_SECONDS,
    UiEventHub,
    new_operation_id,
    run_connection,
)
from orbit.core.api.models import (
    AccessRequestDecisionResponse,
    AccessRequestListResponse,
    AccessRequestModel,
    ActionAcceptedResponse,
    CapabilityMetadataModel,
    InstallPackageModel,
    InstallPreflightResponse,
    InstallResponse,
    ManifestMetadataModel,
    NavigationSnapshotResponse,
    PluginDataSummary,
    PluginDetailResponse,
    PluginHealthResponse,
    PluginHealthSample,
    PluginListItem,
    PluginListResponse,
    PluginViewRegistration,
    PurgeDataRequest,
    UninstallRequest,
)
from orbit.core.errors import ErrorCode, NotFoundError, OrbitError
from orbit.core.events.bus import EventBus
from orbit.core.permissions.authorization import AuthorizationRegistry
from orbit.core.permissions.errors import (
    AccessRequestNotFoundError,
    AccessRequestStateError,
    DuplicateGrantError,
)
from orbit.core.permissions.requests import AccessRequestRegistry, AccessRequestState
from orbit.core.plugins.manager.manager import PluginManager
from orbit.core.plugins.manager.results import Result
from orbit.core.plugins.registry.states import FAILURE_STATES, TRANSIENT_STATES, PluginState
from orbit.core.services import Service
from orbit.core.ui.bridge import RegisteredView, UiBridge

logger = logging.getLogger("orbit.core.api")

#: Bounded ledger of the last accepted operations (log correlation only).
OPERATION_LEDGER_SIZE: Final[int] = 256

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
    heartbeat_seconds: float = DEFAULT_HEARTBEAT_SECONDS


def plugin_health_status(state: PluginState) -> str:
    """Map a plugin state to the health vocabulary of arch. 16 §7."""
    if state is PluginState.ACTIVE:
        return "healthy"
    if state in FAILURE_STATES:
        return "degraded" if state is PluginState.DEGRADED else "failed"
    if state in TRANSIENT_STATES:
        return "unknown"
    return "offline"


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
        started_at: datetime | None = None,
        heartbeat_seconds: float = DEFAULT_HEARTBEAT_SECONDS,
        state_coalesce_seconds: float = 0.1,
        token_store: LoopbackTokenStore | None = None,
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
            heartbeat_seconds=heartbeat_seconds,
        )
        self._token_store = token_store if token_store is not None else LoopbackTokenStore(home)
        self._hub = UiEventHub(state_coalesce_seconds=state_coalesce_seconds)
        self._started_at = started_at or datetime.now(UTC)
        self._ledger: deque[_OperationRecord] = deque(maxlen=OPERATION_LEDGER_SIZE)
        self._tasks: set[asyncio.Task[None]] = set()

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
        """Verify the loopback token of an HTTP request (refusal by default).

        Raises:
            OrbitError: ``UNAUTHENTICATED`` when the token is missing or
                wrong (API-AUTH-001).
        """
        candidate = bearer_token_from_request(request)
        if self._token_store.verify(candidate):
            logger.debug("Auth ok: principal=%s route=%s", LOCAL_PRINCIPAL, request.url.path)
            return
        logger.warning(
            "Auth refused: principal=anonymous route=%s decision=deny (API-AUTH-001)",
            request.url.path,
        )
        msg = "Missing or invalid loopback token (local authentication, DEC-V23)."
        raise OrbitError(msg, code=ErrorCode.UNAUTHENTICATED)

    def authenticate_websocket(self, websocket: WebSocket) -> None:
        """Verify the loopback token of a WebSocket handshake.

        Raises:
            OrbitError: ``UNAUTHENTICATED`` when the token is missing or
                wrong (API-AUTH-001).
        """
        candidate = token_from_websocket(websocket)
        if self._token_store.verify(candidate):
            logger.debug("Auth ok (ws): principal=%s", LOCAL_PRINCIPAL)
            return
        logger.warning("Auth refused (ws): principal=anonymous decision=deny (API-AUTH-001)")
        msg = "Missing or invalid loopback token (local authentication, DEC-V23)."
        raise OrbitError(msg, code=ErrorCode.UNAUTHENTICATED)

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
        return PluginHealthResponse(
            plugin_id=plugin_id,
            status=plugin_health_status(state),
            state=state,
            timestamp=datetime.now(UTC).isoformat(),
            history=history[-PLUGIN_HEALTH_HISTORY_LIMIT:],
        )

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
        self, request_id: str, *, granted: bool
    ) -> AccessRequestDecisionResponse:
        """Apply the **human** decision on one access request (prompt
        05-03 task 3, CAP-004/PERM-002, CUI-804): a grant creates an
        ``active`` grant through ``IAuthorizationRegistry.grant`` (naming
        ``granted_by`` and the request reason, arch. 12 §6); a rejection
        leaves the request consultable in state ``rejected``. Both outcomes
        are audited and published (``core.grant.changed`` /
        ``core.access.request.decided``).

        Raises:
            NotFoundError: The request does not exist.
            ActionRefusedError: The request was already decided (409 — the
                decision is final, CUI-804) or a grant already covers the
                pair (409 — revoke it first).
            OrbitError: ``CAPABILITY_UNAVAILABLE`` when the permission
                truth is not wired in this deployment.
        """
        registry = self._deps.access_request_registry
        if registry is None:
            raise OrbitError(
                "The access-request administration is not wired in this deployment.",
                code=ErrorCode.CAPABILITY_UNAVAILABLE,
            )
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

    # ------------------------------------------------------------- helpers ---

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
