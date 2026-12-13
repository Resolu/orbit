# Permissions and access requests

## 1. The two rules that explain everything

- **CAP-001 / ARCH-004** — Discovery is not authorization. `discover()`
  lists every active capability, including the ones you may not invoke. It
  is a wide read on purpose: it is how you build an access request.
- **CAP-003** — An access request is **asynchronous and non-blocking**. The
  call persists a pending request and returns immediately. You keep running
  in degraded mode until a human decides; you never wait, sleep or retry in
  a loop on the decision.

The third one you must internalise:

- **`PermissionDenied` is a normal state**, not a crash. The user decides
  (PERM-002); a refusal is an answer. Handle it, show a degraded state, and
  move on.

## 2. Default policy (refuse first)

From architecture 12 §3, the default is refusal with a few documented
exceptions:

| Operation | Default | Configurable |
|---|---|---|
| Plugin → native tool | Refused, except the Core "safe" list (e.g. clock, JSON) | yes |
| Plugin → another plugin's capability | Refused | yes |
| Plugin → publish in its own `event.<id>.*` space | **Allowed** (PERM-001) | yes |
| Plugin → subscribe to another's events | Refused | yes |
| Plugin → subscribe to `core.notification.*` | Refused | yes |
| Plugin → external MCP consumption | Refused (explicit request) | yes |
| External HTTP client → plugin API | Refused | yes |
| External MCP client → exposed tools | Refused unless approved per tool | yes |

So a `PermissionDenied` on `tool:core:http.fetch@1` or on another plugin's
capability is the expected first answer.

## 3. `permissions.recommended` is a suggestion, never a right

```yaml
permissions:
  recommended:
    - tool:core:time.now@1
    - event:publish:ci-monitor.*
```

**DEC-V11 / PERM-005** — The manifest never pre-authorises and never
limits: the entries are shown to the user at installation as suggestions.
A plugin can request access later to a capability that was not declared,
including one installed after it. The only thing that grants is a human
decision recorded by the AuthorizationRegistry.

Use `recommends.tools` for the tools you would like activated; the user
activates them (14 §4). Neither field creates a grant.

## 4. The documented consumer cycle

This is the cycle implemented by `plugins/ci-monitor` (architecture 11 §8):

1. **Discover** the contract you need.
2. If `not_authorized`, **request access** once, with a clear reason.
3. **Keep running degraded** while the request is pending.
4. When a grant exists, **invoke**.
5. If the grant is revoked, the next invocation raises
   `PermissionDenied` → degrade cleanly, never spin.

```python
descriptions = await ctx.capabilities.discover_async(kind="generic")
target = next((entry for entry in descriptions if entry.name == self._contract), None)
if target is None:
    await self._degrade(ctx, "capability_not_found", "No active provider")
    return

state = target.authorization_state
if state is AuthorizationState.NOT_AUTHORIZED and not self._requested:
    request = await ctx.capabilities.request_access_async(target.ref, _ACCESS_REASON)
    self._request_id = request.request_id
    self._requested = True

if state is not AuthorizationState.AUTHORIZED:
    await self._degrade(ctx, "awaiting_grant", f"Authorization state: {state.value}")
    return

await self._invoke_once(ctx, target.ref)
```

(from `plugins/ci-monitor/ci_monitor_plugin/plugin.py`)

Notes on this excerpt:

- `authorization_state` is one of `authorized`, `not_authorized`,
  `pending_request`, `rejected`. `rejected` is consultable: a refusal is a
  state, never a disappearance (CUI-804).
- The request is made **once** (`self._requested`), not on every loop.
- The degraded path persists a reason and calls
  `ctx.lifecycle.set_health("degraded", ...)`.

## 5. Handling the invocation outcome

```python
try:
    result = await ctx.capabilities.invoke_async(capability, {"limit": self._limit})
except PermissionDenied as error:
    await self._degrade(ctx, "permission_denied", str(error))
    return
except CapabilityUnavailable as error:
    await self._degrade(ctx, "capability_unavailable", str(error))
    return
except CapabilityNotFound as error:
    await self._degrade(ctx, "capability_missing", str(error))
    return
except SdkError as error:
    await self._degrade(ctx, "sdk_error", f"{type(error).__name__}: {error}")
    return
```

Map each error to a documented degraded reason:

| Error | Meaning | Degraded reason |
|---|---|---|
| `PermissionDenied` | No grant / revoked | `permission_denied` |
| `CapabilityNotFound` | Provider stopped or capability gone | `capability_missing` |
| `CapabilityUnavailable` | Provider paused/stopping | `capability_unavailable` |
| `OperationTimeout` | Too slow | `timeout` |
| `QuotaExceeded` | Rate limit | `quota` |

## 6. Revocation is immediate (CAP-005)

No decision is cached beyond one invocation. After a revocation:

- the very next `is_authorized()` returns `False`;
- the next `invoke()` raises `PermissionDenied`;
- your plugin must fall back to degraded mode without retrying.

```python
if not await ctx.capabilities.is_authorized_async(ref):
    await self._degrade(ctx, "not_authorized", "Grant missing or revoked")
    return
```

`is_authorized` is a consultation, never a token: the answer can flip
between two calls, and the invocation re-checks anyway.

## 7. Grant lifecycle (what you will observe)

From architecture 12 §6:

| Event | Effect |
|---|---|
| Revocation | Immediate; next invocation refused |
| Consumer uninstalled | Grants suspended; restored after reinstall (confirmation) |
| Provider uninstalled | Grants kept but ineffective; reactivated when the capability reappears |
| Capability major bump (`@2` → `@3`) | No automatic propagation: a new request is required (COMPAT-003) |
| Provider data purge | Grants kept (authorization state, not plugin data) |

## 8. Reading your own grants

```python
grants = await ctx.permissions.my_grants_async()
for grant in grants:
    print(grant.capability, grant.state, grant.granted_at)
```

All states are returned (`active`, `suspended`, `revoked`): read `state`
instead of assuming a grant is usable. There is no mutation method in the
SDK (SDK-004): only the administration UI/CLI can grant or revoke.

## 9. Quotas

Invocations are also bounded by quotas (frequency per consumer/capability,
payload size), a stability mechanism (12 §8). Hitting one raises
`QuotaExceeded`: back off, never tight-retry.

## 10. Checklist

- [ ] I discover before invoking, and I never treat discovery as a right.
- [ ] I request access at most once per pending decision, with a readable reason.
- [ ] I run in degraded mode while waiting, with a health report.
- [ ] I handle `PermissionDenied` without retry loop.
- [ ] I re-check (`is_authorized`) instead of caching a decision.
- [ ] `permissions.recommended` stays a suggestion in my manifest.
- [ ] My events stay in `event.<my-id>.*` unless I was granted otherwise.
