# Changelog — orbit-sdk

Format: [Keep a Changelog](https://keepachangelog.com/) — versioning:
[SemVer 2.0.0](https://semver.org/) (DEC-P10, SDK-005, arch. 18 §2.1).

## [1.9.0] — 2026-12-12 (prompt 11-01)

Backward-compatible MINOR (DEC-P10, arch. 18 §2.1): security hardening of
the secret surface (SEC-004, OQ-07/DEC-V25).

### Added

- `ctx.secrets.get_secret(name) -> SecretValue | None` — read one secret as
  a dedicated type whose textual representation is masked by default
  (`str`, `repr` and f-strings print `[REDACTED]`; only `.reveal()` returns
  the clear value). `ctx.secrets.get` is unchanged.

### Fixed

- `SECRETS_VERSION`, `SecretsAccess` (and now `SecretValue`) are actually
  exported by `orbit.sdk`.

## [1.8.0] — 2026-12-12 (prompt 09-02)

Backward-compatible MINOR (DEC-P10, arch. 18 §2.1): the interactive action
requests of ui 13 §4/§5 (UI-EVOL-02).

### Added

- `ctx.ui.notify.request({ title, actions, body?, priority?, expires_at?,
  context?, level? }) -> request_id` — create one human action request. It is
  persisted by the Core `NotificationCenter`, the call is non-blocking
  (CAP-003 by analogy) and the plugin keeps running in degraded mode until the
  answer arrives. The Core never executes the chosen action (CUI-1308): it
  relays `request_id`/`action_id`/final state/timestamp to the emitter on its
  own event space `event.<plugin_id>.notification.request.resolved` (which it
  may subscribe to without a grant). Only one answer is valid (CUI-1309);
  expiration is Core-owned and relayed too (CUI-1312).
- `ctx.ui.notify.cancel(request_id)` — cancel a pending request of the
  **emitting** plugin only (CUI-1310); a foreign plugin is refused.

## [1.7.0] — 2026-12-11 (prompt 09-01)

Backward-compatible MINOR (DEC-P10, arch. 18 §2.1): the notification surface
of arch. 03 §1/§5 and ui 13 (UI-EVOL-01/02, UI-DEC-P06/P07).

### Added

- `ctx.ui.notify.toast(...)` / `ctx.ui.notify.push(...)` — emit a notification
  to the Core `NotificationCenter`: the Core injects the **verified** source
  (`plugin:<id>` or `core`), never accepted from the emitter (CUI-1301); the
  payload carries `category` (informative/interactive), `level`
  (info/success/warning/error), `priority` (low/normal/critical),
  `title`/`body` (plain text, CUI-1302), optional `actions`, `expires_at` and
  `context`. The channels are derived from the priority by the Core
  (CUI-1306) and carried on the notification. Rejections raise the canonical
  SDK errors; the aggregation and retention policies are Core-side.

## [1.6.0] — 2026-12-12 (prompt 08-02)

Backward-compatible MINOR (DEC-P10, arch. 18 §2.1): the MCP **consumption**
half of arch. 13 §4 and the encrypted secret store of arch. 07 §3.2 /
arch. 15 §5 (OQ-07/DEC-V25).

### Added

- `ctx.mcp.connect_external(spec)` — consume one external MCP server. The
  returned `McpClientSession` exposes `list_tools()`, `call_tool()` and the
  `connected`/`disconnected`/`reconnecting` state; both documented call
  styles work (`session = ...` and `await ...`). The Core authorizes
  `mcp:consume:external` (or `mcp:consume:<server>`) **before** any spawn,
  owns the subprocess with its rlimits and never shares it between plugins
  (MCP-CONS-001/002/004).
- `McpServerSpec` (name, transport, command, explicit env, timeouts,
  bounded reconnection, optional rlimits), `McpSessionState`,
  `McpClientSession`.
- `ctx.secrets` — encrypted secret store (`set`/`get`/`delete`): values are
  encrypted at rest in the plugin's data space, never in the manifest, the
  configuration or the logs (CFG-003, SEC-004). Keyring when available,
  Core-encrypted files otherwise (OQ-07/DEC-V25); rotation and global
  masking belong to 11-01.
- `SecretsAccess`, `SECRETS_VERSION = "1.0.0"`.

## [1.5.0] — 2026-12-12 (prompt 08-01)

Backward-compatible MINOR (DEC-P10, arch. 18 §2.1): the MCP exposure
surface of arch. 07 §3.7 and arch. 13. MCP is an adapter over the Orbit
capability system (MCP-001): a plugin declares MCP objects, the Core
aggregates them behind the single `orbit-mcp` identity (MCP-002) and the
authorization stays the same grant model.

### Added

- `ctx.mcp` — new `PluginContext` surface (registration only, during
  Initialize): `register_tool(definition, handler)`,
  `register_resource(definition, reader)` and
  `register_prompt(definition, renderer)`. Each inscription is exposed as a
  `kind: mcp` capability of the verified provider,
  `mcp:<plugin-id>:<tool|resource|prompt>.<name>@<major>` (PERM-004); the
  manifest declares it as `capabilities: [{kind: mcp, name: tool.<name>}]`
  (MANIFEST-001). The Core withdraws the entry before `on_stop` (LC-006).
  No grant mutation exists on the surface (SDK-004).
- `McpToolDefinition`, `McpResourceDefinition`, `McpPromptDefinition`,
  `McpPromptArgument` and the handler aliases `McpToolHandler`,
  `McpResourceReader`, `McpPromptRenderer`; `MCP_VERSION = "1.0.0"`.

## [1.4.0] — 2026-12-11 (prompt 07-01)

Backward-compatible MINOR (DEC-P10, arch. 18 §2.1): the API route
registration surface of arch. 07 §3.4 and arch. 10. One Core-owned HTTP
server (DEC-V07): a plugin declares handlers, the Core exposes them under
`/api/plugins/<plugin-id>/<api-name>/v<major><path>` — the framework only
ever knows the single generic pattern, the dispatch table is Core-side
(API-RT-001).

### Added

- `ctx.api` — new `PluginContext` surface (registration only; a route is
  consumed over HTTP or by another plugin through
  `ctx.capabilities.invoke` with the request envelope):
  - `register(method, path, handler, *, name, version="1.0.0", summary="",
    request_schema=None, response_schema=None)` (and only during
    Initialize — API-REG-001): attaches one route to an API surface — a
    capability of kind `api` referenced
    `api:<plugin-id>:<name>@<major>`. The Core stamps the verified
    identity (PERM-004), derives the reference, exposes the surface on
    the first route of `(name, major)` and records one reversible
    ledger entry per surface name — withdrawn **before** `on_stop`
    (LC-006), covering every major of the name (API-VER-001: `v1`/`v2`
    coexist, grants are per version). A route already taken on the same
    surface (method + path) is rejected (API-REG-002).
  - Paths are **relative** to the Core-owned prefix and validated
    SDK-side: a leading `/`, no `..` (prefix escape), no absolute URL,
    `{param}` template segments whole. The Core re-validates (defense in
    depth).
  - Optional JSON Schemas (draft 2020-12): the request body is
    validated by the Core **before** the handler runs (arch. 17 §4);
    without a declared schema the payload passes through directly
    (documented). A violating response body is a contained provider bug.
- `ApiRequest` / `ApiResponse` — the Orbit handler contract (DEC-P01:
  no framework type ever crosses the SDK boundary). A handler may also
  return any JSON-ready value (served as a `200` body).
- Canonical error `RouteError` (contained route-handler failure; at the
  HTTP boundary: `PLUGIN_ERROR` + `request_id`, never a raw exception —
  API-ERR-001/002).
- Host-side protocol `ApiProvider` (private module `orbit.sdk._host`)
  and the `api` field of `SdkProviders` (default `None`: the proxy
  raises `CapabilityUnavailable` when not wired).
- Subprocess plugins (API-IPC-001): route registration is relayed over
  the existing `registry/registerRoute` IPC method of `orbit.ipc/1`
  (kind `route`, descriptor carries the surface and route fields); the
  handler is invoked back through `invoke/call` by the Host Agent. A
  dead satellite process is reported as an unreachable provider (HTTP
  503, `CAPABILITY_UNAVAILABLE`).

### Notes

- The documented signature of arch. 07 §3.4 predates the `api-name` URL
  segment of arch. 10 §4: v1 therefore requires the `name` keyword (the
  surface identity) and accepts an optional `version`; both are
  additive keyword parameters (a MINOR under SDK-005).
- A route invocation by another plugin addresses the surface reference
  through `ctx.capabilities.invoke`, with a request envelope payload
  (`method`, `path`, `query`, `headers`, `body`); the same CORE-006
  sequence (identification → authorization → encadrement → audit) runs
  Core-side as for every capability.

## [1.3.0] — 2026-12-11 (prompt 06-01)

Backward-compatible MINOR (DEC-P10, arch. 18 §2.1): the tool surface of
arch. 07 §3.5 and arch. 14. A tool is a capability of kind ``tool`` in the
three-registry model (arch. 11); its invocations traverse the same CORE-006
sequence as every capability (identification → authorization → encadrement
→ audit).

### Added

- `ctx.tools` — new `PluginContext` surface:
  - `register(definition, handler)` (and only during Initialize): the Core
    stamps the verified plugin identity (PERM-004), derives the canonical
    reference (`tool:<plugin-id>:<name>@<major>`) and records a reversible
    registration withdrawn **before** `on_stop` (LC-006). A definition
    without an `input_schema` is refused at registration (TOOL-001).
  - `discover(pattern="*")` / `discover_async()`: every active tool with
    the caller's authorization state (`authorized` / `not_authorized` /
    `pending_request` / `rejected`), computed fresh on every call
    (ARCH-004, CAP-005). Discovery is not authorization.
  - `invoke(tool, args, timeout=None)` / `invoke_async()`: the full
    invocation chain, with the caller's verified identity and a fresh
    authorization decision at every call (TOOL-003).
  - `is_authorized(tool)` / `is_authorized_async()`: point-in-time
    consultation (never a token, never a cache), creating and modifying
    nothing. No grant mutation exists on the surface (SDK-004).
- `ToolDefinition` — declared contract of a tool: mandatory `input_schema`
  (TOOL-001), `output_schema`, `idempotent`, `risk` (`safe` / `effectful` /
  `dangerous`), `audited` (forced to `True` for a `dangerous` tool,
  TOOL-002) and `timeout_default`. `provider` must stay `None` (PERM-004).
- `ToolDescription`, `ToolHandler`, `ToolResult` and `TOOLS_VERSION`.
- Host-side protocol `ToolsProvider` (private module `orbit.sdk._host`) and
  the `tools` field of `SdkProviders` (default `None`: the proxy raises
  `CapabilityUnavailable` when not wired).
- Canonical errors `ValidationFailed` (input schema / JSON-readiness,
  raised **before** the handler) and `ToolError` (contained provider
  failure; the detail stays in the Core logs). The capability invocation
  pipeline now raises `ValidationFailed` for a payload that violates the
  declared input schema, instead of an internal `ValueError`.
- The Core-side invocation pipeline gained three **backward-compatible,
  optional** parameters consumed by the tool manager: `timeout` (the
  per-invocation bound — a tool's `timeout_default` or the explicit call
  bound), `invocation_id` (the correlation id shared with the tool audit
  entry) and `handler_error` (the canonical error of a provider bug —
  `ToolError` for tools, `SdkError` unchanged for capabilities). The
  capability invocations keep their previous behaviour with the defaults.
- The capability and the tool invocations share **one** quota enforcer
  per Core (one counter per (consumer, capability ref) — a `tool:*`
  capability invoked through `ctx.capabilities` or `ctx.tools` counts in
  the same window, never a double count).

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
