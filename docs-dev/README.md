# Orbit plugin developer documentation

This directory is the **author-facing** documentation of Orbit: how to write,
install, debug and update a plugin. It is a derived product of the internal
reference documentation (`documentation/`, the source of truth) and of the
running code (`core/`, `sdk/`, `plugins/`, `tests/`).

## Language

**English.** The Orbit interface is English (I18N-001), every user-visible
string a plugin produces is English, and this documentation follows the same
convention so that the examples can be copied verbatim. Rule identifiers
(`ARCH-*`, `SDK-*`, `CAP-*`, `PERM-*`, `MANIFEST-*`, `PLUGIN-*`, `V-32..V-37`)
are quoted as-is so a reader can trace them back to the reference documents.

## Who this is for

- You are writing your first plugin and want it running in 15 minutes:
  [`getting-started.md`](getting-started.md).
- You need the exact manifest field or SDK method:
  [`manifest-reference.md`](manifest-reference.md),
  [`sdk-reference.md`](sdk-reference.md).
- You are wiring views, background work or health reporting:
  [`ui-and-lifecycle.md`](ui-and-lifecycle.md).
- You are choosing between a declarative and a web view, or using the bridge:
  [`plugin-ui.md`](plugin-ui.md).
- Your plugin needs a capability, a tool or an MCP server it does not own:
  [`permissions.md`](permissions.md), [`tools-and-mcp.md`](tools-and-mcp.md).
- You are publishing a version or replacing an installed folder:
  [`versioning.md`](versioning.md), [`updating-a-plugin.md`](updating-a-plugin.md).
- You want to know what was validated and what was left open:
  [`validation-report.md`](validation-report.md).

## Guide map

| Guide | What it answers |
|---|---|
| [`getting-started.md`](getting-started.md) | Minimal plugin, install by folder copy, activation, first view, beginner errors |
| [`manifest-reference.md`](manifest-reference.md) | Every `orbit.plugin.yaml` field, the five validation controls, profile examples |
| [`sdk-reference.md`](sdk-reference.md) | `PluginContext` and every service: signatures, semantics, canonical errors, sync/async |
| [`ui-and-lifecycle.md`](ui-and-lifecycle.md) | Lifecycle states seen by the plugin, Initialize/Start split, traced tasks, health, `ctx.ui`, isolation, navigation, V-32..V-37 |
| [`plugin-ui.md`](plugin-ui.md) | Declarative vs web views, `orbit.view/2`, web assets, bridge runtime and capabilities, publishing a view, registering actions, editable configuration, testing, limits and security |
| [`permissions.md`](permissions.md) | Discovery ≠ authorization, non-blocking `request_access`, degraded mode, `PermissionDenied` as a normal state, revocation, `permissions.recommended` |
| [`tools-and-mcp.md`](tools-and-mcp.md) | Exposing a tool, `dangerous` tools, consuming a native tool, exposing MCP, consuming an external MCP server |
| [`versioning.md`](versioning.md) | SemVer for Core/SDK/plugin/contracts, `orbit.min/max`, `apiVersion`, capability majors, SDK deprecation |
| [`updating-a-plugin.md`](updating-a-plugin.md) | Folder replacement, data migrations, major coexistence, what consumers see during an update |
| [`validation-report.md`](validation-report.md) | The final real-usage trial: who wrote the test plugin, the frictions found, what was fixed |

## Conventions used in the examples

- Every code block comes from a plugin that actually runs:
  `examples/hello-world`, `plugins/github-connector`, `plugins/ci-monitor`
  and `plugins/note-keeper` (the plugin written for the final trial).
  Nothing here is untested pseudo-code.
- Plugin code imports **only** `orbit.sdk` (ARCH-002). Importing
  `orbit.core.*` or `orbit._*` is forbidden and a plugin that does it is
  rejected.
- Paths are relative to the Orbit repository unless stated otherwise.
- `$ORBIT_HOME` defaults to `~/.orbit`; `$ORBIT_PLUGINS_DIR` defaults to
  `$ORBIT_HOME/plugins` (architecture 02 §3).

## Version baseline of this documentation

| Element | Version in this repository |
|---|---|
| Orbit Core | `0.1.0` |
| Orbit SDK | `1.13.0` |
| Manifest `apiVersion` | `1` |
| `orbit.ui` contract | `1.1.0` |

A plugin is validated against these values: `orbit.min` must be lower than or
equal to the running Core version, `sdk.min` lower than or equal to the SDK
version, and `apiVersion` must be a version the Core understands
(MANIFEST-003).

## What this documentation is not

It is not the architecture specification. It does not redefine the Core
components, the decisions (`DEC-*`) or the design system rules; it tells you
what to do as a plugin author, when to do it, and which error to expect. When
the reference documentation and the implemented behaviour disagree, the
disagreement is reported in [`validation-report.md`](validation-report.md) and
in the project report, never silently worked around here.
