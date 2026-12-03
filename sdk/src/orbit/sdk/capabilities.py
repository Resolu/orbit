"""The ``ctx.capabilities`` bridge (arch. 07 §3.7, arch. 11 §2/§5).

Exposure (prompt 05-01): the SDK proxy is deliberately **thin** — it
validates the registration window (Initialize only, like every inscription —
arch. 06 §3.1), rejects a definition that attempts to declare a provider
(PERM-004) and hands the definition to the Core-side provider, which stamps
the **verified** plugin identity, registers the capability in the
CapabilityRegistry, records the reversible registration in the activation
ledger (LC-006: the Core withdraws it **before** ``on_stop``) and publishes
``plugin.<id>.capability.registered``.

Invocation (prompt 05-02): ``invoke`` / ``invoke_async`` send the reference
and the payload to the Core-side pipeline, which applies the full CORE-006
sequence — identification (the identity comes from the context, never from
the caller: PERM-004), authorization (``check`` at every invocation, no
cache: PERM-003/CAP-005), encadrement (quotas, schema validation, timeout)
and audit — and translate the outcome into the canonical SDK errors
(``PermissionDenied``, ``CapabilityNotFound``, ``CapabilityUnavailable``,
``QuotaExceeded``, ``OperationTimeout``). The SDK exposes **no** grant
mutation whatsoever (SDK-004): grants are created only by human decision
through the Core administration (PERM-002).

Discovery and access requests (prompt 05-03, arch. 11 §3/§4):

- ``discover`` / ``discover_async`` — the wide read (CAP-001: the
  discovery lists every active capability, **including** the ones this
  plugin may not invoke — that is how it builds an access request). Each
  entry carries the caller's **authorization state**
  (``authorized``/``not_authorized``/``pending_request``, ``rejected``
  consultable after a refusal — CUI-804). The state is a **consultation**,
  never a right, and never cached: the invocation re-checks (CAP-005).
- ``request_access`` / ``request_access_async`` — **asynchronous and
  non-blocking** (CAP-003): the call persists a ``pending`` request, returns
  immediately and the plugin keeps running in degraded mode; the decision
  is a human one (CAP-004/PERM-002), observed later through
  ``is_authorized`` or the access events.
- ``is_authorized`` / ``is_authorized_async`` — a **point-in-time
  consultation** (CAP-005: never a token, never a cache of the decision) —
  it creates and modifies nothing.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from orbit.sdk._guard import (
    DEFAULT_OPERATION_TIMEOUT_SECONDS,
    on_event_loop,
    run_guarded_async,
    run_guarded_sync,
)
from orbit.sdk._state import ContextState
from orbit.sdk.errors import CapabilityExposeError, CapabilityUnavailable

if TYPE_CHECKING:
    from orbit.sdk._host import CapabilitiesProvider

__all__ = [
    "ACCESS_REQUESTS_VERSION",
    "CAPABILITIES_VERSION",
    "AccessRequest",
    "AuthorizationState",
    "CapabilityAccess",
    "CapabilityDefinition",
    "CapabilityDescription",
    "CapabilityHandler",
]

#: Version of the ``ctx.capabilities`` contract surface (SDK-005).
CAPABILITIES_VERSION = "1.2.0"

#: Version of the access-request surface added by prompt 05-03 (CAP-003).
ACCESS_REQUESTS_VERSION = "1.0.0"

#: Handler invoked by the Core when the capability is consumed (the
#: invocation pipeline — identification → authorization → encadrement →
#: audit — is applied by the Core, prompt 05-02). The handler
#: receives the validated payload mapping and may be sync or async.
CapabilityHandler = Callable[[Mapping[str, Any]], Any]

#: The kinds a plugin may expose; the ``event`` kind is a manifest-level
#: grant object (``event:publish|subscribe:<pattern>``, arch. 12 §1) and is
#: never exposed through ``expose``.
_EXPOSABLE_KINDS = ("api", "tool", "mcp", "generic")


@dataclass(frozen=True, slots=True)
class CapabilityDefinition:
    """The declared contract of one capability (arch. 11 §2).

    Attributes:
        kind: One of ``api``, ``tool``, ``mcp``, ``generic``.
        name: The capability name (lowercase; dots/dashes allowed).
        version: Full SemVer of the capability — its **major is part of the
            identity** (``@1`` and ``@2`` are two distinct capabilities,
            COMPAT-003).
        description: Human-readable, English text shown to the user for the
            access request (I18N-001); plain text, never HTML.
        input_schema: Declared JSON Schema of the payload (draft 2020-12),
            validated Core-side (arch. 11 §5).
        output_schema: Declared JSON Schema of the result.
        idempotent: Safety hint for retries (arch. 11 §2).
        provider: Must stay ``None``: the Core stamps the **verified**
            plugin identity (PERM-004) — a declared provider is rejected.
    """

    kind: str
    name: str
    version: str
    description: str = ""
    input_schema: Mapping[str, Any] | None = None
    output_schema: Mapping[str, Any] | None = None
    idempotent: bool = False
    provider: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in _EXPOSABLE_KINDS:
            msg = (
                f"CapabilityDefinition.kind must be one of {_EXPOSABLE_KINDS} "
                f"(the 'event' kind is a manifest-level grant object, arch. 12 §1), "
                f"got {self.kind!r}"
            )
            raise CapabilityExposeError(msg)
        if not self.name or self.name.strip() != self.name:
            msg = "CapabilityDefinition.name must be a non-blank, trimmed string"
            raise CapabilityExposeError(msg)
        if not self.version or self.version.strip() != self.version:
            msg = "CapabilityDefinition.version must be a non-blank SemVer string"
            raise CapabilityExposeError(msg)
        if self.provider is not None:
            msg = (
                "CapabilityDefinition must not declare a provider (PERM-004: the "
                "Core stamps the verified plugin identity, the plugin never "
                "transmits it)"
            )
            raise CapabilityExposeError(msg)


class AuthorizationState(StrEnum):
    """The caller's authorization state of one capability in the discovery
    (prompt 05-03 task 2, arch. 11 §3 CAP-001: the discovery is a wide
    read; invoking is a separate, always re-checked decision — CAP-005)."""

    #: An active grant (or a documented policy exception) covers the pair.
    AUTHORIZED = "authorized"
    #: No grant, no pending request — the default refusal (PERM-001).
    NOT_AUTHORIZED = "not_authorized"
    #: An access request is pending (CAP-003): the human decision has not
    #: been taken yet.
    PENDING_REQUEST = "pending_request"
    #: The latest request was **rejected** — consultable, not removed
    #: (CUI-804: a refusal is a state, never a disappearance).
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class CapabilityDescription:
    """One entry of the discovery (arch. 11 §3): the **declared** contract
    of an active capability plus the caller's authorization state.

    The discovery never divulges more than the declared contract (CAP-002):
    description and schemas are exactly what the provider declared.
    """

    #: Canonical reference ``<kind>:<provider>:<name>@<major>``.
    ref: str
    kind: str
    provider: str
    name: str
    major: int
    version: str | None
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    idempotent: bool
    #: Availability of the provider (``available``/``paused``/``stopping``).
    status: str
    #: This caller's authorization state (never a right — CAP-005).
    authorization_state: AuthorizationState


@dataclass(frozen=True, slots=True)
class AccessRequest:
    """One access request as returned by ``request_access`` (prompt 05-03
    task 1, arch. 11 §4, CAP-003).

    Attributes:
        request_id: Core-emitted identifier (the administration decision
            and the events carry it).
        capability: The targeted canonical capability reference.
        reason: The English rationale shown to the user (I18N-001).
        state: ``pending`` at creation; the plugin never mutates it — it
            observes the decision through ``is_authorized`` or the events.
        created_at: UTC ISO 8601 timestamp (TIME-001).
    """

    request_id: str
    capability: str
    reason: str
    state: str
    created_at: str


class CapabilityAccess:
    """The SDK proxy for the Core CapabilityRegistry (SDK-001/002)."""

    __slots__ = ("_provider", "_record_registration", "_state")

    def __init__(
        self,
        state: ContextState,
        provider: CapabilitiesProvider | None,
        record_registration: Callable[[str, Callable[[], None]], None] | None = None,
    ) -> None:
        self._state = state
        self._provider = provider
        self._record_registration = record_registration

    def expose(self, definition: CapabilityDefinition, handler: CapabilityHandler) -> str:
        """Expose one capability during ``on_initialize`` only (arch. 11 §2,
        arch. 06 §3.1).

        The Core derives the reference from the **verified** plugin identity
        (PERM-004): ``<kind>:<plugin-id>:<name>@<major>``. The registration
        is reversible: the Core withdraws the capability before ``on_stop``
        (LC-006) and on any activation compensation (arch. 06 §6).

        Args:
            definition: The declared contract (never a provider).
            handler: The handler invoked by the Core when the capability is
                consumed (through the CORE-006 invocation pipeline).

        Returns:
            The canonical capability reference
            (``<kind>:<plugin-id>:<name>@<major>``).

        Raises:
            PluginUnloadedError: The context is destroyed (SDK-002).
            CapabilityExposeError: Outside the Initialize window, malformed
                definition (including a declared provider, PERM-004) or
                double registration of the same reference.
            CapabilityUnavailable: The capability service is not wired in
                this deployment (e.g. a subprocess Host Agent without the
                capability bridge).
        """
        self._state.require_alive()
        if not self._state.initializing:
            raise CapabilityExposeError(
                "ctx.capabilities.expose is only available during Initialize "
                "(on_initialize) (arch. 06 §3.1); late exposure was rejected"
            )
        provider = self._provider
        if provider is None:
            raise CapabilityUnavailable("The capability service is not wired in this deployment")
        ref = provider.expose_capability(
            plugin_id=self._state.identity.plugin_id,
            plugin_version=self._state.identity.plugin_version,
            definition=definition,
            handler=handler,
        )
        if self._record_registration is not None:
            try:
                self._record_registration(
                    definition.name,
                    lambda: provider.withdraw_capability(self._state.identity.plugin_id, ref),
                )
            except Exception:
                # Keep the registry and the activation ledger atomic if the
                # Core refuses to record the undo callback.
                provider.withdraw_capability(self._state.identity.plugin_id, ref)
                raise
        return ref

    # --------------------------------------------------------- invocation --

    def _require_invocation_provider(self) -> CapabilitiesProvider:
        self._state.require_alive()
        provider = self._provider
        if provider is None:
            raise CapabilityUnavailable("The capability service is not wired in this deployment")
        return provider

    def invoke(
        self,
        capability: str,
        payload: Mapping[str, Any],
        *,
        timeout: float | None = None,
    ) -> Any:
        """Invoke one capability (sync variant, arch. 07 §3.7, SDK-003).

        The principal is the **verified** identity of this context (PERM-004):
        the call carries no identity parameter, and any identity claim inside
        the payload is plain data the Core never trusts. The Core applies the
        full CORE-006 sequence; the authorization decision is re-evaluated at
        every invocation (no cache, CAP-005).

        Args:
            capability: The canonical capability reference
                (``<kind>:<provider>:<name>@<major>``).
            payload: JSON-ready invocation payload, validated Core-side
                against the declared input schema.
            timeout: Wall-clock bound of the call (default: the context
                operation timeout); on expiry the canonical
                :class:`~orbit.sdk.errors.OperationTimeout` is raised.

        Returns:
            The handler result, validated Core-side against the declared
            output schema.

        Raises:
            PermissionDenied: No active grant and no policy exception
                (refus par défaut, PERM-001) — audited Core-side.
            CapabilityNotFound: The provider is stopped or the capability
                was withdrawn.
            CapabilityUnavailable: The provider is paused/stopping.
            QuotaExceeded: Frequency or payload-size quota exceeded
                (arch. 12 §8 — stability mechanism).
            OperationTimeout: ``timeout`` elapsed.
            PluginUnloadedError: The context is destroyed (SDK-002).
            SdkError: Any Core-internal failure, converted (GLOB-003).
        """
        provider = self._require_invocation_provider()
        state = self._state
        ref = str(capability)
        bound_timeout = timeout if timeout is not None else DEFAULT_OPERATION_TIMEOUT_SECONDS

        def _call() -> Any:
            return provider.invoke_capability(
                plugin_id=state.identity.plugin_id,
                ref=ref,
                payload=dict(payload),
            )

        if on_event_loop():
            # A sync invocation made **on the Core loop** (a DEC-P02
            # violation by the caller, bounded) cannot delegate-and-wait:
            # the guard would block the very loop the Core pipeline
            # marshals the handler onto — a deadlock until the timeout.
            # The call therefore runs directly; the encadrement stays
            # enforced Core-side (the pipeline's own handler timeout).
            return _call()
        return run_guarded_sync(
            _call,
            what=f"capabilities.invoke({ref})",
            timeout=bound_timeout,
        )

    async def invoke_async(
        self,
        capability: str,
        payload: Mapping[str, Any],
        *,
        timeout: float | None = None,
    ) -> Any:
        """Invoke one capability (async variant, arch. 07 §3.7, SDK-003:
        the recommended form in the Core loop, DEC-P02).

        Same contract as :meth:`invoke`; the blocking host call runs in the
        SDK executor and is awaited under the timeout (GLOB-003).
        """
        provider = self._require_invocation_provider()
        state = self._state
        ref = str(capability)
        bound_timeout = timeout if timeout is not None else DEFAULT_OPERATION_TIMEOUT_SECONDS

        def _call() -> Any:
            return provider.invoke_capability(
                plugin_id=state.identity.plugin_id,
                ref=ref,
                payload=dict(payload),
            )

        return await run_guarded_async(
            _call,
            what=f"capabilities.invoke({ref})",
            timeout=bound_timeout,
        )

    # ------------------------------------------- discovery & requests (05-03) --

    def _require_read_provider(self) -> CapabilitiesProvider:
        self._state.require_alive()
        provider = self._provider
        if provider is None:
            raise CapabilityUnavailable("The capability service is not wired in this deployment")
        return provider

    def discover(
        self,
        *,
        kind: str | None = None,
        timeout: float | None = None,
    ) -> list[CapabilityDescription]:
        """List the active capabilities with this caller's authorization
        state (sync variant, prompt 05-03 task 2, arch. 11 §3, CAP-001).

        The discovery is a **wide read**: it lists every active capability,
        including the ones this plugin may not invoke — that is how it
        builds an access request (wall-of-glass, arch. 11 §7). Each entry
        carries the **declared** contract only (CAP-002) plus the
        authorization state (``authorized`` / ``not_authorized`` /
        ``pending_request`` / ``rejected``), computed fresh on every call
        and never cached (CAP-005).

        Args:
            kind: Optional filter on the capability kind (arch. 11 §3
                example: ``kind="generic"``).
            timeout: Wall-clock bound of the call (default: the context
                operation timeout).

        Returns:
            The descriptions sorted by canonical reference.

        Raises:
            PluginUnloadedError: The context is destroyed (SDK-002).
            CapabilityUnavailable: The capability service is not wired in
                this deployment.
            OperationTimeout: ``timeout`` elapsed.
        """
        provider = self._require_read_provider()
        state = self._state
        bound_timeout = timeout if timeout is not None else DEFAULT_OPERATION_TIMEOUT_SECONDS

        def _call() -> list[dict[str, Any]]:
            return provider.discover_capabilities(
                plugin_id=state.identity.plugin_id,
                kind=kind,
            )

        if on_event_loop():
            # Sync call on the loop (a bounded DEC-P02 violation): run
            # directly — the Core-side read is a short bounded query, the
            # same trade-off as the sync invoke documented above.
            rows = _call()
        else:
            rows = run_guarded_sync(
                _call,
                what="capabilities.discover()",
                timeout=bound_timeout,
            )
        return [_description_from_mapping(row) for row in rows]

    async def discover_async(
        self,
        *,
        kind: str | None = None,
        timeout: float | None = None,
    ) -> list[CapabilityDescription]:
        """Invoke the discovery off the loop (async variant, SDK-003:
        the recommended form in the Core loop, DEC-P02)."""
        provider = self._require_read_provider()
        state = self._state
        bound_timeout = timeout if timeout is not None else DEFAULT_OPERATION_TIMEOUT_SECONDS

        def _call() -> list[dict[str, Any]]:
            return provider.discover_capabilities(
                plugin_id=state.identity.plugin_id,
                kind=kind,
            )

        rows = await run_guarded_async(
            _call,
            what="capabilities.discover()",
            timeout=bound_timeout,
        )
        return [_description_from_mapping(row) for row in rows]

    def request_access(
        self,
        capability: str,
        reason: str,
        *,
        timeout: float | None = None,
    ) -> AccessRequest:
        """Request access to one active capability — **asynchronous and
        non-blocking** (sync variant, prompt 05-03 task 1, arch. 11 §4,
        CAP-003).

        The call **persists a ``pending`` request and returns immediately**:
        the plugin is never blocked waiting for the human decision (CAP-004,
        PERM-002: only a human grants). The plugin keeps running in degraded
        mode and observes the outcome through :meth:`is_authorized` or the
        access events. Requesting the same capability again while a request
        is still pending does not duplicate it: the pending request's reason
        is refreshed (documented Core policy). The manifest never bounds the
        request (arch. 12 §5, DEC-V11: declared ≠ granted); the capability
        must however be **active** — an unknown reference is a typed error,
        never a pending request.

        Args:
            capability: The canonical capability reference.
            reason: English, human-readable rationale shown to the user in
                the decision UI (I18N-001); plain text, never HTML.
            timeout: Wall-clock bound of the call.

        Returns:
            The persisted :class:`AccessRequest` (state ``pending``).

        Raises:
            CapabilityNotFound: The capability is not active (never exposed,
                withdrawn) or the reference is malformed — a typed error,
                never a pending request (prompt 05-03 §8 test 4).
            PluginUnloadedError: The context is destroyed (SDK-002).
            CapabilityUnavailable: The capability service is not wired.
            OperationTimeout: ``timeout`` elapsed.
        """
        provider = self._require_read_provider()
        state = self._state
        ref = str(capability)
        bound_timeout = timeout if timeout is not None else DEFAULT_OPERATION_TIMEOUT_SECONDS

        def _call() -> dict[str, Any]:
            return provider.request_access(
                plugin_id=state.identity.plugin_id,
                capability=ref,
                reason=reason,
            )

        if on_event_loop():
            row = _call()
        else:
            row = run_guarded_sync(
                _call,
                what=f"capabilities.request_access({ref})",
                timeout=bound_timeout,
            )
        return AccessRequest(
            request_id=str(row["request_id"]),
            capability=str(row["capability"]),
            reason=str(row["reason"]),
            state=str(row["state"]),
            created_at=str(row["created_at"]),
        )

    async def request_access_async(
        self,
        capability: str,
        reason: str,
        *,
        timeout: float | None = None,
    ) -> AccessRequest:
        """Non-blocking access request off the loop (async variant, SDK-003,
        DEC-P02). Same contract as :meth:`request_access`."""
        provider = self._require_read_provider()
        state = self._state
        ref = str(capability)
        bound_timeout = timeout if timeout is not None else DEFAULT_OPERATION_TIMEOUT_SECONDS

        def _call() -> dict[str, Any]:
            return provider.request_access(
                plugin_id=state.identity.plugin_id,
                capability=ref,
                reason=reason,
            )

        row = await run_guarded_async(
            _call,
            what=f"capabilities.request_access({ref})",
            timeout=bound_timeout,
        )
        return AccessRequest(
            request_id=str(row["request_id"]),
            capability=str(row["capability"]),
            reason=str(row["reason"]),
            state=str(row["state"]),
            created_at=str(row["created_at"]),
        )

    def is_authorized(
        self,
        capability: str,
        *,
        timeout: float | None = None,
    ) -> bool:
        """Point-in-time consultation of this caller's authorization
        (sync variant, prompt 05-03 task 5, arch. 07 §3.7/§3.9, CAP-005).

        Deliberately **not** a token and **not** a cache: the evaluation is
        re-run on every call, so a revocation (PERM-005) is observed at the
        very next consultation — the plugin must tolerate the answer
        flipping between two calls. The consultation **creates and modifies
        nothing**.

        Raises:
            CapabilityNotFound: The reference is malformed (an unknown but
                well-formed capability simply answers ``False``).
            PluginUnloadedError: The context is destroyed (SDK-002).
            CapabilityUnavailable: The capability service is not wired.
        """
        provider = self._require_read_provider()
        state = self._state
        ref = str(capability)
        bound_timeout = timeout if timeout is not None else DEFAULT_OPERATION_TIMEOUT_SECONDS

        def _call() -> bool:
            return provider.is_authorized(
                plugin_id=state.identity.plugin_id,
                capability=ref,
            )

        if on_event_loop():
            return _call()
        return run_guarded_sync(
            _call,
            what=f"capabilities.is_authorized({ref})",
            timeout=bound_timeout,
        )

    async def is_authorized_async(
        self,
        capability: str,
        *,
        timeout: float | None = None,
    ) -> bool:
        """Consultation off the loop (async variant, SDK-003, DEC-P02).
        Same contract as :meth:`is_authorized`."""
        provider = self._require_read_provider()
        state = self._state
        ref = str(capability)
        bound_timeout = timeout if timeout is not None else DEFAULT_OPERATION_TIMEOUT_SECONDS

        def _call() -> bool:
            return provider.is_authorized(
                plugin_id=state.identity.plugin_id,
                capability=ref,
            )

        return await run_guarded_async(
            _call,
            what=f"capabilities.is_authorized({ref})",
            timeout=bound_timeout,
        )


def _description_from_mapping(row: Mapping[str, Any]) -> CapabilityDescription:
    """Build the public description from the JSON-ready provider row."""
    return CapabilityDescription(
        ref=str(row["ref"]),
        kind=str(row["kind"]),
        provider=str(row["provider"]),
        name=str(row["name"]),
        major=int(row["major"]),
        version=row.get("version"),
        description=str(row.get("description", "")),
        input_schema=dict(row.get("input_schema") or {}),
        output_schema=dict(row.get("output_schema") or {}),
        idempotent=bool(row.get("idempotent", False)),
        status=str(row.get("status", "available")),
        authorization_state=AuthorizationState(str(row["authorization_state"])),
    )
