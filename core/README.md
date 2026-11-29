# orbit-core

Orbit Core — generic Python plugin-management core (lifecycle, permissions,
storage, events, HTTP API, MCP, tools, monitoring, UI bridge). Provides
mechanisms only; business logic lives in plugins (ARCH-001).

Part of the Orbit uv workspace. See the repository root `README.md`.

## Logging and structured errors (prompt 01-05, arch. 03 §6, arch. 10 §9)

The `orbit.core.logging` package configures the standard-library `logging`
around the `orbit` root logger:

- **File** (`<orbit-home>/logs/orbit.log`): one JSON object per line — UTC
  ISO 8601 timestamp, level, logger, message, correlation fields
  (`request_id`, `invocation_id`, `plugin_id`, `event_id`) and caller extras.
  Size-based rotation (10 MiB, 5 backups by default) plus age-based retention
  (`logs.retention_days`, default 14, arch. 15 §2.1); purges are journaled.
- **Console** (stderr): human-readable, never JSON, same redaction.
- **Namespaces**: `orbit.core.<component>` for the Core,
  `orbit.plugins.<id>` for plugins (`LoggingSystem.core_logger` /
  `plugin_logger`, or the helpers in `orbit.core.logging.context`).
- **Correlation**: `bind_context(request_id=..., plugin_id=...)` scopes
  (contextvars, nested scopes merge and restore). The automatic SDK-side
  injection (proxies) arrives in phase 03 on top of this API.
- **SEC-004 redaction** (last line of defense, in the formatters): values
  under sensitive keys (`password`, `token`, `secret`, `authorization`, …
  extensible) and **registered secret values** (`LoggingSystem.register_secret`)
  are replaced by `[REDACTED]` — in fields, nested structures and messages.

**These logs are diagnostic and rotating — they are NOT the AuditLog**
(arch. 12 §7). The AuditLog (phase 05, prompt 05-01) is a separate
**append-only proof** system whose entries can be neither modified nor
deleted; diagnostic logs rotate and get purged. This package deliberately
provides no audit mode.

**Structured errors** (`orbit.core.errors`): `OrbitError` carries a canonical
code from the **closed catalogue** (arch. 10 §9: `NOT_FOUND`, `PLUGIN_INACTIVE`,
`CAPABILITY_UNAVAILABLE`, `UNAUTHENTICATED`, `PERMISSION_DENIED`,
`VALIDATION_FAILED`, `RATE_LIMITED`, `PLUGIN_ERROR`, `TIMEOUT`, `INTERNAL`),
a message, optional schematised `details` and `request_id`. The conversion
function `structured_from_exception` is the boundary guard of
API-ERR-001/002: the full exception (message, stack, system paths) stays in
the Core logs; the exposed representation contains none of it.

