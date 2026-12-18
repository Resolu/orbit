# Manifest reference (`orbit.plugin.yaml`)

The manifest is the declarative contract between your plugin and the Core:
the Core validates it **before importing any of your code** (MANIFEST-005).
It is YAML, strictly validated against the JSON Schema of its `apiVersion`
(DEC-P03). Unknown fields are rejected (`additionalProperties: false`).

## 1. Field reference

Based on architecture 05 §3 and the schema shipped with the Core
(`core/src/orbit/core/manifest/schema/orbit-plugin-manifest.schema.json`).

| Field | Required | Type / rules | What the Core does with it |
|---|---|---|---|
| `apiVersion` | yes | integer, currently `1` | Rejects an unknown/newer version explicitly (18 §3) |
| `id` | yes | `^[a-z][a-z0-9-]{0,62}$`, immutable | Identity of the plugin, namespace of capacities and data |
| `name` | yes | text ≤ 100 | Display |
| `version` | yes | SemVer 2.0.0 | Update decision (08 §7) |
| `description` | yes | text ≤ 500 | Display |
| `author` | no | text ≤ 200 | Display |
| `homepage` | no | `http(s)://` URL ≤ 500 | Display |
| `license` | no | text ≤ 100 | Display |
| `orbit.min` | yes | SemVer, inclusive | Compatibility control |
| `orbit.max` | no | SemVer, **exclusive** | Compatibility control (MANIFEST-003) |
| `sdk.min` | yes | SemVer | Refuses if the shipped SDK is older |
| `entry.module` | yes | Python dotted module name | Module imported at Load |
| `entry.factory` | yes | Python identifier | Symbol called once (PLUGIN-CLS-001) |
| `runtime.mode` | no (default `in-process`) | `in-process` or `subprocess` | Runtime selection (09) |
| `runtime.cpu_heavy` | no (default `false`) | boolean | Handlers run through an executor by default (09 §2.1) |
| `runtime.python` | subprocess only | version spec | Interpreter of the dedicated venv |
| `runtime.dependencies` | subprocess only | relative path | Requirements file installed in the venv |
| `dependencies.python` | conditional | version spec | Checked at load / venv creation |
| `dependencies.packages[]` | conditional | `{name, version?, optional?}` | Installed in the venv or checked in the shared env (08 §5) |
| `dependencies.system[]` | no | `{name, reason?}` | Displayed at installation; **not verified automatically in v1** |
| `permissions.recommended[]` | no | capability references | Suggestions shown at installation; never a right (DEC-V11) |
| `capabilities[]` | no | see §2 | Registered at activation, reconciled with your Initialize (MANIFEST-001) |
| `ui.version` | no | SemVer | Compatibility of the `orbit.ui` contract (PLUGIN-API-003) |
| `ui.entry` | no | `orbit://...` route | Root route of the plugin |
| `ui.navigation[]` | no | see §2 | Navigation entries; reconciled with `ctx.ui.register_view` |
| `ui.notifications[]` | no | `{id, targets[]}` | Only declared routes may be notification targets (CUI-1317) |
| `config.schema` | no | relative path to a JSON Schema | Validates the plugin configuration (15) |
| `config.defaults` | no | object | Default values merged under the user's configuration |
| `recommends.tools[]` | no | capability references | Displayed at activation; the user then activates them (14 §4) |

## 2. Structured blocks

### 2.1 `capabilities[]`

Each entry declares one exposed capability:

```yaml
capabilities:
  - kind: api                # api | tool | mcp | generic
    name: pulls
    version: "1"             # major version of the contract
    description: Pull-request API surface (read route and synchronisation route).
  - kind: tool
    name: github.list-prs
    description: Lists the simulated pull requests.
    inputSchema: schemas/capabilities/github.list-prs.schema.json
  - kind: mcp
    name: tool.list-prs
    description: MCP tool exposing the pull-request list.
  - kind: generic
    name: pr-feed
    version: "2"
    description: Pull-request feed contract consumed by other plugins.
    contract: schemas/capabilities/pr-feed.v2.schema.json
```

(from `plugins/github-connector/orbit.plugin.yaml`)

`kind: event` is not allowed here: events are granted objects
(`event:publish:<pattern>`), not exposed capabilities.

### 2.2 `ui`

```yaml
ui:
  version: "1.0.0"
  entry: "orbit://plugins/github-connector/"
  navigation:
    - id: github-connector.pulls        # lowercase, dots/dashes
      label: Pull requests
      icon: git-pull-request           # declared Lucide icon (ICON-001/008)
      section: default                 # "default" = PLUGINS section
      route: /plugins/github-connector/pulls
      permission: plugin.github-connector.view
      title: Pull requests
      description: Simulated pull requests tracked by the connector.
  notifications:
    - id: github-connector.synced
      targets: ["/plugins/github-connector/pulls"]
```

Implementation notes (checked against the code):

- `icon` must be a declared standard icon. The v1 manifest has no field to declare
  a plugin-specific icon, so an unknown icon name is a validation error
  (ICON-008). The dictionary includes `bot`, `workflow`, `list-todo`,
  `git-pull-request`, `hammer`, `container`, `ticket`, `terminal`, `settings`,
  `search`, `activity`, `bell`, `history`, `book-open`, `plug-zap`, `plug-off`,
  `circle-help`, `external-link`, `circle-alert`, `triangle-alert`,
  `circle-check`, `info` and a few more.
- `route` must be an absolute internal path (`/...`).
- The navigation `id` may be written either bare (`main`) or prefixed
  (`github-connector.pulls`). Both are accepted, but the entry's `route`
  must be exactly the route passed to `ctx.ui.register_view`, and the pair
  (id, route) must match exactly once (MANIFEST-001). Pick one form and stay
  consistent inside the plugin.
- Every navigation entry must be registered in Initialize, and every
  registered view must be declared here (MANIFEST-001).

### 2.3 `config`

```yaml
config:
  schema: schemas/config.schema.json
  defaults:
    greeting: Hello from Orbit!
    tick_interval_seconds: 60.0
```

The schema is a standard JSON Schema validated against the merged values
(defaults + user `config.toml` + Core overrides, 15 §2). A minimal, real
schema (`examples/hello-world/schemas/config.schema.json`):

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "Hello World Plugin Configuration",
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "greeting": { "type": "string", "minLength": 1 },
    "tick_interval_seconds": { "type": "number", "minimum": 0.05 }
  },
  "required": ["greeting"]
}
```

Users override values in `data/plugins/<id>/config.toml`; your plugin reads
them with `ctx.config.get_async("key", default)`.

### 2.4 `assets/i18n` (not a manifest field, but expected next to it)

If you call `ctx.resources.i18n.t(...)`, ship `assets/i18n/en.json`:

```json
{
  "view.main.label": "Hello World",
  "view.main.title": "Hello World",
  "view.main.status.label": "Plugin status",
  "lifecycle.started": "Hello World plugin started",
  "items.count": { "one": "{count} item", "other": "{count} items" }
}
```

(from `examples/hello-world/assets/i18n/en.json`)

## 3. The five validation controls (05 §6)

Validation runs before any import, in this order:

1. **Syntax** — YAML parses (safe parser) and conforms to the JSON Schema of
   `apiVersion`; a newer `apiVersion` is rejected explicitly.
2. **Identity** — `id` is unique among the plugins known to the directory and
   the registry (MANIFEST-002).
3. **Compatibility** — running Core version ∈ `[orbit.min, orbit.max)` and
   `sdk.min` ≤ shipped SDK version.
4. **Structure** — mandatory files present: the entry module on disk (never
   imported here), referenced requirement files, configuration schema.
5. **Coherence** — internal references resolve: capability schema files,
   well-formed capability references, declared icons, notification targets
   declared in `ui.navigation`.

Any failure puts the plugin in `InstalledInvalid`, with a readable cause
(control, field, message) shown in the plugin detail. Correcting the folder
re-runs the validation automatically.

## 4. Coherence rules for plugin authors

| Rule | What you must ensure |
|---|---|
| MANIFEST-001 | Every declared `api/tool/mcp/generic` capability is actually registered during `on_initialize`; every UI view declared is registered; the reverse is signalled too |
| MANIFEST-002 | One `id` per plugin; two folders with the same id → the second is rejected |
| MANIFEST-003 | `orbit.max` is exclusive; without `orbit.max`, the plugin stays compatible as long as `apiVersion` is understood |
| MANIFEST-004 | Every capability has a description and, when the type allows it, a payload schema |
| MANIFEST-005 | Validation happens before any code import: never put a side effect in the entry module |

## 5. Profiles (04 §8)

The same manifest fields express the documented profiles:

| Profile | Exposes | Consumes | Runtime |
|---|---|---|---|
| Connector (GitHub) | API, tools, events | HTTP out, storage | in-process |
| Automation (workflow) | Generic capabilities, API | Tools, other plugins' capabilities | in-process |
| MCP bridge | MCP tools/resources/prompts | External MCP servers | in-process or subprocess |
| Heavy processing (AI, data) | API, tools | Storage, heavy libraries | subprocess + venv |
| Native tool provider | Tools | — | in-process, virtual `core` provider |

### 5.1 Connector profile manifest (real: `plugins/github-connector`)

```yaml
apiVersion: 1
id: github-connector
name: GitHub Connector
version: 1.0.0
description: Simulated GitHub connector exposing API routes, tools, MCP, a view and the pr-feed capability.
orbit:
  min: "0.1.0"
  max: "2.0.0"
sdk:
  min: "1.9.0"
entry:
  module: plugin
  factory: create_plugin
runtime:
  mode: in-process
```

### 5.2 Consumer profile manifest (real: `plugins/ci-monitor`)

```yaml
apiVersion: 1
id: ci-monitor
name: CI Monitor
version: 0.1.0
description: Consumes the pr-feed contract of another plugin and degrades cleanly when access is missing or revoked.
orbit:
  min: "0.1.0"
  max: "2.0.0"
sdk:
  min: "1.9.0"
entry:
  module: plugin
  factory: create_plugin
permissions:
  recommended:
    - tool:core:time.now@1
    - event:publish:ci-monitor.*
capabilities:
  - kind: api
    name: feed
    version: "1"
    description: Status and refresh routes of the pr-feed consumer.
```

### 5.3 Subprocess profile (shape from architecture 05 §5.2)

```yaml
runtime:
  mode: subprocess
  python: ">=3.12"
dependencies:
  packages:
    - name: torch
      version: ">=2.2"
```

In subprocess mode the plugin runs in its dedicated venv and talks to the
Core through the Host Agent (JSON-RPC over stdio); the exposure contract is
identical.

## 6. Common mistakes

- Setting `orbit.min` to a version above the Core you run (`0.1.0` here) →
  `InstalledInvalid`, compatibility cause.
- Declaring a capability in the manifest but registering it outside
  Initialize → activation fails with a MANIFEST-001 gap.
- Using an icon absent from the standard dictionary → validation error.
- Putting a `source:`/`provider:` field in an SDK registration → rejected
  (PERM-004: the Core stamps the identity).
- Referencing a schema path that does not exist → coherence control failure.
