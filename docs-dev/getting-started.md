# Getting started — write a plugin in 15 minutes

This walkthrough takes you from an empty folder to an active plugin with a
visible navigation view. Every file shown is the real content of the
`hello-world` demonstration plugin (`examples/hello-world`), which is
installed and activated by the integration suite
(`tests/integration/test_hello_world_plugin.py`).

## 0. Prerequisites

| Requirement | Why |
|---|---|
| `uv` | Runs the workspace and its tools (see the repository README) |
| Python ≥ 3.12 | Supported by the Core and the SDK |
| An Orbit checkout | `uv sync` at the repository root installs `orbit-core` and `orbit-sdk` |

Optional: `make test` must be green before you start so you know a failure
later comes from your plugin.

## 1. Where a plugin lives

A plugin is a **self-contained folder** (STRUCT-001) scanned from the plugin
directory:

- `$ORBIT_PLUGINS_DIR` if set, otherwise `$ORBIT_HOME/plugins`;
- `$ORBIT_HOME` defaults to `~/.orbit` (`%APPDATA%\orbit` on Windows).

In this repository, `plugins/` and `examples/` are ordinary source folders;
they are only scanned by the Core when you point `ORBIT_PLUGINS_DIR` at them
or copy a plugin into the Orbit home.

```
my-plugin/
├── orbit.plugin.yaml     # manifest (mandatory)
├── plugin.py             # entry module: the factory (mandatory)
├── my_plugin/            # your code (any importable package name)
│   ├── __init__.py
│   └── plugin.py         # the plugin class
├── assets/               # icons, i18n catalogues, templates (read via ctx.resources)
├── schemas/              # config schema and capability payload schemas
└── requirements.txt      # pip requirements (optional, in-process shared env)
```

## 2. The minimal skeleton

### 2.1 The manifest

`examples/hello-world/orbit.plugin.yaml`:

```yaml
apiVersion: 1
id: hello-world
name: Hello World
version: 0.1.0
description: Minimal reference plugin validating the Orbit SDK contract.
orbit:
  min: "0.1.0"
sdk:
  min: "1.0.0"
entry:
  module: plugin
  factory: create_plugin
ui:
  version: "1.0.0"
  navigation:
    - id: main
      label: Hello World
      icon: bot
      route: /plugins/hello-world/main
config:
  schema: schemas/config.schema.json
  defaults:
    greeting: Hello from Orbit!
    tick_interval_seconds: 60.0
```

Mandatory fields: `apiVersion`, `id`, `name`, `version`, `description`,
`orbit.min`, `sdk.min`, `entry.module`, `entry.factory`. Everything else is
optional. The `ui` and `config` blocks above exist because the plugin
registers a view and reads configuration; drop them if you do neither.
`orbit.min: "0.1.0"` matches the Core shipped in this repository: a value
higher than the running Core makes the plugin `InstalledInvalid` with a
compatibility cause.

### 2.2 The factory

`examples/hello-world/plugin.py`:

```python
"""Entry point for the ``hello-world`` demonstration plugin."""

from __future__ import annotations

from orbit_plugin.plugin import HelloWorldPlugin

from orbit.sdk import OrbitPlugin


def create_plugin() -> OrbitPlugin:
    """Return a fresh ``HelloWorldPlugin`` instance (PLUGIN-CLS-001)."""
    return HelloWorldPlugin()
```

The Core imports `entry.module` and calls `entry.factory` exactly once per
activation (PLUGIN-CLS-001). The module must have **no side effect at import
time** (PLUGIN-CLS-005).

### 2.3 The plugin class

`examples/hello-world/orbit_plugin/plugin.py` (abridged to the two hooks that
matter here):

```python
from orbit.sdk import PluginContext


class HelloWorldPlugin:
    async def on_initialize(self, ctx: PluginContext) -> None:
        """Register the declared navigation view; no background work."""
        label = ctx.resources.i18n.t("view.main.label")
        self.view_id = ctx.ui.register_view(
            id="main",
            label=label,
            icon="bot",
            route="/plugins/hello-world/main",
        )

    async def on_start(self, ctx: PluginContext) -> None:
        """Read config, round-trip storage, publish event, start a traced task."""
        greeting = str(await ctx.config.get_async("greeting", "Hello from Orbit!"))
        previous = await ctx.storage.get_async("hello", "state")
        activations = int(previous.get("activations", 0)) + 1 if previous else 1
        await ctx.storage.set_async(
            "hello", "state", {"greeting": greeting, "activations": activations}
        )
        ctx.events.publish(
            "event.hello-world.started",
            {"greeting": greeting, "activations": activations, "view_id": self.view_id},
        )
        ctx.logger.info(
            ctx.resources.i18n.t("lifecycle.started"),
            greeting=greeting,
            activations=activations,
        )
```

The `on_pause`, `on_resume` and `on_stop` hooks follow the same file; the Stop
hook cancels the traced task and is idempotent (PLUGIN-CLS-002/004).

## 3. Install by copying the folder

The installer is a folder watcher: copying a valid folder is installing.

```sh
# From the repository root
export ORBIT_HOME=/tmp/orbit-home
mkdir -p "$ORBIT_HOME/plugins"
cp -r examples/hello-world "$ORBIT_HOME/plugins/hello-world"
```

What happens next depends on the `[plugins] auto_activate` setting, which is
**true by default**: the plugin is validated, registered and activated
(`Installed` → `Active`). With `auto_activate = false` it stays `Installed`
until you activate it.

Do **not** edit `hello-world/.orbit/`: that folder belongs to the Core
(STRUCT-002).

## 4. Activate it

### Option A — automatic (default)

Just start the Core with the folder in place; the watcher installs and
activates it.

### Option B — explicit

With the Core running (`uv run orbit start` in another terminal), the admin
API is available on loopback at port `8420` by default (override it with
`[server] port` in `$ORBIT_HOME/config/orbit.toml`). The bearer token is
generated at first launch and stored at
`$ORBIT_HOME/state/loopback-token`:

```sh
TOKEN=$(cat "$ORBIT_HOME/state/loopback-token")
curl -s -H "Authorization: Bearer $TOKEN" \
  -X POST "http://127.0.0.1:8420/api/core/plugins/hello-world/activate"
curl -s -H "Authorization: Bearer $TOKEN" \
  "http://127.0.0.1:8420/api/core/plugins/hello-world"
```

The `GET` detail shows the registry state (`active`), the active
registrations and the error cause if any. The same operations exist on the
CLI: `uv run orbit plugins list`, `uv run orbit plugins activate hello-world`.
The CLI boots its own Core instance to run the command, so use it when no
Core is already listening on the same port (otherwise use the admin API
above).

## 5. Your first UI view

A plugin view has **two halves**:

1. **Navigation** — registered by the plugin during Initialize with
   `ctx.ui.register_view(...)` and declared in the manifest under
   `ui.navigation` (PLUGIN-NAV-001). The Core checks that both agree
   (MANIFEST-001).
2. **Content** — a declarative `orbit.view/1` descriptor, data rendered by the
   UI Host (DEC-T10). It is served by the Core at
   `GET /api/plugins/<plugin-id>/ui/views/<view-id>/descriptor` and published
   with `PUT` on the same path (revision strictly increasing).

Navigation registration, exactly as `hello-world` does it:

```python
self.view_id = ctx.ui.register_view(
    id="main",
    label=ctx.resources.i18n.t("view.main.label"),
    icon="bot",
    route="/plugins/hello-world/main",
)
```

The descriptor below is a reduced copy of the one published by the
vertical-slice harness (`tests/e2e/slice_harness.py`); the reduced form was
published and read back on a real Core (HTTP 200) during the final trial:

```json
{
  "format": "orbit.view/1",
  "view_id": "hello-world.main",
  "revision": 1,
  "locale": "en",
  "state": { "greeting": "Hello from Orbit!", "activations": 1, "status": "running", "ready": true },
  "root": {
    "id": "main-panel",
    "type": "Panel",
    "variant": "standard",
    "children": [
      { "id": "title", "type": "Text", "variant": "title-md", "text": { "key": "view.main.title" } },
      {
        "id": "status-value", "type": "Status Indicator", "variant": "dot-label",
        "state": "running", "label": { "key": "state.running" },
        "a11y": { "name_key": "view.main.status.label" }
      }
    ]
  }
}
```

Publish and read it back:

```sh
TOKEN=$(cat "$ORBIT_HOME/state/loopback-token")
curl -s -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -X PUT "http://127.0.0.1:8420/api/plugins/hello-world/ui/views/main/descriptor" \
  --data @descriptor.json
curl -s -H "Authorization: Bearer $TOKEN" \
  "http://127.0.0.1:8420/api/plugins/hello-world/ui/views/main/descriptor"
```

Rules that bite: the descriptor `view_id` must be `<plugin-id>.<view-id>`
(`hello-world.main`, not `main`), every node `id` is unique, unknown node
types or properties are rejected (the schema is closed), and the
`revision` must strictly increase on each publication.

## 6. Verify the whole path

The shortest honest verification is the integration test of the example:

```sh
uv run pytest tests/integration/test_hello_world_plugin.py -q
```

It copies the plugin folder, waits for `Installed`, activates it, and asserts
`Active`, the registered view, the emitted event, the storage write and the
lifecycle transitions (Stop, deactivate, restart persistence).

For your own plugin, the same recipe is: copy the folder into a temporary
`$ORBIT_PLUGINS_DIR`, start the Core, and check `GET /api/core/plugins/<id>`
(or read `orbit plugins list`).

## 6.1 Testing your plugin

Two levels are enough in practice:

1. **Static check** — start the Core with the folder in place and read
   `GET /api/core/plugins/<id>`: an `InstalledInvalid` or `Failed` state with
   its cause already tells you what is wrong (manifest control, MANIFEST-001
   gap, hook exception).
2. **Process-level test** — the plugin ships its own test that starts a real
   Core on a temporary home and drives it over HTTP:
   `plugins/note-keeper/tests/test_activation.py`.

```python
# essence of the test (no Orbit import at all):
process = subprocess.Popen(
    [sys.executable, "-m", "orbit.core.cli", "start"],
    env={**os.environ, "ORBIT_HOME": str(home)},
)
# ... wait for home/state/loopback-token, then:
# GET  /api/core/plugins            -> the plugin becomes "active"
# GET  /api/core/plugins/<id>       -> "ui.view.<id>.<view>" registered
# POST /api/core/plugins/<id>/deactivate -> "disabled"
```

**ARCH-002 also applies to your tests**: every `.py` file under a plugin
folder is checked by the global conformity test, which rejects imports of
`orbit.core.*` or `orbit._*`. Import `orbit.sdk` (or speak HTTP to the Core)
even in your test code.

```sh
uv run pytest plugins/note-keeper/tests/test_activation.py -q --no-cov
```

## 7. Beginner errors and what they mean

| Symptom | Cause | Fix |
|---|---|---|
| State `InstalledInvalid` immediately after copy | The manifest failed one of the five controls (syntax, identity, compatibility, structure, coherence) | Read the cause in the plugin detail (`error_cause`); fix the manifest or the referenced file |
| `InstalledInvalid`, compatibility cause | `orbit.min` above the running Core (e.g. `"1.0.0"` while the Core is `0.1.0`), `orbit.max` excluding it, or `sdk.min` above the shipped SDK | Align the ranges with the Core you run against (MANIFEST-003) |
| `InstalledInvalid`, structure cause | `entry.module` file missing, or a referenced schema/icon absent | Check that every path in the manifest exists inside the plugin folder |
| Activation ends in `Failed` with a MANIFEST-001 gap | You declared `capabilities:` (api/tool/mcp/generic) but did not register them during Initialize (or registered something undeclared) | Make `on_initialize` register exactly what the manifest declares |
| `CapabilityExposeError: only available during Initialize` | A `register_*` call happened in `on_start` or later | Move every registration into `on_initialize` |
| `PermissionDenied` on a native tool or another plugin | Default refusal (PERM-001): no grant exists yet | This is normal. Request access, keep running degraded (see [`permissions.md`](permissions.md)) |
| UI view missing from the sidebar | The manifest does not declare `ui.navigation`, or the plugin is not active | Declare the view and check the plugin state |
| `UiRegistrationError` on an icon | The icon is not in the standard icon dictionary (ICON-001/ICON-008) | Use a declared Lucide icon such as `bot`, `activity`, `book-open` |
| `ModuleNotFoundError: orbit.core` | The plugin imported the Core directly | Import `orbit.sdk` only (ARCH-002) |

Next: [`manifest-reference.md`](manifest-reference.md) for every field,
[`sdk-reference.md`](sdk-reference.md) for the services.
