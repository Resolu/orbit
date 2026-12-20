# Plugin UI guide

How a plugin exposes a view in Orbit: the default **declarative** mode
(`orbit.view/N`, rendered by the Host with the design-system components) and
the opt-in **web** mode (plugin-owned HTML/CSS/JS in a sandboxed iframe, wired
by the `orbit.ui.bridge/1` bridge).

Reference plugin: [`plugins/ui-lab`](../plugins/ui-lab/README.md) exposes both
modes of the same plugin and is exercised end to end by
`tests/e2e/test_plugin_view_v2.py` and `tests/e2e/test_plugin_web_ui.py`.
Sources of truth: `documentation/ui/15-plugin-ui-integration.md`,
`documentation/architecture/{05,07,10,15,17}`, `documentation/design-system/plugins/*`,
and the phase-15 design report `prompts/reports/15-01-plugin-web-ui-spec.md`.

## 1. Choosing between declarative and web

| Need | Declarative (`orbit.view/N`) | Web (`renderer: web`) |
|---|---|---|
| Tables, KPI, forms, tabs, simple charts | **Recommended** | Works, but unnecessary |
| Design-system look and accessibility by construction | Yes (Host renders) | Up to your page (V-32..V-37 review) |
| Highly custom interaction, canvas, complex layout | Limited to the closed catalogue | Yes |
| The Host must stay the only renderer | Yes | The Host mounts, your document renders inside the iframe |
| Extra asset/session machinery | None | Assets + short-lived session + bridge |

Rules of thumb (15-01 §3):

- Declarative is the default: `renderer` is optional and defaults to
  `declarative`.
- One mode per view, declared in the manifest and revalidated at
  `ctx.ui.register_view`. A web view publishes **no** descriptor; a
  declarative view opens **no** web session (`WEB-002`).
- An unknown `renderer` makes the manifest invalid; there is no silent
  fallback (`WEB-004`).

## 2. Declaring a view

`orbit.plugin.yaml`:

```yaml
ui:
  version: "1.1.0"
  navigation:
    - id: overview                 # local view id
      label: UI Lab Overview
      icon: activity               # a Core-declared Lucide icon (V-37)
      route: /plugins/ui-lab/overview
      renderer: declarative
    - id: console
      label: UI Lab Console
      icon: terminal
      route: /plugins/ui-lab/console
      renderer: web
      web:
        assets: ui                 # asset root, relative to the plugin folder
        entry: index.html          # entry page, relative to assets
        bridge: [theme, navigate, notify, dialogs, events, actions, api,
                 config.read, config.write]
        bridge_version: "1"
        title: UI Lab web console
```

- The route must stay under `/plugins/<plugin-id>/` (CUI-313).
- `icon` must be in the Core's declared Lucide dictionary; `layout-dashboard`
  is not, `activity` is. An undeclared icon is a warning and a `puzzle`
  fallback (V-37).
- `permission` is optional; when set, the Core evaluates it without cache on
  every navigation and bridge `navigate` (CUI-317).
- Keep the manifest entry and the `register_view` call identical: the Core
  reconciles them (`MANIFEST-001`, `WEB-003`) and a mismatch fails Initialize.

Register in `on_initialize` only (CUI-1501):

```python
async def on_initialize(self, ctx: PluginContext) -> None:
    ctx.ui.register_view(
        id="overview", label="UI Lab Overview", icon="activity",
        route="/plugins/ui-lab/overview",
    )
    ctx.ui.register_view(
        id="console", label="UI Lab Console", icon="terminal",
        route="/plugins/ui-lab/console", renderer="web",
        web=WebView(entry="index.html", assets="ui",
                    bridge=("navigate", "notify", "actions", "api", "config.read")),
    )
```

`WebView` validates the relative paths, the `.html` entry, the closed
capability set, the bridge major and the title. `config.write` requires
`config.read`; a duplicate or unknown capability is refused.

## 3. Writing an `orbit.view/2` descriptor

`orbit.view/2` is a closed superset of `orbit.view/1`: it adds `Chart`,
`Metric Card`, `Tabs`, `Columns`, `Markdown`, an editable `Form Layout` and the
`partial` state. The full contract with examples is
`prompts/reports/15-08-view-descriptor-v2-spec.md`.

Publish from the plugin (never a `revision`: the Core allocates it):

```python
def _publish_overview(self, ctx: PluginContext) -> None:
    ctx.ui.publish_view("overview", {
        "format": "orbit.view/2",
        "view_id": "ui-lab.overview",
        "locale": "en",
        "state": {"counter": self._counter, "trend": self._trend},
        "root": {"id": "overview-panel", "type": "Panel", "variant": "standard",
                 "children": [ ... ]},
        "actions": {
            "increment": {
                "kind": "invoke",
                "invocation_id": "6f1c2d3e-4a5b-4c6d-8e9f-0a1b2c3d4e5f",
                "handler": "increment",
                "on": {"success": {"refresh": ["metric-counter"]}},
            },
        },
        "subscriptions": {
            "counter-changed": {"event": "event.ui-lab.counter.changed",
                                "nodes": ["metric-counter"]},
        },
    })
```

Key points:

- Call it in `on_start` so a Core restart re-serves the view (nothing is
  persisted on disk; the running plugin is the source of truth). It stays
  available during the whole Active lifetime.
- `view_id` may be omitted or must be the qualified `<plugin-id>.<view-id>`;
  the local id is what `publish_view` takes as its first argument.
- `invocation_id` must be a UUID v4. The Core memoizes one answer per id for
  a short TTL: publish a fresh id when you want the action to run again.
- A chart series can bind a whole numeric array:
  `"points": {"source": "state", "path": "trend"}` (bare binding), while a
  literal array uses `valueSource` items (`{"kind": "literal", "value": 7}`).
- Markdown is a *text source* (i18n key or binding), never free HTML; the
  Host escapes everything outside its safe subset.
- Depth 12, 500 nodes and 2 000 chart points are enforced by the Core.

## 4. Registering view actions

```python
async def on_initialize(self, ctx: PluginContext) -> None:
    ctx.ui.register_action("increment", self._handle_increment)  # sync or async
    ctx.ui.register_action("save_config", self._handle_save_config)
```

- Initialize only; the name matches `[A-Za-z_][A-Za-z0-9_-]{0,63}` and is
  unique per plugin.
- The handler receives the resolved `args` mapping and returns JSON-ready
  data. A synchronous handler runs outside the event loop; an async handler is
  awaited.
- Declarative: the descriptor action's `handler` names the registered action.
  Web: `orbit.request('action.invoke', {action: 'increment', args})` names it
  directly (a web view has no descriptor).
- The Core checks the view permission without cache, applies a 30 s timeout,
  one invocation at a time per view, idempotence per `invocation_id`, masks a
  plugin exception (`PLUGIN_ERROR` + `request_id`) and audits the invocation.

## 5. Structuring the web assets

```
plugins/ui-lab/ui/
  index.html
  app.js
  app.css
```

`index.html` must load the Core runtime first and only reference relative
assets (no CDN, no inline script):

```html
<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>UI Lab Console</title>
    <script src="./__orbit__/bridge.js"></script>
    <link rel="stylesheet" href="./__orbit__/theme.css" />
    <link rel="stylesheet" href="./app.css" />
  </head>
  <body>
    <main id="app">…</main>
    <script src="./app.js"></script>
  </body>
</html>
```

- `__orbit__/` is reserved: the Core serves `bridge.js`, `theme.css` and
  `fonts.css` from its own package, never from your folder. Do not create a
  `__orbit__` directory.
- Allowed extensions: `html, js, mjs, css, json, txt, png, jpg, jpeg, gif,
  webp, avif, svg, woff2, ico`. Anything else is a 404. Limits: 20 MiB per
  view, 2 000 files, 5 MiB per file, 1 MiB entry page, depth 16.
- Style with the design-system tokens (`var(--orbit-...)`) served by
  `theme.css`. **Never redefine a `--orbit-*` variable** (PLUGIN-ISO-002):
  declare your own under `--plugin-<id>-*` if you need one.
- The sandbox has no `allow-forms`: a native form submission is blocked before
  the `submit` event. Use a `type="button"` button and send the values through
  the bridge.

## 6. Using the bridge runtime

`bridge.js` exposes `window.orbit`:

```js
orbit.ready.then((info) => {
  // info: {session_id, plugin_id, view_id, bridge_version, locale, theme,
  //        capabilities, limits}
});
orbit.theme.get();                 // current ThemeSnapshot (read-only)
orbit.theme.onChange(render);      // returns an unsubscribe function
orbit.on("event.ui-lab.counter.changed", render);  // after events.subscribe
orbit.request("theme.get", {});
orbit.resize(document.body.scrollHeight);          // notice, Host-clamped
```

Handshake, validation, limits and the Host services are described in
`prompts/reports/15-01-plugin-web-ui-spec.md` §6. The runtime is *not* a
security boundary: the Host validates every message, so a plugin cannot gain
anything by rewriting it.

### Bridge capabilities

Declared in `web.bridge`; everything not declared is refused
(`BRIDGE_METHOD_NOT_DECLARED`). Base methods are always available:
`ui.ready`, `ui.resize`, `theme.get`.

| Capability | Methods |
|---|---|
| `navigate` | `navigate` |
| `notify` | `notify.toast`, `notify.push` |
| `dialogs` | `dialog.confirm` |
| `events` | `events.subscribe`, `events.unsubscribe` |
| `actions` | `action.invoke` |
| `api` | `api.request` |
| `config.read` | `config.get` |
| `config.write` | `config.save` (requires `config.read`) |
| `clipboard` | `clipboard.write` |

Each method reuses the underlying Core service and its permission: the bridge
adds an envelope, bounds and attribution, never a second permission system
(`BRIDGE-008`).

## 7. Editing the configuration

Configuration is read by `ctx.config.get_async(key, default)` and written by
`ctx.config.save_async(patch, if_revision=ctx.config.revision())` (or the sync
variants). The write is validated against the manifest schema, written
atomically and hot-reloaded: `ctx.config.on_change(callback)` receives each
changed value.

```python
async def _handle_save_config(self, args):
    ctx = self._require_ctx()
    await ctx.config.save_async(
        {"greeting": str(args["greeting"]), "max_points": int(args["max_points"])},
        if_revision=ctx.config.revision(),
    )
    self._publish_overview(ctx)   # republish with the new values
```

From a web view, `config.get` / `config.save` do the same through the bridge.
`config.save` is refused by default: it needs the explicit service-object
grant `config:write:<plugin-id>` to `plugin:<plugin-id>`, created by a human
decision (`POST /api/core/permissions/grants`) or the Permissions page. The
same grant is required by the SDK write. A stale `if_revision` is a conflict
(HTTP 409 through the admin route, `VALIDATION_FAILED` reason `conflict` from
the SDK).

## 8. Testing your UI

```bash
# Plugin unit + integration tests (real Core process, HTTP only)
uv run pytest plugins/ui-lab/tests -q --no-cov

# Declarative v2 and web-view real-browser E2E (Core + Vite + Chromium)
uv run pytest tests/e2e/test_plugin_view_v2.py -q
uv run pytest tests/e2e/test_plugin_web_ui.py -q

# UI unit tests, full backend suite and lint
cd ui && npm run test && npm run typecheck && npm run lint
scripts/run-tests.sh          # everything, from the repository root
scripts/run-tests.sh lint
```

- Install your plugin by copying its folder into `$ORBIT_PLUGINS_DIR` (or
  `$ORBIT_HOME/plugins`) and let the real watcher validate it: never import
  the module by hand in a test that claims to prove activation.
- A web view is framed by the Host origin. When the Host is served by Vite on
  another origin than the Core, declare it:
  `[server] allowed_frame_ancestors = ["http://127.0.0.1:5173"]` (never `*`).
- Prove isolation from **inside** the iframe: `parent.document`,
  `localStorage` and `top.location` throw `SecurityError`; no token appears in
  the URL or the DOM; a forged `postMessage` has no effect.

## 9. Limits and security

- The sandbox is `allow-scripts` only, with an opaque origin: no access to the
  Host DOM, storage, cookies or loopback token; no top navigation, popups,
  modals, downloads or forms.
- CSP: no network from the iframe (`connect-src 'none'`), no third-party
  asset, no inline script; `frame-ancestors` is limited to the Host origins.
- The ticket in the iframe URL is an asset-read capability only, valid for one
  plugin view, short-lived and revocable. It never authenticates the admin
  API. It is visible to the local user who inspects their own browser.
- The bridge does not relay arbitrary plugin business events to the UI: the
  Core WebSocket only forwards the event families the UI consumes
  (architecture 17 §1). Your plugin's own subscriptions work in-process, and
  `events.subscribe` only sees what the Host received.
- A browser bug, a malicious extension or devtools defeat the sandbox; the
  plugin can still spoof its own UI *inside* its frame (the Host header and
  source badge are the human mitigation); the browser CPU cannot be
  preempted. See 15-01 §4.11 for the honest list.
- WCAG 2.2 AA of the iframe content is **your** responsibility: labels, focus,
  keyboard, contrast, `prefers-reduced-motion`. The Host guarantees the frame,
  its accessible name, the theme and the focus return.
