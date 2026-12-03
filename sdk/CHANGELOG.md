# Changelog — orbit-sdk

Format: [Keep a Changelog](https://keepachangelog.com/) — versioning:
[SemVer 2.0.0](https://semver.org/) (DEC-P10, SDK-005, arch. 18 §2.1).

## [1.2.0] — 2026-12-03 (prompt 05-03)

Backward-compatible MINOR (DEC-P10, arch. 18 §2.1): the **consumption** side
of arch. 07 §3.7 and arch. 12 §6 — discovery, access requests and
consultation of one's own grants. Access requests are **non-blocking**
(CAP-003) and persisted in the Core; only a human decision through the Core
administration (API admin, prompt 05-03 task 4) turns a request into a grant
(PERM-002, ARCH-004).

### Added

- `ctx.capabilities.discover()` — synchronous and `discover_async()`
  variants: the active capabilities visible to the calling plugin, each as a
  `CapabilityDescription` (reference, name, kind, description, versions) with
  the **authorization state** of the plugin for it
  (`AuthorizationState`: `authorized`, `pending_request`, `rejected`,
  `not_authorized`). A pure consultation (ARCH-004): it creates and audits
  nothing.
- `ctx.capabilities.request_access(capability, reason)` (and
  `request_access_async()`) — creates or refreshes a persisted access
  request in the Core and returns the `AccessRequest` view
  (`request_id`, `capability`, `state`, timestamps). Non-blocking: the call
  never waits for a decision (CAP-003). A second request on the same
  (capability, plugin) pair while one is pending refreshes the reason and
  returns the existing request.
- `ctx.capabilities.is_authorized(capability)` (and
  `is_authorized_async()`) — point-in-time consultation (CAP-005, never a
  token), creates and audits nothing.
- `ctx.permissions` — new `PluginContext` surface (arch. 07 §3.9, arch. 12
  §6): `my_grants()` (the grants of the calling plugin, as `GrantView`s —
  the principal is the Core-verified identity, PERM-004: no identity
  parameter is accepted), `is_authorized()` (same consultation as above)
  and `request()` (alias of `ctx.capabilities.request_access`). Strictly
  read-side (SDK-004, DEC-V11): no create, no revoke, no self-attribution.
- Host-side protocol `PermissionsProvider` (private module `orbit.sdk._host`)
  and the `permissions` field of `SdkProviders` (default `None`: the proxy
  raises `CapabilityUnavailable` when not wired), plus the three new
  abstract methods of `CapabilitiesProvider` (`discover_capabilities`,
  `request_access`, `is_authorized`).

## [1.1.0] — 2026-11-30 (prompt 05-01)

Backward-compatible MINOR (DEC-P10, arch. 18 §2.1): the capability
**exposure** side of arch. 07 §3.7. The consumption side
(``discover``/``invoke``/``request_access``/``is_authorized``) arrives with
the PermissionManager (prompt 05-02).

### Added

- `ctx.capabilities.expose(definition, handler)` — registers one capability
  during `on_initialize` only (arch. 06 §3.1); the Core derives the
  reference from the **verified** plugin identity (`PERM-004`), records the
  reversible registration in the activation ledger and withdraws the
  capability **before** `on_stop` (`LC-006`). Returns the canonical
  reference `<kind>:<plugin-id>:<name>@<major>`.
- `CapabilityDefinition` — declared contract of a capability (kind
  `api`/`tool`/`mcp`/`generic`, name, full SemVer — major part of the
  identity, COMPAT-003 —, description, input/output JSON Schemas,
  `idempotent`). Declaring a `provider` is rejected (`PERM-004`).
- Canonical error `CapabilityExposeError` (late exposure, malformed
  definition, declared provider, double registration of the same
  reference).
- Host-side protocol `CapabilitiesProvider` (private module `orbit.sdk._host`)
  and the `capabilities` field of `SdkProviders` (default `None`: the proxy
  raises `CapabilityUnavailable` when not wired).

## [1.0.0] — 2026-11-29 (prompt 03-01)

Initial public contract of `orbit.sdk`, the single door between a plugin and
the Core (ARCH-002). Constructed by the Core at Initialize, invalidated at
Destroy (SDK-002: every later call raises `PluginUnloadedError`).

### Added

- `PluginContext` — Core-emitted, read-only identity (`plugin_id`,
  `plugin_version`, `instance_id` unique per activation, `sdk_version`;
  SDK-001, DEC-P08) and the six v1 service sub-contexts:
  - `logger` — correlated logging, `plugin_id`/`invocation_id` injected by
    the proxy (arch. 03 §6);
  - `config` — merged values (manifest defaults < plugin file < global
    overrides), schema-validated; `get`, `value`, `on_change` (CFG-001/002);
  - `storage` — document/KV (get/set/delete/query), atomic `transaction`,
    `blobs()` and `tmp()`; isolated to the plugin space (STOR-001..004);
  - `resources` — sandboxed read-only access to `assets/` (STRUCT-003) and
    the i18n catalogue `resources.i18n.t()` — externalised keys, plurals,
    placeholders (I18N-001, AUD-023);
  - `events` — `publish`/`subscribe` through the Core bus (CORE-005).
    **Temporary authorization perimeter**: the plugin namespace
    `event.<id>.*` only; the full PermissionManager model arrives in phase
    05 and WILL change this behavior (marked in code and docs);
  - `lifecycle` — inventoried `create_task`, `spawn_thread`,
    `on_state_change`, `set_health`, `inventory_snapshot` (PLUGIN-CLS-004,
    designed for the phase-10 HealthMonitor).
- Canonical errors (arch. 07 §7): `SdkError` base + `PermissionDenied`,
  `CapabilityNotFound`, `CapabilityUnavailable`, `OperationTimeout`,
  `PluginUnloadedError`, `QuotaExceeded`.
- `OrbitPlugin` protocol, `ConfigChange`, `Event`, `StateChange`,
  `HealthReport`, `Page`, `ThreadHandle`, `TaskInventory`, `Unsubscribe`.
- Every blocking method exists in sync and async variants (SDK-003; async
  recommended in the loop, DEC-P02). A sync call detected **on** the loop
  is offloaded with the configured timeout (detection + encadrement).

### Not included (trajectory — backward-compatible MINORs, DEC-P10)

The following `PluginContext` surfaces are **absent from 1.0 by design** and
will be added in future MINOR versions (an addition is never breaking):

| Surface | Arrives with |
|---|---|
| `ctx.api` | phase 07 (API gateway, arch. 10) |
| `ctx.tools` | phase 06 (tools, arch. 14) |
| `ctx.mcp` | phase 08 (MCP gateway, arch. 13) |
| `ctx.capabilities` | phase 05 (capability system, arch. 11; contract format per `prompts/reports/interface-contracts-design.md`) |
| `ctx.permissions` | **delivered in 1.2.0** (prompt 05-03 — permission consultation and access requests, arch. 07 §3.9, arch. 12 §6) |
| `ctx.ui` | phase 03-02 (UI bridge, design-system component API) |
| `ctx.secrets` | phase 11 (OQ-07/DEC-V25 — **absence is a decision**, not an omission) |

[1.0.0]: https://example.invalid/orbit/releases/sdk-1.0.0
