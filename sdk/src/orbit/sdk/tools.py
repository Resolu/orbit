"""The ``ctx.tools`` bridge (prompt 06-01, arch. 07 §3.5, arch. 14).

The tool system is a **catalogue of reusable functions** exposed by plugins
(and, in 06-02, by the Core virtual provider ``core``). A tool is a
capability of kind ``tool`` in the three-registry model (arch. 11): this
proxy is the SDK half of the ToolRegistry/ToolManager pair, and it applies
the same rules as every other capability surface:

- **registration** — ``register`` is available during Initialize only (same
  registration window as the other inscriptions, arch. 06 §3.1). The Core
  stamps the **verified** plugin identity (PERM-004): a definition that
  declares a provider is rejected, and the canonical reference is derived
  Core-side (``tool:<plugin-id>:<name>@<major>``). The registration is
  reversible: the Core withdraws the tool **before** ``on_stop`` (LC-006)
  and on any activation compensation.
- **discovery** — ``discover`` lists every active tool with the caller's
  authorization state (ARCH-004: discovery is never a right, and the state
  is computed fresh at every call — CAP-005).
- **invocation** — ``invoke`` runs the CORE-006 sequence Core-side
  (identification → authorization → encadrement → audit). The principal is
  the verified identity of this context; no identity parameter exists
  (PERM-004). The canonical errors are ``PermissionDenied``,
  ``CapabilityNotFound`` (withdrawn provider), ``CapabilityUnavailable``
  (paused provider), ``ValidationFailed`` (input schema), ``OperationTimeout``,
  ``ToolError`` (provider bug) and ``QuotaExceeded`` (arch. 14 §8).
- **consultation** — ``is_authorized`` is a point-in-time evaluation, never
  a token and never a cache (CAP-005); it creates and modifies nothing.

The surface exposes **no** grant mutation (SDK-004, PERM-002): the
activation by (consumer, tool) is a human decision taken through the Core
administration, never by a plugin.

TOOL-001 defense in depth: an input schema is **mandatory** and a definition
without one is refused at registration — the Core never validates a tool at
invocation time that declared no contract, and the invocation validates the
payload **before** the handler runs.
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
from orbit.sdk.capabilities import AuthorizationState
from orbit.sdk.errors import CapabilityExposeError, CapabilityUnavailable

if TYPE_CHECKING:
    from orbit.sdk._host import ToolsProvider

__all__ = [
    "TOOLS_VERSION",
    "ToolAccess",
    "ToolDefinition",
    "ToolDescription",
    "ToolHandler",
    "ToolResult",
]

#: Version of the ``ctx.tools`` contract surface (SDK-005, prompt 06-01).
TOOLS_VERSION = "1.0.0"

#: The risk levels of arch. 14 §2. ``dangerous`` forces ``audited`` and an
#: explicit per-consumer authorization (TOOL-002).
_TOOL_RISKS = ("safe", "effectful", "dangerous")


@dataclass(frozen=True, slots=True)
class ToolResult:
    """Optional structured wrapper of a tool result (arch. 14 §2).

    In v1 a handler may return a plain JSON-ready value; a :class:`ToolResult`
    is accepted as well and its ``data`` is what the caller receives. The
    value must always be JSON-ready (it crosses the SDK boundary).
    """

    data: Any = None


#: Handler invoked by the Core when the tool is invoked. v1 keeps the
#: single-argument shape of the capability handlers (the Core-side pipeline
#: validates the payload before the call); sync or async handlers are both
#: supported.
ToolHandler = Callable[[Mapping[str, Any]], Any]


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    """The declared contract of one tool (prompt 06-01, arch. 14 §2).

    Attributes:
        name: Unique in the provider's space (lowercase; dots/dashes
            allowed, e.g. ``github.list-prs``).
        version: Full SemVer of the tool; its major is part of the
            reference identity (``@1`` and ``@2`` are two distinct tools).
        input_schema: **Mandatory** JSON Schema of the arguments (TOOL-001);
            a definition without a schema is refused at registration.
        description: Human-readable, English text shown to the user.
        output_schema: Recommended JSON Schema of the result.
        idempotent: Safety hint for retries (no implicit replay is ever
            added by the Core).
        risk: ``safe`` (read), ``effectful`` (write) or ``dangerous``
            (system-level) — arch. 14 §2.
        audited: Whether every invocation is journalised. Forced to
            ``True`` when ``risk == "dangerous"`` (TOOL-002): a provider can
            never opt out of the audit of a dangerous tool.
        timeout_default: Default wall-clock bound of one invocation.
        provider: Must stay ``None``: the Core stamps the verified plugin
            identity (PERM-004).
    """

    name: str
    version: str
    input_schema: Mapping[str, Any] | None = None
    description: str = ""
    output_schema: Mapping[str, Any] | None = None
    idempotent: bool = False
    risk: str = "effectful"
    audited: bool = False
    timeout_default: float = 10.0
    provider: str | None = None

    def __post_init__(self) -> None:
        if not self.name or self.name.strip() != self.name:
            msg = "ToolDefinition.name must be a non-blank, trimmed string"
            raise CapabilityExposeError(msg)
        if not self.version or self.version.strip() != self.version:
            msg = "ToolDefinition.version must be a non-blank SemVer string"
            raise CapabilityExposeError(msg)
        if not self.input_schema:
            msg = (
                "ToolDefinition.input_schema is mandatory (TOOL-001): a tool "
                "without a declared input schema is refused at registration, "
                "never validated lazily at invocation"
            )
            raise CapabilityExposeError(msg)
        if self.risk not in _TOOL_RISKS:
            msg = f"ToolDefinition.risk must be one of {_TOOL_RISKS}, got {self.risk!r}"
            raise CapabilityExposeError(msg)
        if self.timeout_default <= 0:
            msg = f"ToolDefinition.timeout_default must be > 0, got {self.timeout_default}"
            raise CapabilityExposeError(msg)
        if self.provider is not None:
            msg = (
                "ToolDefinition must not declare a provider (PERM-004: the Core "
                "stamps the verified plugin identity, the plugin never "
                "transmits it)"
            )
            raise CapabilityExposeError(msg)
        if self.risk == "dangerous":
            # TOOL-002: a dangerous tool is always audited. Frozen dataclass:
            # the Core forces the value again on its side (defense in depth).
            object.__setattr__(self, "audited", True)


@dataclass(frozen=True, slots=True)
class ToolDescription:
    """One entry of ``ctx.tools.discover`` (prompt 06-01, arch. 14 §4).

    The declared contract plus the caller's authorization state and the
    availability of the provider. Discovery never divulges more than the
    declared contract (CAP-002), and the authorization state is a
    consultation, never a right (ARCH-004/CAP-005).
    """

    #: Canonical reference ``tool:<provider>:<name>@<major>``.
    ref: str
    provider: str
    name: str
    major: int
    version: str | None
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    idempotent: bool
    risk: str
    audited: bool
    timeout_default: float
    #: Availability of the provider (``available``/``paused``/``stopping``).
    status: str
    #: This caller's authorization state (never a right — CAP-005).
    authorization_state: AuthorizationState


class ToolAccess:
    """The SDK proxy for the Core ToolRegistry/ToolManager (SDK-001/002)."""

    __slots__ = ("_provider", "_record_registration", "_state")

    def __init__(
        self,
        state: ContextState,
        provider: ToolsProvider | None,
        record_registration: Callable[[str, Callable[[], None]], None] | None = None,
    ) -> None:
        self._state = state
        self._provider = provider
        self._record_registration = record_registration

    def register(self, definition: ToolDefinition, handler: ToolHandler) -> str:
        """Expose one tool during ``on_initialize`` only (arch. 14 §4).

        The Core derives the reference from the **verified** plugin identity
        (PERM-004): ``tool:<plugin-id>:<name>@<major>``. The registration is
        reversible: the Core withdraws the tool before ``on_stop`` (LC-006)
        and on any activation compensation (arch. 06 §6).

        Args:
            definition: The declared contract (never a provider; a mandatory
                input schema — TOOL-001).
            handler: The handler invoked by the Core when the tool is
                consumed, through the same CORE-006 pipeline as every
                capability.

        Returns:
            The canonical tool reference.

        Raises:
            PluginUnloadedError: The context is destroyed (SDK-002).
            CapabilityExposeError: Outside the Initialize window, malformed
                definition (including a declared provider or a missing input
                schema) or double registration of the same reference.
            CapabilityUnavailable: The tool service is not wired in this
                deployment (e.g. a subprocess Host Agent without the bridge,
                like capability exposure in v1).
        """
        self._state.require_alive()
        if not self._state.initializing:
            raise CapabilityExposeError(
                "ctx.tools.register is only available during Initialize "
                "(on_initialize) (arch. 06 §3.1); late registration was rejected"
            )
        provider = self._provider
        if provider is None:
            raise CapabilityUnavailable("The tool service is not wired in this deployment")
        ref = provider.register_tool(
            plugin_id=self._state.identity.plugin_id,
            plugin_version=self._state.identity.plugin_version,
            definition=definition,
            handler=handler,
        )
        if self._record_registration is not None:
            try:
                self._record_registration(
                    definition.name,
                    lambda: provider.withdraw_tool(self._state.identity.plugin_id, ref),
                )
            except Exception:
                # Keep the registry and the activation ledger atomic if the
                # Core refuses to record the undo callback.
                provider.withdraw_tool(self._state.identity.plugin_id, ref)
                raise
        return ref

    # --------------------------------------------------------- invocation ---

    def _require_provider(self) -> ToolsProvider:
        self._state.require_alive()
        provider = self._provider
        if provider is None:
            raise CapabilityUnavailable("The tool service is not wired in this deployment")
        return provider

    def invoke(
        self,
        tool: str,
        args: Mapping[str, Any],
        *,
        timeout: float | None = None,
    ) -> Any:
        """Invoke one active tool (sync variant, arch. 14 §7, SDK-003).

        The principal is the **verified** identity of this context (PERM-004):
        the call carries no identity parameter and no payload field can
        change who is evaluated. The Core applies the full CORE-006 sequence
        and validates ``args`` against the declared input schema **before**
        the handler runs (TOOL-001).

        Args:
            tool: The canonical tool reference
                (``tool:<provider>:<name>@<major>``).
            args: JSON-ready arguments, validated Core-side.
            timeout: Wall-clock bound of the call. When omitted, the Core
                applies the tool's declared ``timeout_default``; the SDK
                guard keeps its own default bound for the transport.

        Returns:
            The handler result, validated Core-side against the declared
            output schema.

        Raises:
            PermissionDenied: The tool is not activated for this consumer
                (TOOL-003) — audited Core-side.
            CapabilityNotFound: The provider is stopped or the tool was
                withdrawn (LC-006).
            CapabilityUnavailable: The provider is paused/stopping.
            ValidationFailed: ``args`` do not conform to the input schema.
            OperationTimeout: The handler exceeded the bound.
            ToolError: The handler raised (contained provider bug).
            QuotaExceeded: Frequency or payload-size quota exceeded.
            PluginUnloadedError: The context is destroyed (SDK-002).
            SdkError: Any other Core-internal failure, converted (GLOB-003).
        """
        provider = self._require_provider()
        state = self._state
        ref = str(tool)
        bound_timeout = timeout if timeout is not None else DEFAULT_OPERATION_TIMEOUT_SECONDS

        def _call() -> Any:
            return provider.invoke_tool(
                plugin_id=state.identity.plugin_id,
                ref=ref,
                args=dict(args),
                timeout=timeout,
            )

        if on_event_loop():
            # Same bounded DEC-P02 trade-off as capabilities.invoke: the
            # Core-side encadrement stays enforced by the pipeline.
            return _call()
        return run_guarded_sync(
            _call,
            what=f"tools.invoke({ref})",
            timeout=bound_timeout,
        )

    async def invoke_async(
        self,
        tool: str,
        args: Mapping[str, Any],
        *,
        timeout: float | None = None,
    ) -> Any:
        """Invoke one tool off the loop (async variant, SDK-003, DEC-P02).
        Same contract as :meth:`invoke`."""
        provider = self._require_provider()
        state = self._state
        ref = str(tool)
        bound_timeout = timeout if timeout is not None else DEFAULT_OPERATION_TIMEOUT_SECONDS

        def _call() -> Any:
            return provider.invoke_tool(
                plugin_id=state.identity.plugin_id,
                ref=ref,
                args=dict(args),
                timeout=timeout,
            )

        return await run_guarded_async(
            _call,
            what=f"tools.invoke({ref})",
            timeout=bound_timeout,
        )

    # ---------------------------------------------------------- discovery ---

    def discover(
        self,
        *,
        pattern: str = "*",
        timeout: float | None = None,
    ) -> list[ToolDescription]:
        """List the active tools with this caller's authorization state
        (sync variant, prompt 06-01, arch. 14 §4).

        The discovery is a **wide read** (ARCH-004): it lists every active
        tool, including the ones this plugin may not invoke, so it can build
        an access request through ``ctx.capabilities.request_access``. Each
        entry carries the declared contract plus the fresh authorization
        state (never cached, CAP-005).

        Args:
            pattern: Optional filter (fnmatch syntax) applied to the tool
                name and its canonical reference; ``"*"`` lists everything.
            timeout: Wall-clock bound of the call.

        Returns:
            The descriptions sorted by canonical reference.

        Raises:
            PluginUnloadedError: The context is destroyed (SDK-002).
            CapabilityUnavailable: The tool service is not wired.
            OperationTimeout: ``timeout`` elapsed.
        """
        provider = self._require_provider()
        state = self._state
        bound_timeout = timeout if timeout is not None else DEFAULT_OPERATION_TIMEOUT_SECONDS

        def _call() -> list[dict[str, Any]]:
            return provider.discover_tools(
                plugin_id=state.identity.plugin_id,
                pattern=pattern,
            )

        if on_event_loop():
            rows = _call()
        else:
            rows = run_guarded_sync(
                _call,
                what="tools.discover()",
                timeout=bound_timeout,
            )
        return [_description_from_mapping(row) for row in rows]

    async def discover_async(
        self,
        *,
        pattern: str = "*",
        timeout: float | None = None,
    ) -> list[ToolDescription]:
        """Discovery off the loop (async variant, SDK-003, DEC-P02)."""
        provider = self._require_provider()
        state = self._state
        bound_timeout = timeout if timeout is not None else DEFAULT_OPERATION_TIMEOUT_SECONDS

        def _call() -> list[dict[str, Any]]:
            return provider.discover_tools(
                plugin_id=state.identity.plugin_id,
                pattern=pattern,
            )

        rows = await run_guarded_async(
            _call,
            what="tools.discover()",
            timeout=bound_timeout,
        )
        return [_description_from_mapping(row) for row in rows]

    # -------------------------------------------------------- consultation ---

    def is_authorized(
        self,
        tool: str,
        *,
        timeout: float | None = None,
    ) -> bool:
        """Point-in-time consultation of this caller's activation (sync
        variant, prompt 06-01, CAP-005).

        Deliberately **not** a token and **not** a cache: the evaluation is
        re-run on every call, so a revocation (PERM-005) is observed at the
        very next consultation. The consultation creates and modifies
        nothing (ARCH-004).

        Raises:
            CapabilityNotFound: The reference is malformed (an unknown but
                well-formed tool simply answers ``False``).
            PluginUnloadedError: The context is destroyed (SDK-002).
            CapabilityUnavailable: The tool service is not wired.
        """
        provider = self._require_provider()
        state = self._state
        ref = str(tool)
        bound_timeout = timeout if timeout is not None else DEFAULT_OPERATION_TIMEOUT_SECONDS

        def _call() -> bool:
            return provider.is_tool_authorized(
                plugin_id=state.identity.plugin_id,
                tool=ref,
            )

        if on_event_loop():
            return _call()
        return run_guarded_sync(
            _call,
            what=f"tools.is_authorized({ref})",
            timeout=bound_timeout,
        )

    async def is_authorized_async(
        self,
        tool: str,
        *,
        timeout: float | None = None,
    ) -> bool:
        """Consultation off the loop (async variant, SDK-003, DEC-P02)."""
        provider = self._require_provider()
        state = self._state
        ref = str(tool)
        bound_timeout = timeout if timeout is not None else DEFAULT_OPERATION_TIMEOUT_SECONDS

        def _call() -> bool:
            return provider.is_tool_authorized(
                plugin_id=state.identity.plugin_id,
                tool=ref,
            )

        return await run_guarded_async(
            _call,
            what=f"tools.is_authorized({ref})",
            timeout=bound_timeout,
        )


def _description_from_mapping(row: Mapping[str, Any]) -> ToolDescription:
    """Build the public description from the JSON-ready provider row."""
    return ToolDescription(
        ref=str(row["ref"]),
        provider=str(row["provider"]),
        name=str(row["name"]),
        major=int(row["major"]),
        version=row.get("version"),
        description=str(row.get("description", "")),
        input_schema=dict(row.get("input_schema") or {}),
        output_schema=dict(row.get("output_schema") or {}),
        idempotent=bool(row.get("idempotent", False)),
        risk=str(row.get("risk", "effectful")),
        audited=bool(row.get("audited", False)),
        timeout_default=float(row.get("timeout_default", DEFAULT_OPERATION_TIMEOUT_SECONDS)),
        status=str(row.get("status", "available")),
        authorization_state=AuthorizationState(str(row["authorization_state"])),
    )
