# Lifecycle and UI guide

## 1. States your plugin goes through

The lifecycle is owned by the Core (LC-002): you never transition yourself,
you implement hooks. The user-visible states (architecture 06 §1):

| State | Meaning for you |
|---|---|
| `Installed` | Folder validated and registered; your code is **not** loaded, nothing is exposed (DEC-V10) |
| `InstalledInvalid` | Manifest or structure invalid; your code is never imported |
| `Disabled` | Installed and activable, deliberately stopped (durable decision) |
| `Active` | Initialize and Start succeeded; capabilities exposed, API answering, events published |
| `Paused` | Useful work suspended; your capabilities answer `CapabilityUnavailable`; resources kept |
| `Degraded` | Active with failing capabilities (health check in error) |
| `Failed` | The last transition failed; cause kept until retry/disable/uninstall |
| `UninstalledData` | Folder deleted, data kept (DEC-V17) |

Transitions you will observe: `Loading` (Initialize running), `Starting`
(Start running), `Stopping`, `Pausing`/`Resuming`, `Unloading`. Every
transient state has a timeout: on expiry the transition fails and the plugin
lands in `Failed` (never in a transient state, LC-003).

You can observe your own transitions with
`ctx.lifecycle.on_state_change(...)` (LC-004), which receives
`StateChange(old_state, new_state)`.

## 2. Initialize vs Start vs Stop

| Hook | When | What belongs there | What must not |
|---|---|---|---|
| `on_initialize(ctx)` | Load → Initialize | `register_*` calls (api, tools, mcp, capabilities, ui views), reading initial config | Long work, network, background tasks |
| `on_start(ctx)` | Initialize → Start | Start tasks/threads/connections through `ctx.lifecycle`, read config, restore storage | Any registration (rejected after the boundary) |
| `on_pause` / `on_resume` | Active ↔ Paused | Suspend/resume useful work, keep resources | Closing resources |
| `on_stop(ctx)` | Before Destroy | Cancel/join what you started, close connections; idempotent and bounded | New registrations, long work |

Key ordering facts:

- The registration window closes **exactly** at the Initialize/Start
  boundary. A late `register_*` raises `CapabilityExposeError` /
  `UiRegistrationError`.
- After `on_initialize`, the Core reconciles your manifest declarations with
  what you registered (MANIFEST-001). A declared-but-unregistered
  capability fails the activation.
- During Stop, the Core **withdraws your capabilities from the registries
  before calling `on_stop`** (LC-006): callers immediately see
  `CapabilityUnavailable` instead of a confusing half-stopped provider.
- After Stop, the context is destroyed (SDK-002): every later SDK call
  raises `PluginUnloadedError`.

## 3. Bounded, idempotent hooks (PLUGIN-CLS-002)

The Core applies a timeout to every hook. Write hooks that:

- can be called twice without side effect (Start after a failed Stop, Stop
  after Stop);
- finish quickly;
- never wait for another plugin (PLUGIN-CLS-003, ARCH-003).

Real pattern (`plugins/github-connector/.../plugin.py`):

```python
async def on_stop(self, ctx: PluginContext) -> None:
    if self._stopped:
        return
    self._stopped = True
    task = self._task
    self._task = None
    if task is not None and not task.done():
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
    self._paused = False
    ctx.logger.info("GitHub connector stopped")
```

## 4. Traced background work (`ctx.lifecycle`)

Every task or thread must be created through `ctx.lifecycle` so the Core can
stop it (PLUGIN-CLS-004):

```python
self._task = ctx.lifecycle.create_task(
    self._sync_loop(ctx), name="sync-loop", cancel_on_stop=True
)
```

- `create_task` names must be unique per activation.
- `cancel_on_stop=True` (default) tasks are cancelled at Stop; `False` is only
  for work whose result outlives the activation (still inventoried).
- `spawn_thread(target, name=...)` returns a `ThreadHandle` with a
  `stop_event`; a thread ignoring the event is abandoned and reported (Python
  cannot kill a thread).
- A loop that catches `Exception` must re-raise `asyncio.CancelledError`:

```python
async def _sync_loop(self, ctx: PluginContext) -> None:
    try:
        while not self._stopped:
            await asyncio.sleep(self._poll_interval)
            if self._paused:
                continue
            try:
                await self.sync_once(ctx, reason="scheduled")
            except asyncio.CancelledError:
                raise
            except Exception as error:
                logger.warning("Scheduled synchronisation failed: %s", error)
    except asyncio.CancelledError:
        return
```

## 5. Health checks

Three ways to report health:

1. **Pull**: implement `health_check() -> HealthReport | None`; the
   HealthMonitor calls it periodically.
2. **Push**: call `ctx.lifecycle.set_health("degraded", message=..., details=...)`
   when your own state changes (voluntary degradation).
3. **Heartbeat**: the monitor detects a plugin that stops making progress.

```python
from orbit.sdk import HealthReport

def health_check(self) -> HealthReport | None:
    if self._last_error is not None:
        return HealthReport(status="degraded", message=self._last_error,
                            details={"revision": self._revision})
    if self._synced_at is None:
        return HealthReport(status="degraded", message="No synchronisation yet.")
    return HealthReport(status="healthy", message="Last synchronisation succeeded.",
                        details={"revision": self._revision, "items": len(self._items)})
```

A failing plugin can be restarted or auto-disabled by the HealthMonitor
(MON-001..004). `Degraded` does not mean stopped: your plugin keeps running.

## 6. The `orbit.ui` contract

The design-system contract is `orbit.ui` (PLUGIN-API-001..006). In the
plugin's Python code the shipped surface is `ctx.ui` (navigation and
notifications); the rendered content is the declarative `orbit.view/1`
descriptor interpreted by the UI Host.

- **PLUGIN-API-001** (MUST) — access visual resources only through
  `orbit.ui`; reading the host DOM or private CSS variables is a blocking defect.
- **PLUGIN-API-002** (MUST) — the API is read-only: never mutate a token,
  theme, density or Core component.
- **PLUGIN-API-003** (MUST) — the API is versioned (`orbit.ui.version`,
  manifest `ui.version`); the host refuses an incompatible plugin rather
  than rendering a degraded UI.
- **PLUGIN-API-004** (MUST) — resolve tokens at render time, never freeze
  them at build time, so theme changes propagate.
- **PLUGIN-API-005** (MUST) — do not extend a Core Component by overriding
  its internal styles; wrap it or ask for a variant (PLUGIN-002).
- **PLUGIN-API-006** (MUST) — every confirmation goes through
  `dialogs.confirm`; never implement your own native modal.

### 6.1 Navigation (PLUGIN-NAV-001/002)

- Every navigation entry goes through Orbit's navigation system, declared in
  the manifest and registered with `ctx.ui.register_view` (PLUGIN-NAV-001).
- A secondary navigation section is for a domain with **≥ 3 views**;
  otherwise group the views as tabs inside one view (PLUGIN-NAV-002). Use
  `section: default` for the PLUGINS section.
- Routes are internal absolute paths (`/plugins/<id>/<view>`).
- The manifest `ui.navigation[].id` may be the bare view id or
  `<plugin-id>.<view-id>`; the `route` must be identical on both sides, and
  the pair must appear exactly once (MANIFEST-001).

### 6.2 View content

The content half is a descriptor, not code (DEC-T10):

```text
plugin (Initialize) ── register_view ──► UiBridge navigation
plugin/operator     ── PUT descriptor ─► ViewDescriptorRegistry (Core)
UI Host             ── GET descriptor ─► renders inside Shadow DOM
```

- `view_id` in the descriptor is `<plugin-id>.<view-id>`.
- The descriptor schema is closed: unknown fields are rejected.
- Descriptors are invalidated when the plugin stops/leaves its serving
  states; the Host shows a replacement screen (CUI-504).

### 6.3 Notifications

```python
ctx.ui.notify.toast(level="success", message="Pull requests synchronised")
request_id = ctx.ui.notify.request(
    title="Delete 3 pull requests?",
    body="This cannot be undone.",
    actions=[{"id": "confirm", "label": "Delete", "style": "danger"},
             {"id": "cancel", "label": "Cancel", "style": "neutral"}],
    priority="critical",
)
```

- The source is stamped by the Core (CUI-1301): never pass `source=`.
- The response comes back as the event
  `event.<plugin-id>.notification.request.resolved`; subscribe to it in your
  own space and act accordingly. The Core never executes the action.

## 7. Style isolation (PLUGIN-ISO-001..008)

Applies to any CSS or visual asset your plugin ships for its views:

| Rule | Requirement |
|---|---|
| PLUGIN-ISO-001 | Scope all CSS under your plugin root (`[data-plugin="<id>"]` or Shadow DOM); no global selector, no style on `body`/`:root` |
| PLUGIN-ISO-002 | Never redefine a `--orbit-*` variable; declare `--plugin-<id>-*` fed by semantic tokens |
| PLUGIN-ISO-003 | Priority: host tokens > Core styles > plugin styles; never win with `!important` or specificity |
| PLUGIN-ISO-004 | Encapsulate fonts, icons and third-party libraries |
| PLUGIN-ISO-005 | No unauthorised `position: fixed`; overlays go through `orbit.ui` (z-index layers) |
| PLUGIN-ISO-006 | No DOM mutation outside your root, no global listeners changing other areas |
| PLUGIN-ISO-007 | Declare business colours in the manifest with their mapping to canonical states |
| PLUGIN-ISO-008 | Business background colour only as data tints ≤ 12 % |

The non-leak test (each plugin PR): render a native view next to yours (must
be pixel-identical), switch theme/density (yours follows), unload (no
residue), scan your CSS (no selector outside your root, no `--orbit-*`
redefinition).

## 8. Operational recap of V-32..V-37

| # | Check | What you do |
|---|---|---|
| V-32 | The plugin consumes Orbit's design API; no local colour/type/spacing definitions | Use semantic tokens and Core components only (PLUGIN-001) |
| V-33 | No duplication of a Core Component | Reuse the catalogue; request an evolution if missing (PLUGIN-002) |
| V-34 | Styles isolated, no leak to the host | Apply PLUGIN-ISO-001 and run the non-leak test |
| V-35 | Functional states rendered through the central Status Indicator | Use canonical states, no custom state (COLOR-STATE-001/003) |
| V-36 | Routes, navigation entries and shortcuts declared in the manifest | Keep `ui.navigation` and `register_view` in sync (PLUGIN-NAV-001) |
| V-37 | Icons declared and without meaning collision | Use declared Lucide icons (ICON-001/ICON-008) |

## 9. A complete lifecycle example

See `plugins/github-connector/github_connector_plugin/plugin.py`:
Initialize registers API, tools, MCP, view and generic capability; Start
reads config, restores storage, synchronises once and starts the traced loop;
Pause/Resume are idempotent; Stop cancels and joins the task; `health_check`
reports the state. That file is the reference for a well-behaved plugin
lifecycle.
