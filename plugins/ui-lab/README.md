# UI Lab

Reference plugin of the Orbit UI extensibility phase (15-11).

It exposes two views of the same plugin:

- **UI Lab Overview** (`/plugins/ui-lab/overview`) — a declarative
  `orbit.view/2` descriptor published through `ctx.ui.publish_view`: a Metric
  Card, a Chart bound to plugin state, Tabs, an editable Form Layout and a safe
  Markdown block. The form action and the button action are registered with
  `ctx.ui.register_action`.
- **UI Lab Console** (`/plugins/ui-lab/console`) — plugin-owned web assets
  (`ui/index.html`, `app.js`, `app.css`) mounted by the Host in a sandboxed
  iframe with an opaque origin. The page uses the Core-provided
  `__orbit__/bridge.js` runtime and talks to the Host through the
  `orbit.ui.bridge/1` services it declared in its manifest.

The plugin uses the SDK only (`orbit.sdk`): it never imports an internal Core
module and has no special privilege. Developer documentation:
`docs-dev/plugin-ui.md`.
