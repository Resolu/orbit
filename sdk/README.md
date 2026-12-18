# orbit-sdk

Orbit SDK — the **public, versioned contract** exposed to plugins
(`orbit.sdk`, ARCH-002). Independently installable and versioned (SemVer,
DEC-P10/SDK-005); it **never imports `orbit.core` internals** — verified by
an automated non-import test.

## What a plugin sees

The Core builds a `PluginContext` (identity + services) at Initialize and
invalidates it at Destroy (SDK-002): after that, every service call raises
`PluginUnloadedError` — no ghost effect, even through captured proxies or
forgotten subscriptions.

```python
from orbit.sdk import PluginContext, OrbitPlugin

class MyPlugin(OrbitPlugin):
    async def on_initialize(self, ctx: PluginContext) -> None:
        ctx.logger.info("initialized", sdk=ctx.sdk_version)

    async def on_start(self, ctx: PluginContext) -> None:
        ctx.lifecycle.create_task(self._tick(), name="tick")

    async def on_stop(self, ctx: PluginContext) -> None: ...
```

Services of SDK 1.0: `logger`, `config`, `storage`, `resources` (+ `i18n`),
`events`, `lifecycle`. Deliberately absent until phases 05–08: `api`,
`tools`, `mcp`, `capabilities`, `permissions`, `secrets`, `ui` — they will
arrive as backward-compatible MINORs (see `CHANGELOG.md`).

Rules for plugin authors (arch. 07 §6): never import `orbit.core.*` or
`orbit._*`; prefer the async variants in the loop (DEC-P02); treat
`PermissionDenied` as a normal state; never serialise a live SDK object.

## Temporary authorization perimeter of `ctx.events` (phase 05 will change it)

Until the PermissionManager exists, publication/subscription is limited to
the plugin's own namespace (`event.<plugin_id>.*`). This is **provisional**,
not a final authorization decision — do not build on it.

Part of the Orbit uv workspace. See the repository root `README.md`.
