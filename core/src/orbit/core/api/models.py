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
    "AccessRequestDecisionResponse",
    "AccessRequestListResponse",
    "AccessRequestModel",
    "ActionAcceptedResponse",
    "ActionRequestListResponse",
    "ActionRequestModel",
    "ActionRequestRespondBody",
    "ActionRequestResponse",
    "AdminCapabilityCatalogItem",
    "AdminCapabilityCatalogResponse",
    "AdminCapabilityListResponse",
    "AdminCapabilityModel",
    "ApiKeyCreateRequest",
    "ApiKeyCreatedResponse",
    "ApiKeyListResponse",
    "ApiKeyModel",
    "AuditEntryModel",
    "AuditListResponse",
    "CapabilityAccessModel",
    "CapabilityAvailabilityModel",
    "CapabilityConsumerModel",
    "CapabilityDetailModel",
    "CapabilityMetadataModel",
    "CapabilityProviderModel",
    "ComponentHealthModel",
    "ConfigurationSnapshotResponse",
    "ConfigurationUpdateRequest",
    "ConfigurationUpdateResponse",
    "CoreVersionResponse",
    "GlobalHealthResponse",
    "GlobalHealthSummaryModel",
    "GrantCreateRequest",
    "GrantListResponse",
    "GrantModel",
    "GrantMutationResponse",
    "HealthIncidentListResponse",
    "HealthIncidentModel",
    "HealthLimitsModel",
    "HealthPolicyModel",
    "InstallPackageModel",
    "InstallPreflightResponse",
    "InstallResponse",
    "ManifestMetadataModel",
    "McpCallModel",
    "McpClientModel",
    "McpClientRevokeResponse",
    "McpClientTokenModel",
    "McpEntryModel",
    "McpErrorModel",
    "McpExposureDetailModel",
    "McpExposureModel",
    "McpGrantModel",
    "McpOverviewResponse",
    "McpProviderModel",
    "McpServerModel",
    "McpSessionActionResponse",
    "NavigationSnapshotResponse",
    "NotificationActionModel",
    "NotificationBulkReadResponse",
    "NotificationCountersResponse",
    "NotificationListResponse",
    "NotificationModel",
    "NotificationReadResponse",
    "PermissionCheckResponse",
    "PluginConfigSnapshotResponse",
    "PluginConfigUpdateRequest",
    "PluginConfigUpdateResponse",
    "PluginDataSummary",
    "PluginDetailResponse",
    "PluginHealthOverviewListResponse",
    "PluginHealthOverviewModel",
    "PluginHealthResponse",
    "PluginHealthSample",
    "PluginListItem",
    "PluginListResponse",
    "PluginViewRegistration",
    "PurgeDataRequest",
    "RestartResponse",
    "SystemActionRequest",
    "SystemInfoResponse",
    "ToolCatalogItem",
    "ToolCatalogResponse",
    "ToolConsumerModel",
    "ToolDetailModel",
    "ToolInvocationStampModel",
    "ToolProviderModel",
    "UninstallRequest",
    "UpdateCheckResponse",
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
    #: Rendering mode of the view (15-02): the Host chooses its component from
    #: it (15-04). ``web_entry`` is the entry page relative to the asset root,
    #: never a ticket or an asset body.
    renderer: str = "declarative"
    web_entry: str | None = None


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
    #: Manifest metadata projection (prompt 04-06, CUI-507) — ``None`` when
    #: the manifest cannot be read at all.
    manifest: ManifestMetadataModel | None = None


class NavigationSnapshotResponse(BaseModel):
    """``GET /api/core/navigation``: read-only snapshot of the UiBridge
    registry (prompt 03-02) plus the current plugin states map.

    Reconciliation endpoint (DEC-T13): a UI client that (re)connects
    rebuilds its navigation registry by GET, then applies the live
    ``ui.navigation.changed`` events (CUI-308). Navigation metadata only —
    never view content (CUI-1502).
    """

    model_config = ConfigDict(frozen=True)

    views: list[PluginViewRegistration] = Field(default_factory=list)
    plugins: dict[str, PluginState] = Field(default_factory=dict)


class UninstallRequest(BaseModel):
    """Body of ``POST /api/core/plugins/{id}/uninstall``.

    ``purge_data=True`` also requires ``confirmed=True`` (LC-008/DATA-001:
    the double confirmation of the destructive purge; the UX modal arrives
    with the Core UI pages, 04-06).
    """

    model_config = ConfigDict(frozen=True)

    purge_data: bool = False
    confirmed: bool = False


class PurgeDataRequest(BaseModel):
    """Body of ``POST /api/core/plugins/{id}/purge-data`` (prompt 04-06).

    The dedicated, irreversible purge of the plugin data space **without**
    uninstalling it (LC-008/DATA-001, UI 05 §2.2/§3): it requires the
    explicit ``confirmed=True`` flag carried by the API call (the double UX
    confirmation — typed plugin id — is enforced by the Core UI dialogue,
    CONFIRM-002).
    """

    model_config = ConfigDict(frozen=True)

    confirmed: bool = False


class InstallPackageModel(BaseModel):
    """One declared pip package of the SEC-005 installation report."""

    model_config = ConfigDict(frozen=True)

    name: str
    version: str | None = None
    optional: bool = False


class InstallPreflightResponse(BaseModel):
    """``POST /api/core/plugins/install/preflight`` (prompt 04-06, SEC-005
    extension point): the report shown **before** acceptance (CUI-505).

    ``blocking=True`` means the installation must be refused (invalid
    manifest or RT-005 conflict) — the UI renders the report as blocking
    and never offers a partial installation. ``recommended_permissions``
    are suggestions (DEC-V11): checking them in the UI never authorises
    anything by itself (CUI-506 — the PermissionManager arrives in
    phase 05).
    """

    model_config = ConfigDict(frozen=True)

    plugin_id: str
    name: str
    version: str
    description: str
    author: str | None = None
    license: str | None = None
    execution_mode: str
    sha256: str
    packages: list[InstallPackageModel] = Field(default_factory=list)
    recommended_permissions: list[str] = Field(default_factory=list)
    recommended_tools: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    capabilities: list[str] = Field(default_factory=list)
    manifest_valid: bool
    manifest_issues: list[str] = Field(default_factory=list)
    dependencies_ok: bool
    dependency_conflicts: list[str] = Field(default_factory=list)
    packages_checked: list[str] = Field(default_factory=list)
    dependency_warning: str = ""
    blocking: bool
    blocked_reason: str = ""


class InstallResponse(BaseModel):
    """``POST /api/core/plugins/install`` (prompt 04-06): the outcome of an
    accepted archive installation. ``state`` is the registry state after
    the pipeline ran (``installed``/``active`` per the auto-activation
    policy, arch. 06 §7); ``activated`` reports an automatic activation.
    """

    model_config = ConfigDict(frozen=True)

    plugin_id: str | None = None
    state: str | None = None
    activated: bool = False
    message: str = ""


class CapabilityMetadataModel(BaseModel):
    """One declared capability of a plugin manifest (detail projection)."""

    model_config = ConfigDict(frozen=True)

    kind: str
    name: str
    description: str | None = None


class ManifestMetadataModel(BaseModel):
    """Manifest metadata projection of ``GET /api/core/plugins/{id}``
    (prompt 04-06, CUI-507): the "À propos" side panel (author, licence,
    homepage, mode, version constraints) and the expositions (declared
    capabilities). ``None`` when the manifest cannot be read at all (e.g. a
    syntax-level ``InstalledInvalid``).
    """

    model_config = ConfigDict(frozen=True)

    description: str | None = None
    author: str | None = None
    license: str | None = None
    homepage: str | None = None
    execution_mode: str | None = None
    orbit_min: str | None = None
    orbit_max: str | None = None
    sdk_min: str | None = None
    capabilities: list[CapabilityMetadataModel] = Field(default_factory=list)
    recommended_permissions: list[str] = Field(default_factory=list)
    recommended_tools: list[str] = Field(default_factory=list)
    config_schema_path: str | None = None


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


class HealthLimitsModel(BaseModel):
    """Honest in-process limits of the supervision (MON-005, ARCH-007)."""

    model_config = ConfigDict(frozen=True)

    mode: str = "in-process"
    best_effort: bool = True
    notes: list[str] = Field(default_factory=list)
    subprocess_recommended: bool = True


class GlobalHealthSummaryModel(BaseModel):
    """Aggregated HealthMonitor summary carried by ``GET /api/core/health``."""

    model_config = ConfigDict(frozen=True)

    plugins_tracked: int = 0
    healthy: int = 0
    degraded: int = 0
    failed: int = 0
    incidents_total: int = 0
    limits: HealthLimitsModel = Field(default_factory=HealthLimitsModel)


class GlobalHealthResponse(BaseModel):
    """``GET /api/core/health`` — extended health report (prompt 04-04).

    Backward compatible with the minimal report of 01-02 (``status`` +
    ``components``); adds the plugin census, the uptime and the ISO 8601 UTC
    timestamp (TIME-001). ``plugins_by_state`` is ``None`` when the plugin
    system is not wired yet (Orbit is responsive before it, GLOB-004).
    ``health`` (prompt 10-01) is the HealthMonitor summary, ``None`` when the
    monitor is not wired.
    """

    model_config = ConfigDict(frozen=True)

    status: str
    components: list[ComponentHealthModel]
    plugins_by_state: dict[str, int] | None = None
    plugin_total: int | None = None
    uptime_seconds: float
    timestamp: str
    health: GlobalHealthSummaryModel | None = None
    # Prompt 12-04 (arch. 18 §1): the Core and SDK versions are part of the
    # discovery surface. Optional with a default so the response stays
    # backward compatible with the 01-02 minimal report.
    core_version: str | None = None
    sdk_version: str | None = None


class CoreVersionResponse(BaseModel):
    """``GET /api/core/version`` — the versions this Core ships with.

    Discovery surface of the four SemVer families (arch. 18 §1, DEC-P10):
    the Core itself, the SDK contract it provides, and the manifest format
    versions it still reads (COMPAT-005). Plugin and capability versions are
    per-artifact and visible in their own registries.
    """

    model_config = ConfigDict(frozen=True)

    core_version: str
    sdk_version: str
    api_versions: list[int]


class HealthPolicyModel(BaseModel):
    """Effective ``HealthPolicy`` of one plugin (arch. 16 §3, UI 10-02)."""

    model_config = ConfigDict(frozen=True)

    heartbeat_interval: float
    check_interval: float
    miss_tolerance: int
    on_degraded: str
    on_failure: str
    restart_backoff: float
    restart_backoff_max: float
    max_consecutive_failures: int
    configured: bool = False


class HealthIncidentModel(BaseModel):
    """One persisted incident (arch. 16 §8) — never a raw stack (ERR-003)."""

    model_config = ConfigDict(frozen=True)

    incident_id: str
    timestamp: str
    plugin_id: str
    kind: str
    severity: str
    cause: str
    details: dict[str, Any] = Field(default_factory=dict)
    invocation_id: str | None = None
    action: str | None = None
    result: str | None = None
    consecutive_failures: int = 0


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
    # --- Prompt 10-01: HealthMonitor projection (optional: absent when the
    # --- monitor is not wired, so the 04-04 contract stays valid).
    cause: str | None = None
    consecutive_failures: int = 0
    policy: HealthPolicyModel | None = None
    incidents: list[HealthIncidentModel] = Field(default_factory=list)
    limits: HealthLimitsModel | None = None


class HealthIncidentListResponse(BaseModel):
    """``GET /api/core/health/incidents`` (prompt 10-02): newest-first
    incidents across plugins, filterable and bounded (arch. 16 §8).

    ``total`` is the number of incidents matching the filters, possibly
    greater than ``len(items)`` (``limit``). Every cause is already
    sanitised: no raw stack ever crosses this contract (ERR-003).
    """

    model_config = ConfigDict(frozen=True)

    items: list[HealthIncidentModel] = Field(default_factory=list)
    total: int = 0
    limits: HealthLimitsModel | None = None


class PluginHealthOverviewModel(BaseModel):
    """One plugin line of the monitoring side panel (prompt 10-02).

    ``status`` is the HealthMonitor level (``healthy``/``degraded``/``failed``)
    or ``None`` when the read failed: the UI then shows the canonical
    ``unknown`` indicator with the precise ``error`` tooltip (EMPTY-007) instead
    of an empty line. ``policy`` is the effective policy, ``last_transition``
    the registry timestamp of the last lifecycle change.
    """

    model_config = ConfigDict(frozen=True)

    plugin_id: str
    state: PluginState
    status: str | None = None
    cause: str | None = None
    consecutive_failures: int = 0
    restart_attempts: int = 0
    policy: HealthPolicyModel | None = None
    last_transition: str | None = None
    last_incident_at: str | None = None
    error: str | None = None


class PluginHealthOverviewListResponse(BaseModel):
    """``GET /api/core/health/plugins`` (prompt 10-02): health of every
    registered plugin in one bounded read (no N+1 from the UI)."""

    model_config = ConfigDict(frozen=True)

    items: list[PluginHealthOverviewModel] = Field(default_factory=list)
    limits: HealthLimitsModel | None = None


# -------------------------------------------------------------------- logs ---
#
# Read-only projections of the structured JSONL logs written by the
# LoggingSystem (01-05, arch. 03 §6 / ui 12). This is a diagnostic view:
# logs are NOT the AuditLog (CUI-1205/PERM-007). The source identity is
# derived Core-side from the logger namespace and is never taken from a
# plugin-supplied field (CUI-1202).


class LogEntryModel(BaseModel):
    """One log line exposed by ``GET /api/core/logs`` (CUI-1201/1202)."""

    model_config = ConfigDict(frozen=True)

    id: str
    ts: str
    level: str
    logger: str
    source: str
    plugin_id: str | None = None
    message: str
    correlation: dict[str, str] = Field(default_factory=dict)
    fields: dict[str, Any] = Field(default_factory=dict)
    exception: str | None = None


class LogListResponse(BaseModel):
    """Paginated/filtered log projection (newest first by default)."""

    model_config = ConfigDict(frozen=True)

    items: list[LogEntryModel]
    total: int
    truncated: bool = False
    sources: list[str] = Field(default_factory=list)
    retention_days: int = 14


class LogSourcesResponse(BaseModel):
    """Known log sources for the filter (``core`` + installed plugins)."""

    model_config = ConfigDict(frozen=True)

    sources: list[str] = Field(default_factory=list)
    plugins: list[str] = Field(default_factory=list)


class AccessRequestModel(BaseModel):
    """One access request projected for the administration UI (prompt
    05-03 task 3, arch. 11 §4; ui 08 §4 — the decision modale semantics:
    CUI-803/CUI-804). Data only — the decision itself is taken through the
    dedicated ``grant``/``reject`` endpoints."""

    model_config = ConfigDict(frozen=True)

    request_id: str
    consumer: str
    capability: str
    reason: str
    state: str
    created_at: str
    updated_at: str
    decided_at: str | None = None
    decided_by: str | None = None
    grant_id: str | None = None


class AccessRequestListResponse(BaseModel):
    """``GET /api/core/permissions/requests`` — the access requests, with
    the pending ones first in the UI (ui 08 §2 tab "Demandes en attente")."""

    model_config = ConfigDict(frozen=True)

    items: list[AccessRequestModel]
    total: int


class AccessRequestDecisionResponse(BaseModel):
    """``POST /api/core/permissions/requests/{id}/grant|reject`` — the
    updated request (CUI-804: both outcomes journalised and the consumer
    notified; a granted request carries the created ``grant_id``)."""

    model_config = ConfigDict(frozen=True)

    request: AccessRequestModel
    grant_id: str | None = None


# ----------------------------------------------------------------- grants ---
#
# Administration projections over the AuthorizationRegistry (arch. 12 §6 —
# the UI/CLI surface consumed by the permissions page, prompt 05-04; ui 08
# §2/§3). Read/write only through the dedicated endpoints — the UI never
# applies a permission effect itself (CUI-806/CUI-1701).


class GrantModel(BaseModel):
    """One grant projected for the permissions page (ui 08 §2/§3).

    ``state`` is the registry state (``active``/``suspended``/``revoked``);
    the UI renders ``suspended`` as ``offline`` with an explanation and
    ``revoked`` as ``cancelled`` with the revocation timestamp (CUI-801) —
    the projection itself never renames a state.
    """

    model_config = ConfigDict(frozen=True)

    grant_id: str
    consumer: str
    provider: str
    capability: str
    scope: dict[str, Any] = Field(default_factory=dict)
    state: str
    granted_by: str
    granted_at: str
    reason: str
    suspended_at: str | None = None
    restored_at: str | None = None
    revoked_at: str | None = None
    updated_at: str | None = None


class GrantListResponse(BaseModel):
    """``GET /api/core/permissions/grants`` — every grant in every state
    (CUI-801: a suspended or revoked grant is never removed from the list)."""

    model_config = ConfigDict(frozen=True)

    items: list[GrantModel]
    total: int


class GrantCreateRequest(BaseModel):
    """Body of ``POST /api/core/permissions/grants`` — the spontaneous
    grant of the modal (CUI-803) or the applied form of a request decision.
    The capability must be a canonical reference; the consumer is a
    principal (``plugin:<id>``, ``mcp-client:<name>``, ``user``…).

    ``dangerous_confirmed`` carries the **server-checked** confirmation of
    the reinforced dialogue (prompt 06-03, CUI-604/CONFIRM-002): a grant on
    a tool flagged ``risk: dangerous`` is refused — and journalised —
    without it (CUI-1701: the UI dialogue is never the protection).
    """

    model_config = ConfigDict(frozen=True)

    consumer: str
    capability: str
    reason: str = ""
    scope: dict[str, Any] = Field(default_factory=dict)
    dangerous_confirmed: bool = False


class GrantDecisionRequest(BaseModel):
    """Optional body of ``POST /api/core/permissions/requests/{id}/grant``
    (prompt 06-03): the same server-checked ``dangerous`` confirmation as
    :class:`GrantCreateRequest`, applied to the request-decision branch of
    CUI-804 — the request capability is a dangerous tool."""

    model_config = ConfigDict(frozen=True)

    dangerous_confirmed: bool = False


class GrantMutationResponse(BaseModel):
    """``POST …/grants`` and ``POST …/grants/{id}/revoke`` — the updated
    grant (the UI applies the state change inline + toast, STATE-004)."""

    model_config = ConfigDict(frozen=True)

    grant: GrantModel


class ApiKeyModel(BaseModel):
    """One named external API key projected for the gateway page (07-03,
    ui 09 §6). The secret is **never** part of this projection: only its
    metadata and state are readable after creation."""

    model_config = ConfigDict(frozen=True)

    key_id: str
    name: str
    principal: str
    state: str
    created_at: str
    created_by: str
    last_used_at: str | None = None
    revoked_at: str | None = None
    revoked_by: str | None = None


class ApiKeyListResponse(BaseModel):
    """``GET /api/core/api-keys`` — every key in every state (a revoked key
    is never removed from the history, prompt 07-02 §12)."""

    model_config = ConfigDict(frozen=True)

    items: list[ApiKeyModel]
    total: int


class ApiKeyCreateRequest(BaseModel):
    """Body of ``POST /api/core/api-keys`` — the human creation of one
    named key (CUI-905: a confirmed, auditable write)."""

    model_config = ConfigDict(frozen=True)

    name: str


class ApiKeyCreatedResponse(ApiKeyModel):
    """``POST /api/core/api-keys`` — the metadata **plus the secret**, shown
    exactly once (it is never stored in clear and never returned again)."""

    secret: str


class AdminCapabilityModel(BaseModel):
    """One active capability of the inventory (discovery layer, CAP-001)
    feeding the modal select — availability only, never an authorization."""

    model_config = ConfigDict(frozen=True)

    ref: str
    kind: str
    provider_id: str
    name: str
    major: int
    version: str | None = None
    description: str = ""
    status: str
    #: Tool risk marker (arch. 14 §2 — CUI-604): ``safe``/``effectful``/
    #: ``dangerous`` for a registered tool (prompt 06-01), ``None``
    #: otherwise (no tool metadata: the generic kinds, or the tool surface
    #: not wired in this deployment).
    risk: str | None = None


class AdminCapabilityListResponse(BaseModel):
    """``GET /api/core/permissions/capabilities`` — the active inventory."""

    model_config = ConfigDict(frozen=True)

    items: list[AdminCapabilityModel]
    total: int


class ToolRecommendationModel(BaseModel):
    """One manifest ``recommends.tools`` suggestion (prompt 06-01 task 5,
    arch. 14 §4, CUI-506).

    A suggestion **creates no right** (PERM-002, ARCH-004): the row states
    whether the tool is currently registered, its declared contract and
    this plugin's current authorization state; the effective activation is
    the human decision taken through the grants endpoints.
    """

    model_config = ConfigDict(frozen=True)

    ref: str
    provider: str = ""
    name: str
    registered: bool
    description: str = ""
    risk: str | None = None
    authorization_state: str


class ToolRecommendationGroupModel(BaseModel):
    """The recommendations of one plugin (its manifest ``recommends.tools``
    projected with the live registry/authorization state)."""

    model_config = ConfigDict(frozen=True)

    plugin_id: str
    plugin_name: str
    state: str
    tools: list[ToolRecommendationModel] = Field(default_factory=list)


class ToolRecommendationsResponse(BaseModel):
    """``GET /api/core/tools/recommendations`` — the activation suggestions
    of every plugin (optional ``plugin_id`` filter), for the decision screen
    of prompt 06-03."""

    model_config = ConfigDict(frozen=True)

    items: list[ToolRecommendationGroupModel]
    total: int


# ------------------------------------------------------------------ tools ---
#
# Administration projections of the tools catalogue and detail (prompt 06-03,
# arch. 14 §2/§4, ui 06 CUI-601..603): the tool-specific contract fields
# (risk, forced audit, default timeout) projected with the generic
# availability/access semantics of the capabilities catalogue. Discovery is
# still never an authorization (ARCH-004, CUI-104): the write surfaces stay
# the grants endpoints of prompt 05-04.


class ToolProviderModel(BaseModel):
    """Provider projection of one tool (CUI-601: ``core`` is the distinct
    virtual provider of the native tools, DEC-P12)."""

    model_config = ConfigDict(frozen=True)

    plugin_id: str
    plugin_name: str | None = None
    plugin_state: str
    #: ``True`` for the virtual provider ``core`` (DEC-P12) — the UI renders
    #: its distinct badge and never links to a plugin detail.
    is_core: bool = False


class ToolCatalogItem(BaseModel):
    """One row of ``GET /api/core/tools`` (ui 06 §2, CUI-601/602).

    One line per major version (the canonical ref includes ``@major``). The
    availability follows the CUI-602 semantics: a tool whose provider is
    stopping/stopped renders ``withdrawn`` — never an active ghost.
    """

    model_config = ConfigDict(frozen=True)

    ref: str
    name: str
    provider: ToolProviderModel
    major: int
    version: str | None = None
    description: str = ""
    #: ``safe`` / ``effectful`` / ``dangerous`` (arch. 14 §2); ``None`` when
    #: the tool-specific metadata is not wired in this deployment.
    risk: str | None = None
    #: Forced to ``True`` for ``dangerous`` (TOOL-002).
    audited: bool = False
    idempotent: bool = False
    timeout_default: float = 10.0
    availability: CapabilityAvailabilityModel
    access: CapabilityAccessModel


class ToolCatalogResponse(BaseModel):
    """``GET /api/core/tools`` — the tools catalogue projection."""

    model_config = ConfigDict(frozen=True)

    items: list[ToolCatalogItem]
    total: int


class ToolInvocationStampModel(BaseModel):
    """The most recent audited usage of one consumer on one tool (CUI-603
    « Dernier usage »): read-only AuditLog projection, never copied."""

    model_config = ConfigDict(frozen=True)

    ts: str
    result: str
    invocation_id: str | None = None
    action: str


class ToolConsumerModel(BaseModel):
    """One consumer row of the tool detail « Accès par consommateur »
    (CUI-603/CUI-104).

    ``state`` is ``granted`` / ``request_pending`` / ``not_authorized`` —
    the authorization axis, always distinct from the availability axis.
    ``last_invocation`` is the latest audit stamp of this consumer on the
    tool (``access.granted``/``access.denied`` at every check, plus
    ``tool.invoked`` for an audited tool).
    """

    model_config = ConfigDict(frozen=True)

    consumer: str
    state: str
    grant_id: str | None = None
    granted_at: str | None = None
    granted_by: str | None = None
    request_id: str | None = None
    reason: str | None = None
    requested_at: str | None = None
    last_invocation: ToolInvocationStampModel | None = None


class ToolDetailModel(BaseModel):
    """``GET /api/core/tools/{ref}`` detail (ui 06 §3, CUI-603/604).

    The consumers union: grants (any state), access requests, audited
    invokers and the known **active plugin consumers** (the doc's
    « consommateurs actifs connus » — every active plugin is a legitimate
    grant candidate). ``mcp-client:*`` principals appear as soon as they
    exist (grants/requests/audit), without any special-casing.
    """

    model_config = ConfigDict(frozen=True)

    ref: str
    name: str
    provider: ToolProviderModel
    major: int
    version: str | None = None
    description: str = ""
    risk: str | None = None
    audited: bool = False
    idempotent: bool = False
    timeout_default: float = 10.0
    availability: CapabilityAvailabilityModel
    access: CapabilityAccessModel
    consumers: list[ToolConsumerModel] = Field(default_factory=list)
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    registered_at: str | None = None
    updated_at: str | None = None


class PermissionCheckResponse(BaseModel):
    """``GET /api/core/permissions/check`` — the no-cache consultation of
    the PermissionManager (CUI-317: the Core revalidates, the UI only
    reflects). A consultation is never audited (prompt 05-02)."""

    model_config = ConfigDict(frozen=True)

    allowed: bool
    cause: str
    reason: str = ""
    consumer: str
    capability: str


class AuditEntryModel(BaseModel):
    """One AuditLog entry projected read-only for the history tab
    (arch. 12 §7 shape; CUI-805 — no edit, no deletion)."""

    model_config = ConfigDict(frozen=True)

    entry_id: str
    ts: str
    principal: str
    object: str
    action: str
    result: str
    request_id: str | None = None
    invocation_id: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


# ------------------------------------------------------------- capabilities ---
#
# Read-only administration projections over the CapabilityRegistry +
# AuthorizationRegistry + AccessRequestRegistry (prompt 04-09, arch. 11
# §1/§4/§6, ui 07): the /capabilities page. Discovery only (ARCH-004,
# CUI-104/CUI-701) — no decision, no mutation, no capability registration.
# The authorization truth stays in the permission registries (05-01/05-02).


class CapabilityConsumerModel(BaseModel):
    """One consumer projection for a capability detail (CUI-703).

    ``state`` is one of ``granted`` / ``not_authorized`` / ``request_pending``
    (ui 07 §3). A pending request carries its ``reason`` (CAP-003) and its
    ``request_id`` so the UI can open the 05-04 decision flow.
    """

    model_config = ConfigDict(frozen=True)

    consumer: str
    state: str
    grant_id: str | None = None
    granted_at: str | None = None
    granted_by: str | None = None
    request_id: str | None = None
    reason: str | None = None
    requested_at: str | None = None


class CapabilityAccessModel(BaseModel):
    """Access summary of a capability (CUI-701): grants active vs pending
    demandeurs. Discovery != authorization remains explicit in the UI."""

    model_config = ConfigDict(frozen=True)

    grants_active: int
    requests_pending: int


class CapabilityProviderModel(BaseModel):
    """Provider projection (CUI-704): verified identity + registry state."""

    model_config = ConfigDict(frozen=True)

    plugin_id: str
    plugin_name: str | None = None
    plugin_state: str


class CapabilityAvailabilityModel(BaseModel):
    """Availability aligned on the provider lifecycle (CUI-704, arch. 11 §6).

    ``status`` is the inventory status (available/paused/stopping) when the
    capability is still registered; ``provider_state`` is the provider
    plugin state from the PluginRegistry (truth for pause/stop/uninstall).
    """

    model_config = ConfigDict(frozen=True)

    status: str
    label: str
    reason: str | None = None
    updated_at: str | None = None
    provider_state: str


class AdminCapabilityCatalogItem(BaseModel):
    """One row of ``GET /api/core/capabilities`` (CUI-701..705).

    One line per major version (CUI-705): the canonical ref includes ``@major``.
    """

    model_config = ConfigDict(frozen=True)

    ref: str
    kind: str
    provider: CapabilityProviderModel
    name: str
    major: int
    version: str | None = None
    description: str = ""
    availability: CapabilityAvailabilityModel
    access: CapabilityAccessModel


class AdminCapabilityCatalogResponse(BaseModel):
    """``GET /api/core/capabilities`` — capability catalogue projection."""

    model_config = ConfigDict(frozen=True)

    items: list[AdminCapabilityCatalogItem]
    total: int


class CapabilityDetailModel(BaseModel):
    """``GET /api/core/capabilities/{ref}`` detail (ui 07 §3, CUI-703/704)."""

    model_config = ConfigDict(frozen=True)

    ref: str
    kind: str
    provider: CapabilityProviderModel
    name: str
    major: int
    version: str | None = None
    description: str = ""
    availability: CapabilityAvailabilityModel
    access: CapabilityAccessModel
    consumers: list[CapabilityConsumerModel] = Field(default_factory=list)
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    idempotent: bool = False
    registered_at: str | None = None
    updated_at: str | None = None


class AuditListResponse(BaseModel):
    """``GET /api/core/permissions/audit`` — the authorization-domain
    entries of the AuditLog (append-only, read-only projection)."""

    model_config = ConfigDict(frozen=True)

    items: list[AuditEntryModel]
    total: int


# ------------------------------------------------------ configuration (04-11) ---
#
# The settings page (ui 14, CUI-1401..1405) consumes a *validated* projection
# of the global configuration. The ConfigurationManager stays the single
# reader/validator (CFG-001/CFG-002); the Core API only relays its active
# configuration and, on update, writes the file through the writer of
# prompt 04-11 before revalidating it. Secrets can never appear here: the
# schema has no secrets section (CFG-003).


class ConfigurationSnapshotResponse(BaseModel):
    """``GET /api/core/config`` — effective configuration + schema defaults.

    ``defaults`` feeds the CUI-1403 "default value" hint of every field;
    ``restart_required_fields`` lists the settings whose change only applies
    after a Core restart (server bind address, log level/retention, event
    buffer). The response never carries a secret (CFG-003/CUI-004).
    """

    model_config = ConfigDict(frozen=True)

    config: dict[str, Any]
    defaults: dict[str, Any]
    config_path: str
    schema_version: int
    restart_required_fields: list[str] = Field(default_factory=list)


class ConfigurationUpdateRequest(BaseModel):
    """Body of ``PUT /api/core/config``: the full validated configuration.

    The route validates it against :class:`~orbit.core.config.schema.OrbitConfig`
    (unknown keys and out-of-range values are refused, CFG-001) before the
    writer touches ``config/orbit.toml`` (never edited directly by the UI).
    """

    model_config = ConfigDict(frozen=True)

    config: dict[str, Any]


class ConfigurationUpdateResponse(BaseModel):
    """Result of a configuration save (CUI-1401, CFG-002)."""

    model_config = ConfigDict(frozen=True)

    config: dict[str, Any]
    changed: list[str] = Field(default_factory=list)
    restart_required: bool = False
    restart_required_fields: list[str] = Field(default_factory=list)
    config_path: str


class PluginConfigSnapshotResponse(BaseModel):
    """``GET /api/core/plugins/{id}/config`` (prompt 15-10).

    ``config`` is the effective configuration with every secret masked
    (``***``); ``schema`` and ``defaults`` come from the manifest;
    ``revision`` is the SHA-256 hex digest used by the optimistic save.
    """

    model_config = ConfigDict(frozen=True, populate_by_name=True)

    plugin_id: str
    config: dict[str, Any]
    revision: str
    schema_: dict[str, Any] | None = Field(default=None, alias="schema")
    defaults: dict[str, Any] = Field(default_factory=dict)
    source: str


class PluginConfigUpdateRequest(BaseModel):
    """Body of ``PUT /api/core/plugins/{id}/config``: a bounded patch and the
    revision it was computed from (optimistic concurrency)."""

    model_config = ConfigDict(frozen=True)

    patch: dict[str, Any]
    if_revision: str = Field(pattern=r"^[0-9a-f]{64}$")


class PluginConfigUpdateResponse(BaseModel):
    """Result of a plugin configuration save: revision + masked config."""

    model_config = ConfigDict(frozen=True)

    saved: bool
    revision: str
    config: dict[str, Any]


class SystemInfoResponse(BaseModel):
    """``GET /api/core/system/info`` — read-only environment projection.

    Only non-secret, explicitly user-facing values (ui 14 §2): versions,
    Python/OS/architecture and the resolved Orbit directories. No token, no
    environment dump, no credential (SEC-004/CUI-004).
    """

    model_config = ConfigDict(frozen=True)

    core_version: str
    sdk_version: str
    python_version: str
    implementation: str
    platform: str
    architecture: str
    home: str
    plugins_dir: str
    config_path: str
    uptime_seconds: float
    restart_supported: bool


class SystemActionRequest(BaseModel):
    """Body of a system action (``POST /api/core/system/restart``).

    ``confirmed=True`` mirrors the double-confirmation rule of CONFIRM-001:
    the Core refuses an unconfirmed restart (the UI dialogue sets it).
    """

    model_config = ConfigDict(frozen=True)

    confirmed: bool = False


class RestartResponse(BaseModel):
    """``POST /api/core/system/restart`` acceptance.

    ``mode`` documents *how* the restart is executed (``process-reexec``:
    the CLI replaces its own process image after a graceful shutdown). The
    HTTP response is sent before the shutdown starts.
    """

    model_config = ConfigDict(frozen=True)

    accepted: bool
    mode: str
    message: str


class UpdateCheckResponse(BaseModel):
    """``POST /api/core/system/check-updates`` — honest update status.

    v1 ships no release channel: ``status`` is ``unavailable`` and
    ``latest_version`` is ``None`` (ARCH-007 honesty — never pretend an
    update was checked). The current version is always reported.
    """

    model_config = ConfigDict(frozen=True)

    checked: bool
    current_version: str
    latest_version: str | None = None
    update_available: bool = False
    status: str
    message: str


# ------------------------------------------------------------- MCP (08-03) ---
#
# Administration projection of the MCP gateway (prompt 08-03, ui 10): the
# two roles are kept in **distinct** collections (CUI-1001) and the secret
# envelope is metadata only (CUI-1003: presence and names, never a value).


class McpProviderModel(BaseModel):
    """The verified provider of one exposed MCP surface."""

    model_config = ConfigDict(frozen=True)

    plugin_id: str
    plugin_name: str | None = None
    plugin_state: str


class McpEntryModel(BaseModel):
    """One declared MCP object (tool, resource or prompt) of a provider."""

    model_config = ConfigDict(frozen=True)

    kind: str
    name: str
    ref: str
    version: str | None = None
    description: str = ""
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)


class McpGrantModel(BaseModel):
    """One grant attached to an MCP object (consumer, state, capability)."""

    model_config = ConfigDict(frozen=True)

    grant_id: str
    consumer: str
    capability: str
    state: str
    granted_at: str


class McpCallModel(BaseModel):
    """One recent audited MCP call (summary only, never a payload)."""

    model_config = ConfigDict(frozen=True)

    timestamp: str
    principal: str
    object: str
    result: str


class McpExposureModel(BaseModel):
    """One exposed MCP interface (a serving plugin aggregates its objects)."""

    model_config = ConfigDict(frozen=True)

    plugin_id: str
    provider: McpProviderModel
    status: str
    tools: int
    resources: int
    prompts: int


class McpExposureDetailModel(McpExposureModel):
    """Side-panel detail of one exposed interface (ui 10 §3)."""

    model_config = ConfigDict(frozen=True)

    entries: list[McpEntryModel] = Field(default_factory=list)
    grants: list[McpGrantModel] = Field(default_factory=list)
    recent_calls: list[McpCallModel] = Field(default_factory=list)


class McpServerModel(BaseModel):
    """One external MCP session consumed by a plugin (ui 10 §4)."""

    model_config = ConfigDict(frozen=True)

    plugin_id: str
    plugin_name: str | None = None
    plugin_state: str
    session_id: str
    server: str
    transport: str
    command: list[str] = Field(default_factory=list)
    #: Names of the transmitted environment variables only (CUI-1003).
    env_keys: list[str] = Field(default_factory=list)
    env_updated_at: str | None = None
    state: str
    attempts: int = 0
    max_attempts: int = 0
    pid: int | None = None
    uptime_seconds: float | None = None
    tools: list[str] | None = None
    last_error: str | None = None
    permission: str | None = None
    errors_24h: int = 0


class McpClientTokenModel(BaseModel):
    """Token envelope of one MCP client (OQ-05).

    v1 only ships the stdio loopback transport: there is no per-client
    token, so ``present`` is false and no value ever crosses the API. The
    mask is the only representation a future HTTP token may expose.
    """

    model_config = ConfigDict(frozen=True)

    present: bool
    masked: str | None = None
    revocable: bool


class McpClientModel(BaseModel):
    """One ``mcp-client:<name>`` principal (ui 10 §5)."""

    model_config = ConfigDict(frozen=True)

    name: str
    principal: str
    transport: str
    token: McpClientTokenModel
    grants_active: int
    grants_total: int
    last_used: str | None = None
    state: str


class McpErrorModel(BaseModel):
    """One aggregated MCP error with its arch. 13 §7 mapping (ui 10 §6)."""

    model_config = ConfigDict(frozen=True)

    timestamp: str
    principal: str
    plugin_id: str | None = None
    server: str | None = None
    session_id: str | None = None
    mcp_error: str | None = None
    orbit_code: str
    result: str
    message: str


class McpOverviewResponse(BaseModel):
    """``GET /api/core/mcp``: the whole /mcp page in one read."""

    model_config = ConfigDict(frozen=True)

    gateway_state: str
    exposure: list[McpExposureModel] = Field(default_factory=list)
    servers: list[McpServerModel] = Field(default_factory=list)
    clients: list[McpClientModel] = Field(default_factory=list)
    errors: list[McpErrorModel] = Field(default_factory=list)


class McpSessionActionResponse(BaseModel):
    """Result of a confirmed session action (stop or reconnect)."""

    model_config = ConfigDict(frozen=True)

    plugin_id: str
    session_id: str
    action: str
    state: str
    request_id: str


class McpClientRevokeResponse(BaseModel):
    """Result of a confirmed client-access revocation (CUI-1006)."""

    model_config = ConfigDict(frozen=True)

    client: McpClientModel
    revoked_grants: int
    request_id: str


# ------------------------------------------------------- notifications (09-01) ---


class NotificationActionModel(BaseModel):
    """One action of an interactive request (ui 13 §1)."""

    model_config = ConfigDict(frozen=True)

    id: str
    label: str
    style: str = "neutral"


class NotificationModel(BaseModel):
    """Projection of one persisted notification (ui 13 §1, prompt 09-01).

    ``title``/``body`` are plain-text data (CUI-1302): the UI renders them as
    text, never as markup. ``source`` is the verified origin and ``channels``
    the priority-derived presentation decision (CUI-1306).
    """

    model_config = ConfigDict(frozen=True)

    id: str
    source: str
    category: str
    level: str
    priority: str
    title: str
    body: str = ""
    actions: list[NotificationActionModel] = Field(default_factory=list)
    request_state: str | None = None
    context: dict[str, Any] = Field(default_factory=dict)
    read: bool
    created_at: str
    read_at: str | None = None
    answered_at: str | None = None
    answered_by: str | None = None
    expires_at: str | None = None
    channels: list[str] = Field(default_factory=list)
    aggregation_key: str | None = None
    aggregation_count: int = 1
    aggregation_started_at: str | None = None


class NotificationListResponse(BaseModel):
    """Paginated notification list + the live counters (CUI-1303)."""

    model_config = ConfigDict(frozen=True)

    items: list[NotificationModel]
    next_cursor: str | None = None
    unread_count: int = 0
    pending_critical_requests: int = 0


class NotificationReadResponse(BaseModel):
    """One notification marked read and the updated unread counter."""

    model_config = ConfigDict(frozen=True)

    notification: NotificationModel
    unread_count: int


class NotificationBulkReadResponse(BaseModel):
    """Global "mark all read" result: newly read ids + unread counter."""

    model_config = ConfigDict(frozen=True)

    marked: list[str]
    unread_count: int


class NotificationCountersResponse(BaseModel):
    """Unread bell badge and pending critical requests (CUI-1303)."""

    model_config = ConfigDict(frozen=True)

    unread_count: int
    pending_critical_requests: int


# --------------------------------------------------- action requests (09-02) ---


class ActionRequestModel(BaseModel):
    """Lifecycle projection of one action request (ui 13 §4/§5, prompt 09-02).

    ``state`` is the persisted request state; ``action_id``/``answered_at``/
    ``answered_by`` form the decision history (CUI-1311). ``target_valid`` and
    ``target_error`` say whether the navigation reference may ever be followed
    (CUI-1317). ``relay_state`` proves the response was delivered to the
    emitter or is still queued for its next activation.
    """

    model_config = ConfigDict(frozen=True)

    request_id: str
    source: str
    state: str
    action_id: str | None = None
    context: dict[str, Any] = Field(default_factory=dict)
    target_valid: bool = False
    target_error: str | None = None
    created_at: str
    expires_at: str | None = None
    answered_at: str | None = None
    answered_by: str | None = None
    resolved_at: str | None = None
    relay_state: str = "pending"
    relayed_at: str | None = None
    notification: NotificationModel | None = None
    target: dict[str, Any] | None = None


class ActionRequestListResponse(BaseModel):
    """Action requests filtered by state (CUI-1305/1311)."""

    model_config = ConfigDict(frozen=True)

    items: list[ActionRequestModel]


class ActionRequestResponse(BaseModel):
    """One answer/cancellation: the recorded request and its effects.

    ``changed`` is ``False`` for an idempotent repeat (CUI-1309);
    ``relayed`` tells whether the response reached the emitter now or stays
    queued for its next activation.
    """

    model_config = ConfigDict(frozen=True)

    request: ActionRequestModel
    changed: bool
    relayed: bool = False


class ActionRequestRespondBody(BaseModel):
    """Human answer: one declared action id and the accept/reject decision."""

    model_config = ConfigDict(frozen=True)

    action_id: str
    decision: str = "accepted"
    answered_by: str = "user"
