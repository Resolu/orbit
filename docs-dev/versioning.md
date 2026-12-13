# Versioning and compatibility

## 1. SemVer everywhere (DEC-P10)

Orbit uses SemVer `MAJOR.MINOR.PATCH` for four families (18 §1):

| Version | Meaning | Where it is declared |
|---|---|---|
| Orbit Core | The product | Announced by the discovery API |
| Orbit SDK | The `orbit.sdk` public contracts | Manifest `sdk.min`; exposed as `ctx.sdk_version` |
| Plugin | Your plugin | Manifest `version` |
| Capability contract | api/tool/mcp/generic/event | Capability reference `@<major>` + `version` field |

`apiVersion` is a fifth dimension: the version of the **manifest format**
itself (currently `1`).

Bump rules for your plugin:

| Change | Version |
|---|---|
| Fix, no contract change | PATCH |
| New optional capability, new route, new tool | MINOR |
| Removed capability, changed payload semantics, renamed tool | MAJOR |

## 2. `orbit.min` / `orbit.max` / `apiVersion` (MANIFEST-003)

```yaml
orbit:
  min: "0.1.0"      # inclusive
  max: "2.0.0"      # EXCLUSIVE
sdk:
  min: "1.9.0"
```

- The Core checks at validation that the running version is within
  `[orbit.min, orbit.max)`.
- `orbit.max` is **always excluded**. Without `orbit.max`, the plugin stays
  compatible as long as the Core understands its `apiVersion`.
- `sdk.min` must be lower than or equal to the shipped SDK version.
- `apiVersion` locks the manifest format: the Core reads versions ≤ its own
  and explicitly refuses newer ones.
- Compatibility is checked **at load only** (COMPAT-002): a plugin compatible
  when loaded stays loaded; contracts do not change under its feet without a
  restart.

Practical guidance for this repository (Core `0.1.0`, SDK `1.9.0`): use
`orbit.min: "0.1.0"`, omit `orbit.max` unless you have a real reason, and
`sdk.min` equal to the oldest SDK whose features you use. A manifest copied
from an architecture example with `orbit.min: "1.0.0"` is `InstalledInvalid`
against a `0.1.0` Core.

## 3. Capability majors are identities (COMPAT-001/003)

`generic:my-plugin:pr-feed@1` and `@2` are two distinct capabilities:

- back-compatible evolution (optional field) = MINOR inside the same `@major`;
- breaking change (field removed, semantics changed) = a new `@major`.

Grants are per major version: moving from `@1` to `@2` requires a **new
authorization** (COMPAT-003) by design: a breaking contract must never
silently inherit the rights of its predecessor. Keep `@1` exposed during the
transition if you want existing consumers to keep working.

## 4. SDK deprecation (SDK-005)

The SDK is versioned independently of the Core:

- `experimental_*` symbols may change in a MINOR with no guarantee;
- a `@deprecated` API stays functional for **at least 2 minor versions**, then
  is removed in the next MAJOR;
- a plugin needing a newer SDK than the Core provides is refused at load with
  an explicit message (`sdk.min` > shipped version).

What you should do: read `sdk/CHANGELOG.md` when you update a plugin, avoid
`experimental_*` in production code, and raise `sdk.min` only when you
actually use a newer symbol.

## 5. Compatibility matrix in practice

```text
                      Core 1.x          Core 2.x
plugin (min 1, max 2)  compatible        incompatible → refused with cause
plugin (min 1, no max) compatible        compatible if apiVersion understood
manifest apiVersion 1 readable          readable (format retention)
manifest apiVersion 2 explicit refusal  readable
```

## 6. Refusal experience

An incompatible plugin is never half-loaded: it lands in `InstalledInvalid`
with a readable cause ("requires Orbit ≥ 1.4, currently 1.2") and the UI
offers the options (update Orbit, get a compatible plugin version).

## 7. Retention and migrations

- The Core supports at least the two last manifest `apiVersion`s
  (COMPAT-005).
- Core storage migrations are automatic at startup with a backup.
- Capability migrations between majors are the **provider's** job: keep both
  majors exposed during the transition (see
  [`updating-a-plugin.md`](updating-a-plugin.md)).

## 8. Checklist

- [ ] `version` follows SemVer and reflects the actual contract change.
- [ ] `orbit.min` ≤ the Core I test against; `orbit.max` only if needed.
- [ ] `sdk.min` is the oldest SDK that provides what I use.
- [ ] A breaking capability change ships a new `@major`, not a silent edit.
- [ ] I read the SDK changelog before raising `sdk.min`.
