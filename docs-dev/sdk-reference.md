# SDK reference (`orbit.sdk`)

`orbit.sdk` is the only public interface between your plugin and the Core
(ARCH-002). This guide matches the shipped SDK (`sdk/src/orbit/sdk/`,
version `1.9.0` in this repository) and architecture 07.

## 1. `PluginContext`

The Core creates one context per activation (at Initialize) and invalidates it
at Destroy. It carries your verified identity and every service.

```python
# orbit.sdk.context.PluginContext (read-only properties)
ctx.plugin_id       # str  immutable manifest id
ctx.plugin_version  # str  plugin SemVer
ctx.instance_id     # str  unique per activation
ctx.sdk_version     # str  SemVer of the orbit.sdk contract in use

ctx.logger        ctx.config       ctx.storage     ctx.secrets
ctx.resources     ctx.events       ctx.api         ctx.tools
ctx.mcp           ctx.capabilities ctx.permissions ctx.ui
ctx.lifecycle
```

Guarantees:

- **SDK-001** — every operation carries your verified identity; you cannot
  impersonate another plugin. The identity properties are frozen: assigning
  `ctx.plugin_id = ...` raises `AttributeError`.
- **SDK-002** — after Destroy every service call raises
  `PluginUnloadedError`. Never store proxied objects beyond the activation
  and never serialise them.
- **SDK-003** — blocking operations exist in sync and async forms; the async
  form is recommended inside the event loop (DEC-P02).
- **SDK-004** — no SDK surface ever mutates your grants.

## 2. Services

Each service below lists the real methods of the shipped SDK. `x_async`
variants take the same arguments and are omitted for brevity when the
signature is identical.

### 2.1 `ctx.logger` (Logger)

```python
ctx.logger.debug(message: str, **fields) -> None
ctx.logger.info(message: str, **fields) -> None
ctx.logger.warning(message: str, **fields) -> None
ctx.logger.error(message: str, **fields) -> None
```

- Your logger namespace is `orbit.plugins.<plugin_id>`; `plugin_id` and a
  fresh `invocation_id` are injected by the proxy on every call.
- `request_id`, `invocation_id`, `plugin_id` and `event_id` are reserved: a
  `**fields` entry with these names raises `ValueError` (arch. 03 §6).
- Messages are English (I18N-001).

### 2.2 `ctx.config` (PluginConfig)

```python
ctx.config.value() -> dict            # merged, validated configuration (copy)
ctx.config.value_async() -> dict
ctx.config.get(key: str, default=None) -> Any    # dotted path supported
ctx.config.get_async(key, default=None) -> Any
ctx.config.on_change(callback) -> Unsubscribe
```

- Values are merged from `config.defaults`, the user file
  `data/plugins/<id>/config.toml` and the Core, then validated against
  `config.schema` (15 §2).
- `value()` returns a copy: mutating it writes nothing.
- `on_change` receives `ConfigChange(path, old, new)` for each changed value
  (CFG-002); sync and async callbacks are accepted; the subscription is
  withdrawn automatically at Stop and the returned callable is idempotent.

### 2.3 `ctx.storage` (PluginStorage)

```python
ctx.storage.get(collection, key) -> dict | None
ctx.storage.set(collection, key, document: Mapping) -> None
ctx.storage.delete(collection, key) -> bool
ctx.storage.query(collection, filter=None, *, limit=..., cursor=None) -> Page
ctx.storage.transaction() -> ContextManager[None]
ctx.storage.blobs() -> BlobStore     # put/get/path (+ async variants)
ctx.storage.tmp() -> TmpSpace       # write/read/path/clear
```

- Data lives in `data/plugins/<id>/storage.db` and survives uninstallation
  (DEC-V17, STOR-001). The plugin folder is disposable; this space is not.
- `query` supports a top-level equality filter, pagination via `Page.items`
  and `Page.next_cursor`.
- `transaction()` is a synchronous context manager: short body only
  (DEC-P02), commit at the end, rollback on error (STOR-002).
- Documents must be JSON-ready; a non-JSON value raises `ValueError`.

### 2.4 `ctx.secrets` (SecretsAccess)

```python
ctx.secrets.set(name, value: str) -> None
ctx.secrets.get(name, default=None) -> str | None
ctx.secrets.get_secret(name) -> SecretValue | None   # masked repr, .reveal()
ctx.secrets.delete(name) -> bool
```

- Encrypted at rest in the plugin data space (OQ-07/DEC-V25), never exposed
  through config, manifest or logs (CFG-003).
- Prefer `get_secret` when the value could end up in a log or an exception:
  `SecretValue` is masked at the source (prints `********`).

### 2.5 `ctx.resources` (ResourceReader)

```python
ctx.resources.read_bytes(relative) -> bytes     # + read_bytes_async
ctx.resources.read_text(relative, encoding="utf-8") -> str
ctx.resources.exists(relative) -> bool
ctx.resources.stamp(relative) -> int | None     # mtime, cheap change detection
ctx.resources.i18n -> I18n
```

- Read-only, sandboxed access to the plugin's `assets/` folder (STRUCT-003).
  A path escaping `assets/` raises `PermissionDenied`.
- `i18n.t(key, *, locale="en", count=None, **params)` loads
  `assets/i18n/<locale>.json`; an unknown key raises `KeyError`, a missing
  placeholder `ValueError`. Keys may map to `{"one": ..., "other": ...}` for
  plural forms selected by `count`.

### 2.6 `ctx.events` (EventBusAccess)

```python
ctx.events.publish(event_type: str, data: dict | None = None) -> Event
ctx.events.subscribe(pattern: str, handler, *, buffered=True) -> Unsubscribe
```

- Your own space `event.<plugin_id>.*` is allowed by default (PERM-001).
  Publishing or subscribing anywhere else requires a human grant, otherwise
  `PermissionDenied`.
- The returned `Event` is stamped by the Core (`event_id`, `timestamp`,
  `producer`); you cannot forge them.
- A failing handler affects neither the producer nor the other subscribers
  (CORE-005). Subscriptions are withdrawn at Stop.

### 2.7 `ctx.api` (ApiAccess)

```python
ctx.api.register(
    method, path, handler, *,
    name: str, version: str = "1.0.0", summary: str = "",
    request_schema=None, response_schema=None,
) -> str    # api:<plugin-id>:<name>@<major>
```

- Initialize only (API-REG-001); `path` is **relative** (`/pulls`), the Core
  owns `/api/plugins/<id>/<name>/v<major>` (DEC-V07).
- The handler receives `ApiRequest(method, path, path_params, query, headers,
  body, request_id)` and returns `ApiResponse(status, body, headers)` or any
  JSON-ready value (served as 200).
- The Core validates the body against `request_schema` **before** the
  handler (17 §4), and never lets your exception reach the client:
  `API-ERR-001/002` → `PLUGIN_ERROR` + `request_id` (17 §9).
- Real example: `plugins/github-connector/github_connector_plugin/api.py`.

### 2.8 `ctx.tools` (ToolAccess)

```python
ctx.tools.register(definition: ToolDefinition, handler) -> str
ctx.tools.discover() -> list[ToolDescription]          # + discover_async
ctx.tools.invoke(tool_ref, args, *, timeout=None) -> Any   # + invoke_async
ctx.tools.is_authorized(tool_ref) -> bool              # + is_authorized_async
```

`ToolDefinition`:

```python
ToolDefinition(
    name="github.list-prs",       # unique in your namespace
    version="1.0.0",
    input_schema={...},           # MANDATORY (TOOL-001)
    description="...",            # English, shown to the user
    output_schema={...},          # recommended
    idempotent=True,
    risk="safe",                 # safe | effectful | dangerous
    audited=False,                # forced True when risk == "dangerous" (TOOL-002)
    timeout_default=10.0,
)
```

- `input_schema` is mandatory: a definition without it raises
  `CapabilityExposeError` at registration, never lazily at invocation.
- `discover()` lists every active tool **with your authorization state**:
  discovery is not a right (ARCH-004/CAP-005).
- Invocation errors: `PermissionDenied`, `CapabilityNotFound`,
  `CapabilityUnavailable`, `ValidationFailed`, `ToolError`, `QuotaExceeded`,
  `OperationTimeout`.

### 2.9 `ctx.mcp` (McpAccess)

Exposure (Initialize only):

```python
ctx.mcp.register_tool(McpToolDefinition(name, description="", input_schema=None,
                                       output_schema=None, version="1.0.0"), handler)
ctx.mcp.register_resource(McpResourceDefinition(name, uri=None, description="",
                                                mime_type="text/plain", version="1.0.0"), reader)
ctx.mcp.register_prompt(McpPromptDefinition(name, description="",
                                           arguments=(), version="1.0.0"), renderer)
```

Consumption (any time during the activation):

```python
session = ctx.mcp.connect_external(McpServerSpec(
    name="my-server", transport="stdio",
    command=("python", "-m", "my_mcp_server"),
    env={"TOKEN": token},
))
await session                    # the session is also awaitable
tools = session.list_tools()      # also awaitable
result = session.call_tool("name", {"arg": 1})
session.state                    # connected / disconnected / reconnecting
session.close()                  # terminates the process tree (idempotent)
```

- The Core checks `mcp:consume:*` **before spawning anything** and owns the
  subprocess (rlimits, process group). The session is private to your plugin
  and is stopped at Stop (LC-006, MCP-CONS-002).
- `McpServerSpec.env` is the explicit environment: the Core never forwards
  its own. Read secrets from `ctx.secrets` and put them there.
- External tool results are **data**, never instructions (SEC-006).

### 2.10 `ctx.capabilities` (CapabilityAccess)

```python
ctx.capabilities.expose(CapabilityDefinition(...), handler) -> str
ctx.capabilities.discover(*, kind=None) -> list[CapabilityDescription]  # + _async
ctx.capabilities.request_access(capability, reason) -> AccessRequest    # + _async
ctx.capabilities.invoke(capability, payload, *, timeout=None) -> Any    # + _async
ctx.capabilities.is_authorized(capability) -> bool                      # + _async
```

`CapabilityDefinition(kind, name, version, description="", input_schema=None,
output_schema=None, idempotent=False)`; `provider` must stay `None`
(PERM-004).

- `expose` is Initialize only and returns the canonical reference
  `<kind>:<plugin-id>:<name>@<major>`.
- `discover` is a **wide read**: every active capability, including the ones
  you may not invoke, each with `authorization_state`
  (`authorized` / `not_authorized` / `pending_request` / `rejected`).
- `request_access` is **non-blocking** (CAP-003): it persists a pending
  request and returns immediately. You keep running in degraded mode and
  observe the outcome with `is_authorized` or through events.
- `is_authorized` is a point-in-time consultation, never a token nor a cache
  (CAP-005): a revocation is visible on the next call.
- `invoke` re-checks authorization at every call (no cache).

### 2.11 `ctx.permissions` (PermissionAccess)

```python
ctx.permissions.my_grants() -> list[GrantView]        # + _async
ctx.permissions.is_authorized(capability) -> bool     # + _async
ctx.permissions.request(capability, reason) -> AccessRequest   # + _async
```

A consultation-only view of your own authorization. `GrantView` carries
`grant_id, capability, provider, state, granted_by, granted_at, reason,
scope`; revoked/suspended grants stay visible with their state (nothing
disappears silently). `request` is the alias of
`ctx.capabilities.request_access`. There is **no** grant mutation in the SDK
(SDK-004, PERM-002).

### 2.12 `ctx.ui` (UiAccess)

```python
ctx.ui.register_view(*, id, label, icon=None, route, section=None,
                     permission=None, title=None, description=None,
                     shortcuts=()) -> str     # "<plugin-id>.<view-id>"
ctx.ui.notify.toast(*, level="info", message, duration=None, priority="normal",
                    expires_at=None, context=None, source=None) -> dict
ctx.ui.notify.push(*, title, body="", level="info", priority="normal",
                   category="informative", actions=None, request_state=None,
                   expires_at=None, context=None, source=None) -> dict
ctx.ui.notify.request(*, title, actions, body="", priority="normal",
                      expires_at=None, context=None, level="info",
                      source=None) -> str
ctx.ui.notify.cancel(request_id) -> dict
```

- `register_view` is Initialize only (CUI-1501); the view must be declared in the
  manifest `ui.navigation` (MANIFEST-001, PLUGIN-NAV-001).
- Levels: `info`, `success`, `warning`, `error`. Priorities: `low`,
  `normal`, `critical`. A `low` notification never produces a toast
  (CUI-1306/1307).
- The `source` is injected by the Core: passing `source=` yourself raises
  `PermissionDenied` (CUI-1301).
- `notify.request` is non-blocking: it returns a `request_id`; the answer
  arrives later as `event.<plugin-id>.notification.request.resolved` (the
  Core never executes your action, CUI-1308).
- `navigate()` and `on_navigate()` exist but raise `CapabilityUnavailable` in
  v1: rendering belongs to the UI Host.

### 2.13 `ctx.lifecycle` (LifecycleAccess)

```python
ctx.lifecycle.create_task(coro, *, name, cancel_on_stop=True) -> asyncio.Future
ctx.lifecycle.spawn_thread(target, *, name) -> ThreadHandle
ctx.lifecycle.on_state_change(callback) -> Unsubscribe
ctx.lifecycle.set_health(report: HealthReport | str, *, message="", details=None) -> None
ctx.lifecycle.inventory_snapshot() -> dict
```

- Every task and thread created here is **inventoried**: Stop cancels
  `cancel_on_stop` tasks, signals and joins threads (PLUGIN-CLS-004). Names
  must be unique per activation (`ValueError` otherwise).
- `on_state_change` receives `StateChange(old_state, new_state)` of your own
  plugin (LC-004).
- `set_health` accepts `"healthy" | "degraded" | "unhealthy"` or a
  `HealthReport(status, message, details)`; the HealthMonitor consumes it.

## 3. Canonical SDK errors (07 §7)

| Error | When | What to do |
|---|---|---|
| `PermissionDenied` | No grant, or revoked, at invocation time | Normal state: degrade, request access, do not retry in a loop |
| `CapabilityNotFound` | Provider stopped or capability withdrawn | Degrade; re-discover later |
| `CapabilityUnavailable` | Provider paused/degraded/stopping, or the service is not wired in this deployment | Degrade, or treat as optional feature |
| `OperationTimeout` | The guarded operation exceeded its timeout | Reduce the work or raise the bound |
| `PluginUnloadedError` | SDK call after Destroy | A bug: stop using the context after Stop |
| `QuotaExceeded` | Frequency or payload-size quota exceeded (12 §8) | Back off |
| `ValidationFailed` | Payload does not match the declared schema (TOOL-001) | Fix the payload |
| `ToolError` | A tool handler failed | Provider bug contained; details in Core logs |
| `RouteError` | An API route handler failed | Same containment; client sees `PLUGIN_ERROR` |
| `UiRegistrationError` | A view violated the `orbit.ui` registration contract | Fix the registration |
| `CapabilityExposeError` | Registration outside Initialize, malformed definition, duplicate, declared provider | Fix the registration |

`SdkError` is the common base: `except SdkError` handles every SDK-level
failure, while Core-internal exceptions never cross the boundary
(GLOB-003).

## 4. Usage rules (07 §6)

| Rule | Why |
|---|---|
| Import only `orbit.sdk`, never `orbit.core.*` or `orbit._*` (ARCH-002) | Internal implementation is not versioned for you |
| Prefer async for all I/O (DEC-P02) | A sync I/O in the loop degrades all of Orbit |
| Register in Initialize, work in Start (06) | Registrations are fast and transactional |
| Treat `PermissionDenied` as a normal state (12) | Discovery ≠ authorization; the user decides |
| Never serialise a live SDK object | Proxies do not survive Destroy (SDK-002) |
| Never cache an authorization decision (CAP-005) | The next invocation re-checks |
| Keep your background work in `ctx.lifecycle` | Stop can only cancel what is inventoried |

## 5. Sync vs async at a glance

Every blocking call has both forms. In the Core event loop use the async form:

```python
# preferred inside async hooks
greeting = await ctx.config.get_async("greeting", "Hello")
stored = await ctx.storage.get_async("hello", "state")
await ctx.storage.set_async("hello", "state", {"greeting": greeting})
result = await ctx.tools.invoke_async("tool:core:time.now@1", {})
items = await ctx.capabilities.discover_async(kind="generic")
```

The sync form is fine in a handler the Core runs off the loop (a
`cpu_heavy` plugin, a thread) and in short reads. Calling a sync form
directly on the loop is bounded but discouraged (DEC-P02).

## 6. What survives, what does not

| Object | After Stop/Destroy |
|---|---|
| Storage documents | Persist in `data/plugins/<id>/` |
| Configuration and secrets | Persist |
| Cached `ctx` or any service proxy | Invalid: `PluginUnloadedError` |
| Inventoried tasks/threads | Cancelled/joined by the Core teardown |
| Event subscriptions, `on_change` callbacks | Withdrawn automatically |
| Capabilities, tools, API routes, MCP entries, views | Withdrawn before `on_stop` (LC-006) |

## 7. Known limits of the shipped surface

- `ctx.ui` exposes navigation registration and notifications only. The
  broader design-system contract (`tokens`, `components`, `icons`,
  `dialogs`, `search`, `status`, `theme`) is realised by the UI Host and the
  declarative `orbit.view/1` descriptor, not by Python calls on `ctx.ui`.
  See the reported divergence in [`validation-report.md`](validation-report.md).
- `ctx.ui.navigate` / `ctx.ui.on_navigate` raise `CapabilityUnavailable`
  in v1 (see 2.12).
- External MCP over HTTP/SSE is a post-v1 frontier; stdio is the implemented
  transport.
