"""Canonical SDK errors (prompt 03-01, arch. 07 §7).

These exceptions are the **public** error contract of ``orbit.sdk``: a plugin
only ever sees them (plus standard Python builtins for plugin-side bugs).
The Core-internal exceptions never cross the boundary — every proxy converts
what happens behind it into one of the errors below.

SemVer (SDK-005, arch. 18 §2.1): the set of exported symbols and their
signatures are versioned; an addition is a MINOR, a removal or a signature
change is a MAJOR preceded by a deprecation period of at least two MINOR.
"""

from __future__ import annotations

__all__ = [
    "CapabilityExposeError",
    "CapabilityNotFound",
    "CapabilityUnavailable",
    "OperationTimeout",
    "PermissionDenied",
    "PluginUnloadedError",
    "QuotaExceeded",
    "RouteError",
    "SdkError",
    "ToolError",
    "UiRegistrationError",
    "ValidationFailed",
]


class SdkError(Exception):
    """Base class of every canonical SDK error (arch. 07 §7).

    A plugin may catch :class:`SdkError` to handle any SDK-level failure;
    the concrete subclasses carry the canonical meaning documented in
    arch. 07 §7. The Core never raises a subclass of ``SdkError`` for its
    own internal faults: those are converted (or isolated) behind the
    proxies (GLOB-003).
    """


class PermissionDenied(SdkError):
    """Authorization absent or revoked at invocation time (arch. 07 §7).

    Raised by the proxies when the Core-side check refuses the operation
    (arch. 03 §4, sequence *identification → authorization*). Treat this as
    a normal state (arch. 07 §6): since prompt 05-02 the full
    PermissionManager policy applies (arch. 12 §3 — refus par défaut): a
    capability of another plugin, a native tool, a foreign event type or a
    subscription to the events of others is refused unless a human grant
    covers the object. Every refusal is audited in the append-only
    AuditLog (PERM-007).
    """


class CapabilityNotFound(SdkError):
    """The provider is stopped or the capability was removed (arch. 07 §7)."""


class CapabilityUnavailable(SdkError):
    """The provider is ``Paused``/``Degraded`` or currently stopping
    (arch. 07 §7).

    In SDK 1.0 this is also raised when a service is present on the
    context but its host-side provider was not wired by the Core (e.g. a
    minimal deployment) — the service exists, its provider is unavailable.
    """


class OperationTimeout(SdkError):
    """A timeout fired on the guarded operation (arch. 07 §7, GLOB-003).

    The guarded call was abandoned: for the async variants the underlying
    coroutine is cancelled; for the sync variants the worker thread keeps
    running in the background (documented limit of the in-process runtime,
    arch. 09 §2.2 — detection is a posteriori).
    """


class PluginUnloadedError(SdkError):
    """An SDK operation was attempted after the Destroy step (SDK-002,
    arch. 07 §2/§6).

    Every service proxy of a destroyed :class:`~orbit.sdk.PluginContext`
    raises this error: no ghost effect may survive the plugin unload —
    including through references captured by the plugin (proxies held in
    closures, ``on_change``/``subscribe`` callbacks never unsubscribed).
    """


class QuotaExceeded(SdkError):
    """A quota limit was exceeded (arch. 07 §7, arch. 12 §8).

    Wired by prompt 05-02 for the capability invocations: the frequency
    quota per (consumer, capability) and the payload-size quota per
    capability kind. Quotas are a **stability** mechanism, not a security
    one (arch. 12 §8): one saturated consumer never penalises the others,
    and a quota refusal is journalised (audit + logs) but never cached.
    """


class ValidationFailed(SdkError):
    """An invocation payload does not conform to the declared input schema
    (prompt 06-01, arch. 14 §8, TOOL-001).

    The validation runs **before** the handler (defense in depth, arch. 17
    §4): the plugin code of the provider never sees an invalid payload.
    The same canonical error is raised for every schema-governed capability
    kind — an invocation payload that is not JSON-ready is refused the same
    way. The message names the offending fields, never a Core-internal
    traceback.
    """


class ToolError(SdkError):
    """A tool handler failed while executing (prompt 06-01, arch. 14 §8).

    The provider bug is contained: the message carries the canonical error
    and the exception **type** only (the detail stays in the Core logs,
    GLOB-003). The caller never receives the raw provider exception, and the
    failure is journalised (TOOL-002/PERM-007) when the tool is audited.
    """


class RouteError(SdkError):
    """A plugin API route handler failed while executing (prompt 07-01,
    arch. 10 §9, API-ERR-001).

    The provider bug is contained exactly like :class:`ToolError`: the
    message carries the exception **type** only — the details, the stack
    and any system path stay in the Core logs, correlated by
    ``request_id``. At the HTTP boundary the failure leaves as the
    canonical ``PLUGIN_ERROR`` with the request correlation id, never as
    a raw exception (API-ERR-001/002).
    """


class UiRegistrationError(SdkError):
    """A view did not satisfy the ``orbit.ui`` registration contract."""


class CapabilityExposeError(SdkError):
    """A capability could not be exposed through ``ctx.capabilities.expose``
    (prompt 05-01, arch. 11 §2).

    Raised when the call happens **outside** the Initialize window (same
    rule as the other registrations, arch. 06 §3.1), when the definition is
    malformed, when the same reference is already registered (double
    registration, arch. 06 §3.1), or when the definition attempts to
    declare a provider (PERM-004: the Core stamps the verified plugin
    identity — an identity declared by the plugin is rejected)."""
