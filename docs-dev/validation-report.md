# Validation report — developer documentation trial

This report records the final real-usage trial required before the developer
documentation can be considered complete: a brand-new plugin was written by
following `docs-dev/` only, the frictions were listed, and the documentation
was corrected.

## 1. Method

**Who wrote the test plugin:** an implementation agent (the same agent that
wrote `docs-dev/`), in one session.

**Subject:** `note-keeper`, a new local plugin with a subject different from
the reference plugins (it keeps short notes). It exposes two tools
(`notes.add`, `notes.list`), one generic capability (`note-feed@1`), one
navigation view, publishes events in its own space and uses configuration and
storage.

**Procedure:**

1. Read only `docs-dev/` (never `documentation/`, never the prompts, never an
   existing plugin as a copy base).
2. Create `plugins/note-keeper/` from scratch: manifest, entry module,
   package, tool module, config schema, capability schemas, i18n catalogue.
3. Write the plugin's own activation test
   (`plugins/note-keeper/tests/test_activation.py`) that starts a real Core on
   a temporary home, lets the watcher install and activate the folder, checks
   the registered view over the admin API, then deactivates it.
4. Run it, fix the plugin, and log every moment where `docs-dev/` did not
   answer a question.

**Honest limitation:** the agent had read the SDK to write `docs-dev/`, so it
was not a naive stranger. The trial therefore measures documentation
completeness and correctness (does the guide answer every question needed to
build and run a plugin?) more than discoverability by a first-time author.
A truly external trial with a developer who has never seen Orbit remains the
best next step.

## 2. Result

```
$ uv run pytest plugins/note-keeper/tests/test_activation.py -q --no-cov
1 passed
```

The plugin was:

- copied into a temporary `$ORBIT_PLUGINS_DIR`;
- validated by the watcher → `Installed` then auto-activated → `Active`
  (a real Core process, driven over the loopback HTTP API);
- accepted by the MANIFEST-001 reconciliations (UI view, 2 tools, 1 generic
  capability);
- deactivated through the admin API → `Disabled`.

Capabilities exposed: 3 (`tool:note-keeper:notes.add@1`,
`tool:note-keeper:notes.list@1`, `generic:note-keeper:note-feed@1`).

The getting-started path was also replayed independently:

- `uv run pytest tests/integration/test_hello_world_plugin.py -q` → 6 passed;
- a real `orbit start` with `examples/hello-world` copied into a temporary
  home → plugin `active` through the admin API;
- the descriptor `PUT`/`GET` documented in the guide → HTTP 200 on a real
  Core.

## 3. Frictions found and their treatment

| # | Friction | Where | Treatment |
|---|---|---|---|
| F1 | Import lines omitted in snippets (`HealthReport`, `CapabilityDefinition`) | `ui-and-lifecycle.md`, `sdk-reference.md` | **Fixed**: added the `HealthReport` import in the health example; the SDK reference states that the value objects are exported by `orbit.sdk`. |
| F2 | No complete `config.schema.json` example | `manifest-reference.md` | **Fixed**: added a real minimal schema and the `assets/i18n/en.json` format. |
| F3 | Ambiguity: `ui.navigation[].id` bare (`main`) vs prefixed (`github-connector.pulls`) while `register_view(id=...)` is bare | `manifest-reference.md`, `ui-and-lifecycle.md` | **Fixed**: documented that both forms are accepted, that the route must match exactly, and that the pair must be unique (verified in `UiBridge._find_declaration`). |
| F4 | The default HTTP port was not stated (the guide used a wrong `8000` first) | `getting-started.md` | **Fixed**: `8420` by default, overridable with `[server] port`; verified against a real Core. |
| F5 | No guidance on how to test a plugin; a test that imports Core helpers violates ARCH-002 (enforced by the global conformity test on every `plugins/**/*.py`) | plugin test | **Fixed in the docs** (a testing section was added to `getting-started.md`) and the plugin now ships a process-level test that speaks HTTP only. |
| F6 | No SDK surface to publish the `orbit.view/1` descriptor: it is an operator/admin `PUT` | `ui-and-lifecycle.md` | **Documented as-is** (operator flow) and **reported** as a product gap (see §4). |
| F7 | `ctx.ui` does not expose the whole design-system contract described in architecture 07 §3.10 | `sdk-reference.md` | **Documented as shipped** and **reported** (see §4). |

## 4. Reference documentation ↔ implementation divergences (reported, not corrected)

`documentation/` was not modified. The following divergences were observed;
each one is a proposal for the documentation owners.

| # | Reference says | Implementation does | Impact / proposal |
|---|---|---|---|
| D1 | 05 §5.1 minimal manifest example uses `orbit.min: "1.0.0"` | The Core in this repository is `0.1.0`, so copying that example yields `InstalledInvalid` (compatibility) | The example is illustrative but traps beginners. Proposal: use a clearly placeholder value or the current Core version. `docs-dev/getting-started.md` warns explicitly. |
| D2 | 07 §3.10: `ctx.ui` is aligned on `tokens`, `components`, `icons`, `notify`, `dialogs`, `navigation`, `search`, `status`, `theme` | `UiAccess` exposes `register_view`, `notify` (`toast`/`push`/`request`/`cancel`), and unusable `navigate`/`on_navigate`; the rest is the UI Host/descriptor side | Proposal: clarify that these are `orbit.ui` (host) capabilities, not Python `ctx.ui` methods. |
| D3 | 12 §3: the plugin event space is written `plugin.<son-id>.*` | The SDK uses `event.<plugin_id>.*` as the event type space (producer identity is `plugin.<id>`) | Naming inconsistency; `docs-dev` uses the implemented `event.<plugin-id>.*`. Proposal: align the reference wording. |
| D4 | 11 §2 example capability reference `tool:github-connector:github.list-prs` | Canonical references carry a major: `tool:github-connector:github.list-prs@1` | Minor; proposal to add `@1` to the example. |
| D5 | 07 §3.8 `connect_external(...) -> McpClientSession` | Both `session = ...` and `await ...` are supported (`_AwaitableValue`/session awaitable) | The implementation is broader than the doc; documented in `docs-dev/tools-and-mcp.md`. |
| D6 | 05 §3: `ui.navigation[].icon` is a Lucide identifier | Only the Core dictionary is accepted; there is no v1 manifest field to declare a plugin-specific icon (already noted in `validation.py`) | A plugin-specific icon is impossible in v1; documented in `docs-dev/manifest-reference.md`. |

## 5. Corrections applied to `docs-dev/`

- `getting-started.md`: correct default port `8420`, note on `[server] port`,
  note on the CLI booting its own Core, a "Testing your plugin" section
  (ARCH-002 applies to plugin tests too).
- `manifest-reference.md`: config schema example, i18n catalogue format,
  navigation id/route clarification.
- `ui-and-lifecycle.md`: `HealthReport` import, navigation id clarification.
- `sdk-reference.md`: `CapabilityUnavailable` wording for `navigate`.

One correction was substantial: the first version of the plugin test imported
Core helpers, which the global ARCH-002 conformity test rejects for every file
under `plugins/`. The testing section was added to the guide and the test was
rewritten to speak HTTP only, then re-run (`1 passed`). The other items are
clarifications, not changed procedures.

## 6. Remaining risks

- No trial by a genuinely external developer (see §1).
- The UI half of the trial stops at navigation registration: the descriptor
  was published manually for `hello-world`, not generated by `note-keeper`.
- External MCP consumption, subprocess runtime and major-version coexistence
  are documented but not exercised by the trial plugin.
- The descriptor publication has no plugin-facing SDK surface; until it
  exists, the "first UI view" is a two-actor flow (plugin + operator).

## 7. Acceptance mapping

| AC | Status | Evidence |
|---|---|---|
| AC1 `docs-dev/` at the root, nine guides, no empty section | PASS | `docs-dev/README.md` + 9 guides; every file has content; no placeholder. |
| AC2 No file under `documentation/` modified | PASS | `git status --short` lists only `core/`, `sdk/`, `ui/`, `tests/`, `plugins/` changes from previous phases and the new `docs-dev/`, `plugins/note-keeper/`, report; no `documentation/` entry. |
| AC3 Getting started creates and activates a minimal plugin | PASS | `tests/integration/test_hello_world_plugin.py` 6 passed; real `orbit start` run → `active`; documented commands replayed. |
| AC4 Manifest and SDK references cover every field and service | PASS | `manifest-reference.md` §1 covers 05 §3; `sdk-reference.md` §1–2 covers all 13 services of `PluginContext` plus identity. |
| AC5 Design-system rules summarised operationally | PASS | `ui-and-lifecycle.md` §6–8 (V-32..V-37, PLUGIN-API-*, PLUGIN-ISO-*, PLUGIN-NAV-*). |
| AC6 Final trial produced a functional new plugin and frictions are listed and treated | PASS | `plugins/note-keeper`, activation test 1 passed, §3 above. |
| AC7 Every code example comes from a running plugin | PASS | Examples are excerpts of `examples/hello-world`, `plugins/github-connector`, `plugins/ci-monitor` and `plugins/note-keeper`. |
| AC8 The report lists frictions, corrections and deferred points | PASS | This document, §3–§6. |
