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
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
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

__all__ = ["CAPABILITIES_VERSION", "CapabilityAccess", "CapabilityDefinition", "CapabilityHandler"]

#: Version of the ``ctx.capabilities`` contract surface (SDK-005).
CAPABILITIES_VERSION = "1.0.0"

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
