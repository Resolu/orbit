"""Integration scenarios of the tool invocation chain (prompt 06-01 §8).

The scenarios run the **real** stack — StorageManager, AuditLog,
CapabilityRegistry, AuthorizationRegistry, PermissionManager,
AccessRequestRegistry, ToolRegistry, ToolManager, EventBus — behind the
real SDK proxies (``PluginContext`` → ``ctx.tools``), exactly as an
in-process plugin reaches the Core:

1. activation/revocation (TOOL-003, PERM-005): a granted consumer invokes,
   an ungranted one is refused **before** the handler and audited, a
   revocation is effective at the very next invocation;
2. TOOL-001: an invalid payload is rejected with ``ValidationFailed``
   and the handler is **never executed** (call counter);
3. timeout: a handler slower than its bound raises ``OperationTimeout``
   and the audited tool journals the failure (arch. 14 §7/§8);
4. sharing (TOOL-004): plugin B consumes the tool of plugin A through
   the same authorization chain; revoking B leaves the others untouched;
5. TOOL-002: a ``dangerous`` tool is always audited — the declaration
   cannot opt out — and every outcome lands in the append-only journal;
6. quotas (arch. 12 §8): the overrun raises ``QuotaExceeded`` without
   penalising another consumer, and the (consumer, capability) counter is
   **shared** with ``ctx.capabilities`` (never a double count);
7. error ordering (arch. 11 §5/§6): a missing grant stays
   ``PermissionDenied`` even when the tool was withdrawn — the
   authorization decision never leaks the liveness.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from conftest import build_permission_stack, stop_permission_stack
from orbit.core.events.bus import EventBus
from orbit.core.permissions.audit import AuditAction
from orbit.core.permissions.authorization import GrantRequest
from orbit.core.permissions.quotas import QuotaEnforcer, QuotaOptions
from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.permissions.requests import AccessRequestRegistry
from orbit.core.sdkhost.capabilities import SdkCapabilitiesProvider
from orbit.core.sdkhost.invocation import InvocationOptions
from orbit.core.storage.manager import StorageManager
from orbit.core.tools.manager import ToolManager
from orbit.core.tools.models import ToolRisk
from orbit.core.tools.registry import ToolRegistry
from orbit.sdk._host import SdkProviders
from orbit.sdk.capabilities import AuthorizationState
from orbit.sdk.context import PluginContext
from orbit.sdk.errors import (
    CapabilityNotFound,
    OperationTimeout,
    PermissionDenied,
    QuotaExceeded,
    ToolError,
    ValidationFailed,
)
from orbit.sdk.tools import ToolDefinition, ToolResult

pytestmark = pytest.mark.integration

#: Small quota values so the scenarios trigger the real limits fast (the
#: production defaults of arch. 12 §8 are asserted in the unit tests).
_TEST_QUOTAS = QuotaOptions(rate_per_minute=3)


class ToolInvocationStack:
    """The real tool stack behind the real SDK proxies."""

    def __init__(self, home: Path) -> None:
        self._home = home
        self.storage = StorageManager(home)

    async def start(self) -> None:
        await self.storage.start()
        self.permissions = await build_permission_stack(self.storage)
        self.bus = EventBus()
        await self.bus.start()
        self.requests = AccessRequestRegistry(
            self.storage,
            self.permissions.audit,
            self.permissions.capabilities,
            self.permissions.authorization,
        )
        await self.requests.start()
        self.tool_registry = ToolRegistry(self.storage)
        await self.tool_registry.start()
        # One quota enforcer shared by the capability and the tool
        # pipelines — the factory wiring of the bootstrap (prompt 06-01
        # §12: one counter per (consumer, capability ref)).
        shared_quota = QuotaEnforcer(_TEST_QUOTAS)
        self.capabilities_provider = SdkCapabilitiesProvider(
            self.permissions.capabilities,
            self.bus,
            permission_manager=self.permissions.manager,
            audit_log=self.permissions.audit,
            invocation_options=InvocationOptions(handler_timeout_seconds=1.0),
            quota_enforcer=shared_quota,
        )
        self.tool_manager = ToolManager(
            tool_registry=self.tool_registry,
            capability_registry=self.permissions.capabilities,
            permission_manager=self.permissions.manager,
            audit_log=self.permissions.audit,
            request_registry=self.requests,
            event_bus=self.bus,
            quota_enforcer=shared_quota,
        )
        # The factory binds the Core loop at each activation assembly; the
        # test coroutine runs on that same loop (pytest-asyncio).
        loop = asyncio.get_running_loop()
        self.capabilities_provider.set_host_loop(loop)
        self.tool_manager.set_capabilities_provider(self.capabilities_provider)
        self.tool_manager.set_host_loop(loop)

    async def aclose(self) -> None:
        await self.tool_manager.stop()
        await self.tool_registry.stop()
        await self.requests.stop()
        await stop_permission_stack(self.permissions)
        await self.bus.stop()
        await self.storage.stop()

    # ------------------------------------------------------------ helpers ---

    def make_context(self, plugin_id: str) -> PluginContext:
        providers = SdkProviders(
            capabilities=self.capabilities_provider,  # type: ignore[arg-type]
            tools=self.tool_manager,  # type: ignore[arg-type]
        )
        return PluginContext(
            plugin_id=plugin_id,
            plugin_version="1.0.0",
            instance_id=f"{plugin_id}-instance",
            providers=providers,
        )

    def register_tool(
        self,
        *,
        provider: str = "provider-a",
        definition: ToolDefinition | None = None,
        handler: Any = None,
    ) -> str:
        """The ``provider`` plugin registers one tool (Initialize window)."""
        context = self.make_context(provider)
        return context.tools.register(
            definition or _definition(),
            handler or (lambda args: {"echo": dict(args)}),
        )

    def grant(self, ref: str, consumer: str) -> Any:
        """The human decision (PERM-002) taken through the registry."""
        return self.permissions.authorization.grant(
            GrantRequest(
                consumer=consumer,
                capability=parse_capability_ref(ref),
                granted_by="user",
                reason="Integration scenario",
            )
        )

    def audit_entries(self, principal: str | None = None) -> list[Any]:
        return self.permissions.audit.query(principal=principal)

    def tool_audit_entries(self, principal: str | None = None) -> list[Any]:
        return [
            entry
            for entry in self.audit_entries(principal)
            if entry.action == AuditAction.TOOL_INVOKED.value
        ]


@pytest.fixture(name="tool_stack")
async def _tool_stack(tmp_path: Path):
    stack = ToolInvocationStack(tmp_path / "home")
    await stack.start()
    try:
        yield stack
    finally:
        await stack.aclose()


def _definition(**overrides: Any) -> ToolDefinition:
    params: dict[str, Any] = {
        "name": "github.list-prs",
        "version": "1.4.2",
        "description": "Lists the pull requests of the configured repositories.",
        "input_schema": {
            "type": "object",
            "required": ["repository"],
            "properties": {"repository": {"type": "string"}},
        },
        "output_schema": {"type": "object"},
        "idempotent": True,
        "risk": "effectful",
    }
    params.update(overrides)
    return ToolDefinition(**params)


# --- 1. Activation, refusal and revocation (TOOL-003, PERM-005) ---------------


async def test_authorized_invocation_passes_and_is_audited(tool_stack: ToolInvocationStack):
    ref = tool_stack.register_tool(definition=_definition(audited=True))
    tool_stack.grant(ref, "plugin:consumer")
    consumer = tool_stack.make_context("consumer")
    result = consumer.tools.invoke(ref, {"repository": "orbit"})
    assert result == {"echo": {"repository": "orbit"}}
    # AC2: the chain ran check → validation → timeout → execution → audit.
    entries = tool_stack.tool_audit_entries(principal="plugin:consumer")
    assert len(entries) == 1
    entry = entries[0]
    assert entry.object == ref
    assert entry.result == "success"
    assert entry.invocation_id
    assert entry.details["duration_ms"] >= 0
    assert entry.details["args_bytes"] > 0
    assert entry.details["result_bytes"] > 0


async def test_unactivated_invocation_is_denied_before_the_handler(
    tool_stack: ToolInvocationStack,
):
    calls: list[dict[str, Any]] = []
    ref = tool_stack.register_tool(
        definition=_definition(audited=True),
        handler=lambda args: calls.append(dict(args)) or {},
    )
    consumer = tool_stack.make_context("consumer")
    with pytest.raises(PermissionDenied):
        consumer.tools.invoke(ref, {"repository": "orbit"})
    # The handler was never reached (TOOL-003: activation checked first).
    assert calls == []
    # ...and the refusal is audited (PERM-007), both by the permission
    # engine and — an audited tool journalises its refusals too (task 6).
    entries = tool_stack.tool_audit_entries(principal="plugin:consumer")
    assert [entry.result for entry in entries] == ["denied"]
    assert any(
        entry.action == AuditAction.ACCESS_DENIED.value
        for entry in tool_stack.audit_entries(principal="plugin:consumer")
    )


async def test_revocation_is_effective_at_the_next_invocation(
    tool_stack: ToolInvocationStack,
):
    ref = tool_stack.register_tool()
    grant = tool_stack.grant(ref, "plugin:consumer")
    consumer = tool_stack.make_context("consumer")
    assert consumer.tools.invoke(ref, {"repository": "orbit"}) is not None
    tool_stack.permissions.authorization.revoke(grant.grant_id)
    # No cache, no restart: the very next call fails (PERM-005).
    with pytest.raises(PermissionDenied):
        consumer.tools.invoke(ref, {"repository": "orbit"})
    # The consultation observes it too (CAP-005).
    assert consumer.tools.is_authorized(ref) is False


async def test_discovery_lists_every_tool_with_the_caller_state(
    tool_stack: ToolInvocationStack,
):
    """AC1: a registered tool appears in ``ctx.tools.discover()`` with the
    caller's authorization state (ARCH-004: discovery is never a right)."""
    ref = tool_stack.register_tool()
    other = tool_stack.make_context("consumer")
    granted = tool_stack.make_context("granted")
    tool_stack.grant(ref, "plugin:granted")
    rows = {row.ref: row for row in other.tools.discover()}
    assert rows[ref].authorization_state is AuthorizationState.NOT_AUTHORIZED
    assert rows[ref].risk == "effectful"
    granted_rows = {row.ref: row for row in granted.tools.discover()}
    assert granted_rows[ref].authorization_state is AuthorizationState.AUTHORIZED
    # Pattern filtering keeps the declared contract surface.
    assert other.tools.discover(pattern="github.list-*")[0].ref == ref
    assert other.tools.discover(pattern="nope.*") == []


# --- 2. Invalid schema: rejected before the handler (TOOL-001) ----------------


async def test_invalid_args_are_rejected_before_the_handler_tool_001(
    tool_stack: ToolInvocationStack,
):
    calls: list[dict[str, Any]] = []
    ref = tool_stack.register_tool(
        definition=_definition(audited=True),
        handler=lambda args: calls.append(dict(args)) or {},
    )
    tool_stack.grant(ref, "plugin:consumer")
    consumer = tool_stack.make_context("consumer")
    with pytest.raises(ValidationFailed, match="repository"):
        consumer.tools.invoke(ref, {"repository": 42})  # wrong type
    assert calls == []  # the handler was NEVER executed
    with pytest.raises(ValidationFailed):
        consumer.tools.invoke(ref, {})  # missing required property
    assert calls == []
    # The failed attempts are journaled for the audited tool.
    entries = tool_stack.tool_audit_entries(principal="plugin:consumer")
    assert [entry.result for entry in entries] == ["validation_failed", "validation_failed"]


# --- 3. Timeout (arch. 14 §8, arch. 16 §5) -------------------------------------


async def test_a_slow_handler_times_out_and_the_failure_is_audited(
    tool_stack: ToolInvocationStack,
):
    cancelled: list[bool] = []

    async def slow_handler(args: Any) -> Any:
        try:
            await asyncio.sleep(5.0)
        except asyncio.CancelledError:
            cancelled.append(True)
            raise
        return {}

    ref = tool_stack.register_tool(
        definition=_definition(timeout_default=0.2, audited=True), handler=slow_handler
    )
    tool_stack.grant(ref, "plugin:consumer")
    consumer = tool_stack.make_context("consumer")
    with pytest.raises(OperationTimeout, match="timed out"):
        consumer.tools.invoke(ref, {"repository": "orbit"})
    # The async handler was cancelled: the handler resources are stopped.
    await asyncio.sleep(0.05)
    assert cancelled == [True]
    entries = tool_stack.tool_audit_entries(principal="plugin:consumer")
    assert [entry.result for entry in entries] == ["timeout"]


async def test_the_caller_bound_overrides_the_declared_default(
    tool_stack: ToolInvocationStack,
):
    async def slow_handler(args: Any) -> Any:
        await asyncio.sleep(5.0)
        return {}

    ref = tool_stack.register_tool(
        definition=_definition(timeout_default=30.0, audited=True), handler=slow_handler
    )
    tool_stack.grant(ref, "plugin:consumer")
    consumer = tool_stack.make_context("consumer")
    with pytest.raises(OperationTimeout):
        consumer.tools.invoke(ref, {"repository": "orbit"}, timeout=0.2)


async def test_a_raising_handler_is_contained_as_tool_error(
    tool_stack: ToolInvocationStack,
):
    def broken_handler(args: Any) -> Any:
        raise RuntimeError("provider bug")

    ref = tool_stack.register_tool(handler=broken_handler)
    tool_stack.grant(ref, "plugin:consumer")
    consumer = tool_stack.make_context("consumer")
    with pytest.raises(ToolError, match="RuntimeError"):
        consumer.tools.invoke(ref, {"repository": "orbit"})
    assert "provider bug" not in str(tool_stack.audit_entries()[-1])  # contained


# --- 4. Sharing between plugins (TOOL-004) ------------------------------------


async def test_plugin_b_consumes_the_tool_of_plugin_a(tool_stack: ToolInvocationStack):
    ref = tool_stack.register_tool(provider="provider-a")
    tool_stack.grant(ref, "plugin:consumer-b")
    consumer_b = tool_stack.make_context("consumer-b")
    assert consumer_b.tools.invoke(ref, {"repository": "orbit"}) == {
        "echo": {"repository": "orbit"}
    }


async def test_revoking_consumer_b_leaves_the_other_consumers_untouched(
    tool_stack: ToolInvocationStack,
):
    ref = tool_stack.register_tool(provider="provider-a")
    grant_b = tool_stack.grant(ref, "plugin:consumer-b")
    tool_stack.grant(ref, "plugin:consumer-c")
    consumer_b = tool_stack.make_context("consumer-b")
    consumer_c = tool_stack.make_context("consumer-c")
    assert consumer_b.tools.invoke(ref, {"repository": "orbit"}) is not None
    tool_stack.permissions.authorization.revoke(grant_b.grant_id)
    with pytest.raises(PermissionDenied):
        consumer_b.tools.invoke(ref, {"repository": "orbit"})
    # Same chain, other principal: consumer C is unaffected.
    assert consumer_c.tools.invoke(ref, {"repository": "orbit"}) is not None


# --- 5. Dangerous tools are always audited (TOOL-002) --------------------------


async def test_a_dangerous_tool_cannot_opt_out_of_the_audit_tool_002(
    tool_stack: ToolInvocationStack,
):
    """The declaration tries ``audited=False``; the Core forces the audit
    and journals the invocation (defense in depth, AC7)."""
    ref = tool_stack.register_tool(
        definition=_definition(risk="dangerous", audited=False),
        handler=lambda args: {"shell": "echo"},
    )
    # The Core-side metadata was forced...
    record = tool_stack.tool_registry.get(parse_capability_ref(ref))
    assert record.risk is ToolRisk.DANGEROUS
    assert record.audited is True
    tool_stack.grant(ref, "plugin:consumer")
    consumer = tool_stack.make_context("consumer")
    assert consumer.tools.invoke(ref, {"repository": "orbit"}) == {"shell": "echo"}
    entries = tool_stack.tool_audit_entries(principal="plugin:consumer")
    assert [entry.result for entry in entries] == ["success"]
    assert entries[0].details["risk"] == "dangerous"


async def test_a_non_audited_tool_journals_no_tool_entry(
    tool_stack: ToolInvocationStack,
):
    ref = tool_stack.register_tool(definition=_definition(audited=False))
    tool_stack.grant(ref, "plugin:consumer")
    consumer = tool_stack.make_context("consumer")
    consumer.tools.invoke(ref, {"repository": "orbit"})
    # The permission decision is still audited (PERM-007); only the
    # tool-specific TOOL_INVOKED entry is absent for a non-audited tool.
    assert tool_stack.tool_audit_entries(principal="plugin:consumer") == []
    assert any(
        entry.action == AuditAction.ACCESS_GRANTED.value
        for entry in tool_stack.audit_entries(principal="plugin:consumer")
    )


# --- 6. Quotas (arch. 12 §8) — one shared counter, isolated consumers ---------


async def test_quota_overrun_is_isolated_per_consumer(tool_stack: ToolInvocationStack):
    ref = tool_stack.register_tool(definition=_definition(audited=True))
    tool_stack.grant(ref, "plugin:consumer")
    tool_stack.grant(ref, "plugin:other")
    consumer = tool_stack.make_context("consumer")
    other = tool_stack.make_context("other")
    for _ in range(3):
        consumer.tools.invoke(ref, {"repository": "orbit"})
    with pytest.raises(QuotaExceeded):
        consumer.tools.invoke(ref, {"repository": "orbit"})
    # Another consumer on the same tool is never penalised.
    assert other.tools.invoke(ref, {"repository": "orbit"}) is not None
    # The audited tool journals the overrun for the saturated consumer only.
    results = [entry.result for entry in tool_stack.tool_audit_entries(principal="plugin:consumer")]
    assert results == ["success", "success", "success", "quota_exceeded"]
    assert [entry.result for entry in tool_stack.tool_audit_entries(principal="plugin:other")] == [
        "success"
    ]


async def test_the_quota_counter_is_shared_with_ctx_capabilities(
    tool_stack: ToolInvocationStack,
):
    """Prompt 06-01 §12: one counter per (consumer, capability ref) — an
    invocation through ``ctx.capabilities`` and one through ``ctx.tools``
    count in the **same** window, never a double count."""
    ref = tool_stack.register_tool()
    tool_stack.grant(ref, "plugin:consumer")
    consumer = tool_stack.make_context("consumer")
    consumer.capabilities.invoke(ref, {"repository": "orbit"})  # 1
    consumer.capabilities.invoke(ref, {"repository": "orbit"})  # 2
    consumer.tools.invoke(ref, {"repository": "orbit"})  # 3
    with pytest.raises(QuotaExceeded):
        consumer.capabilities.invoke(ref, {"repository": "orbit"})  # 4 → refused
    with pytest.raises(QuotaExceeded):
        consumer.tools.invoke(ref, {"repository": "orbit"})  # still refused


# --- 7. Error ordering: the authorization never leaks the liveness ------------


async def test_a_withdrawn_tool_without_grant_is_permission_denied(
    tool_stack: ToolInvocationStack,
):
    """A consumer without activation cannot distinguish "no grant" from
    "tool withdrawn": the refusal is the authorization decision only."""
    ref = tool_stack.register_tool()
    consumer = tool_stack.make_context("consumer")
    tool_stack.tool_manager.withdraw_tool("provider-a", ref)
    with pytest.raises(PermissionDenied):
        consumer.tools.invoke(ref, {"repository": "orbit"})


async def test_a_withdrawn_tool_with_a_grant_is_capability_not_found(
    tool_stack: ToolInvocationStack,
):
    """A granted caller sees the canonical liveness error (LC-006):
    ``CapabilityNotFound``, never ``PermissionDenied``."""
    ref = tool_stack.register_tool()
    tool_stack.grant(ref, "plugin:consumer")
    consumer = tool_stack.make_context("consumer")
    assert consumer.tools.invoke(ref, {"repository": "orbit"}) is not None
    tool_stack.tool_manager.withdraw_tool("provider-a", ref)
    with pytest.raises(CapabilityNotFound):
        consumer.tools.invoke(ref, {"repository": "orbit"})
    # The consultation is a point-in-time evaluation, not a liveness probe.
    assert consumer.tools.is_authorized(ref) is True


async def test_a_tool_result_wrapper_is_unwrapped_and_the_plain_value_returned(
    tool_stack: ToolInvocationStack,
):
    ref = tool_stack.register_tool(handler=lambda args: ToolResult(data={"prs": []}))
    tool_stack.grant(ref, "plugin:consumer")
    consumer = tool_stack.make_context("consumer")
    assert consumer.tools.invoke(ref, {"repository": "orbit"}) == {"prs": []}
