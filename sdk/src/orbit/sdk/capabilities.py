"""The ``ctx.capabilities`` expose bridge (prompt 05-01, arch. 07 §3.7,
arch. 11 §2).

The SDK proxy is deliberately **thin**: it validates the registration
window (Initialize only, like every inscription — arch. 06 §3.1), rejects a
definition that attempts to declare a provider (PERM-004) and hands the
definition to the Core-side provider, which stamps the **verified** plugin
identity, registers the capability in the CapabilityRegistry, records the
reversible registration in the activation ledger (LC-006: the Core
withdraws it **before** ``on_stop``) and publishes
``plugin.<id>.capability.registered``.

The consumption side (``discover`` / ``invoke`` / ``request_access`` /
``is_authorized``) arrives with the PermissionManager (prompt 05-02): SDK
1.1 exposes the provider side only.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from orbit.sdk._state import ContextState
from orbit.sdk.errors import CapabilityExposeError, CapabilityUnavailable

if TYPE_CHECKING:
    from orbit.sdk._host import CapabilitiesProvider

__all__ = ["CAPABILITIES_VERSION", "CapabilityAccess", "CapabilityDefinition", "CapabilityHandler"]

#: Version of the ``ctx.capabilities`` contract surface (SDK-005).
CAPABILITIES_VERSION = "1.0.0"

#: Handler invoked by the Core when the capability is consumed (the
#: invocation pipeline — identification → authorization → encadrement →
#: audit — is built by the PermissionManager, prompt 05-02). The handler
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
                consumed (the invocation pipeline arrives with 05-02).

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
