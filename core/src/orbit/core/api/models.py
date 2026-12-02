"""Pydantic schemas of the Core admin API (prompt 04-04, arch. 10 §10).

These models are the **versioned contract** consumed by the typed UI client
(``ui/src``): ``GET /api/core/openapi.json`` is generated from them so the
prompts 04-05/04-06/04-07 consume a frozen contract. Timestamps are ISO 8601
UTC strings (TIME-001); plugin states are the registry states of arch. 06 §1
(persistent, transient and failure states).
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from orbit.core.plugins.registry.states import PluginState

__all__ = [
    "ActionAcceptedResponse",
    "ComponentHealthModel",
    "GlobalHealthResponse",
    "PluginDataSummary",
    "PluginDetailResponse",
    "PluginHealthResponse",
    "PluginHealthSample",
    "PluginListItem",
    "PluginListResponse",
    "PluginViewRegistration",
    "UninstallRequest",
]


class PluginListItem(BaseModel):
    """One entry of ``GET /api/core/plugins`` (the ``PluginSummary``
    projection of the PluginRegistry, prompt 02-02 — the API never mirrors
    the registry state, it reads it)."""

    model_config = ConfigDict(frozen=True)

    plugin_id: str
    name: str | None = None
    version: str | None = None
    state: PluginState
    cause: str | None = None
    execution_mode: str
    installed_at: str | None = None
    state_changed_at: str | None = None


class PluginListResponse(BaseModel):
    """Paginated plugin list (pagination ``limit``/``cursor``, arch. 10 §10).

    ``next_cursor`` is ``None`` on the last page; it is an opaque value the
    client echoes back as the ``cursor`` query parameter.
    """

    model_config = ConfigDict(frozen=True)

    items: list[PluginListItem]
    total: int
    next_cursor: str | None = None


class PluginDataSummary(BaseModel):
    """Data-space summary of one plugin (arch. 15 §4 — sizes only, never
    the content: CUI-1502 bounds what the Core UI consumes)."""

    model_config = ConfigDict(frozen=True)

    data_dir_exists: bool
    size_bytes: int


class PluginViewRegistration(BaseModel):
    """One navigation view registered by the plugin (UiBridge, prompt
    03-02) — navigation metadata only, never view content (CUI-1502)."""

    model_config = ConfigDict(frozen=True)

    view_id: str
    label: str
    icon: str
    route: str
    section: str
    permission: str | None = None
    title: str | None = None
    description: str | None = None
    ui_version: str


class PluginDetailResponse(BaseModel):
    """``GET /api/core/plugins/{id}``: summary + diagnostics (02-06) +
    UI view registrations (03-02) + data-space summary (15 §4)."""

    model_config = ConfigDict(frozen=True)

    plugin_id: str
    name: str | None = None
    version: str | None = None
    state: PluginState
    cause: str | None = None
    execution_mode: str
    installed_at: str | None = None
    state_changed_at: str | None = None
    transition_in_progress: bool = False
    error_cause: dict[str, Any] | None = None
    active_registrations: list[str] = Field(default_factory=list)
    recent_events: list[dict[str, Any]] = Field(default_factory=list)
    load_warnings: list[str] = Field(default_factory=list)
    partial_unload: bool = False
    partial_unload_message: str | None = None
    views: list[PluginViewRegistration] = Field(default_factory=list)
    data: PluginDataSummary


class UninstallRequest(BaseModel):
    """Body of ``POST /api/core/plugins/{id}/uninstall``.

    ``purge_data=True`` also requires ``confirmed=True`` (LC-008/DATA-001:
    the double confirmation of the destructive purge; the UX modal arrives
    with the Core UI pages, 04-06).
    """

    model_config = ConfigDict(frozen=True)

    purge_data: bool = False
    confirmed: bool = False


class ActionAcceptedResponse(BaseModel):
    """``202`` answer of an asynchronous lifecycle action (arch. 06 §4).

    The HTTP request **never** blocks on the transition (the Initialise/
    Stop timeouts of arch. 06 §4 are far beyond any HTTP timeout): the
    answer carries the operation handle and the outcome is observed through
    the WebSocket ``plugin.<id>.state.changed`` events (LC-004) and by the
    GET reconciliation (DEC-T07/DEC-T13).
    """

    model_config = ConfigDict(frozen=True)

    operation_id: str
    plugin_id: str
    operation: str
    status: str = "accepted"
    detail: str | None = None


class ComponentHealthModel(BaseModel):
    """Health of a single registered Core component."""

    model_config = ConfigDict(frozen=True)

    name: str
    state: str


class GlobalHealthResponse(BaseModel):
    """``GET /api/core/health`` — extended health report (prompt 04-04).

    Backward compatible with the minimal report of 01-02 (``status`` +
    ``components``); adds the plugin census, the uptime and the ISO 8601 UTC
    timestamp (TIME-001). ``plugins_by_state`` is ``None`` when the plugin
    system is not wired yet (Orbit is responsive before it, GLOB-004).
    """

    model_config = ConfigDict(frozen=True)

    status: str
    components: list[ComponentHealthModel]
    plugins_by_state: dict[str, int] | None = None
    plugin_total: int | None = None
    uptime_seconds: float
    timestamp: str


class PluginHealthSample(BaseModel):
    """One bounded health-history sample (arch. 16 §7/§8).

    v1 projects the lifecycle events of the plugin (state changes observed
    by the registry/EventBus) until the HealthMonitor of phase 10 provides
    the policy-based health history.
    """

    model_config = ConfigDict(frozen=True)

    timestamp: str
    event_type: str
    status: str
    cause: str | None = None


class PluginHealthResponse(BaseModel):
    """``GET /api/core/plugins/{id}/health`` — health + bounded history
    (arch. 16 §7). ``status`` is the plugin health mapping of arch. 16 §7:
    ``healthy`` (Active), ``degraded`` (Degraded), ``failed`` (Failed),
    ``offline`` (not running states), ``unknown`` (in transition)."""

    model_config = ConfigDict(frozen=True)

    plugin_id: str
    status: str
    state: PluginState
    timestamp: str
    history: list[PluginHealthSample] = Field(default_factory=list)
