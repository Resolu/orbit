"""Integration scenarios of the permission layer (prompt 05-02 §8).

The scenarios run the **real** stack — StorageManager, AuditLog,
CapabilityRegistry, AuthorizationRegistry, PermissionManager, EventBus —
behind the real SDK proxies (``PluginContext`` → ``CapabilityAccess`` /
``EventAccess``), exactly as an in-process plugin reaches the Core:

1. default deny: inter-plugin invocation and foreign event publish/subscribe
   are refused, the plugin's own event space is the PERM-001 exception;
2. hot revocation (PERM-005): a grant revoked between two invocations is
   effective at the very next one, without restart nor invalidation;
3. quotas (arch. 12 §8): rate overrun → ``QuotaExceeded`` + audit entry;
   oversized payload rejected before the handler runs;
4. refusal audit: every refusal produces an append-only entry with the
   principal, the object, the decision and the context;
5. identity spoofing (PERM-004): a forged identity claim inside the payload
   never changes who is evaluated or audited;
6. encadrement: a handler exceeding its timeout → ``OperationTimeout``; a
   handler exception → a canonical SDK error, never the raw exception;
7. no SDK mutation (SDK-004): no SDK surface creates, modifies or revokes
   a grant.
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
from orbit.core.permissions.manager import PermissionManager
from orbit.core.permissions.quotas import QuotaOptions
from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.sdkhost.capabilities import SdkCapabilitiesProvider
from orbit.core.sdkhost.invocation import InvocationOptions
from orbit.core.sdkhost.providers import SdkEventProvider
from orbit.core.storage.manager import StorageManager
from orbit.sdk._host import SdkProviders
from orbit.sdk.capabilities import CapabilityDefinition as SdkCapabilityDefinition
from orbit.sdk.context import PluginContext
from orbit.sdk.errors import (
    OperationTimeout,
    PermissionDenied,
    QuotaExceeded,
    SdkError,
)

pytestmark = pytest.mark.integration

#: Small quota values so the scenarios trigger the real limits fast
#: (the production defaults of arch. 12 §8 are asserted in unit tests).
_TEST_QUOTAS = QuotaOptions(rate_per_minute=3, payload_max_bytes={"generic": 256})


class PermissionProxyStack:
    """The real permission stack behind the real SDK proxies."""

    def __init__(self, home: Path) -> None:
        self._home = home
        self.storage = StorageManager(home)

    async def start(self) -> None:
        await self.storage.start()
        self.permissions = await build_permission_stack(self.storage)
        self.bus = EventBus()
        await self.bus.start()
        self.capabilities_provider = SdkCapabilitiesProvider(
            self.permissions.capabilities,
            self.bus,
            permission_manager=self.permissions.manager,
            audit_log=self.permissions.audit,
            invocation_options=InvocationOptions(
                handler_timeout_seconds=1.0, quota_options=_TEST_QUOTAS
            ),
        )
        # The factory binds the Core loop at each activation assembly; the
        # test coroutine runs on that same loop (pytest-asyncio).
        self.capabilities_provider.set_host_loop(asyncio.get_running_loop())
        self.event_provider = SdkEventProvider(self.bus, self.permissions.manager)

    async def aclose(self) -> None:
        await stop_permission_stack(self.permissions)
        await self.bus.stop()
        await self.storage.stop()

    # ------------------------------------------------------------ helpers ---

    def make_context(self, plugin_id: str) -> PluginContext:
        """Build one plugin context over the real providers (ARCH-002)."""
        providers = SdkProviders(
            events=self.event_provider,  # type: ignore[arg-type]
            capabilities=self.capabilities_provider,  # type: ignore[arg-type]
        )
        return PluginContext(
            plugin_id=plugin_id,
            plugin_version="1.0.0",
            instance_id=f"{plugin_id}-instance",
            providers=providers,
        )

    def expose_feed(self, *, handler: Any, input_schema: dict[str, Any] | None = None) -> str:
        """The ``provider`` plugin exposes its capability (Initialize window)."""
        provider_context = self.make_context("provider")
        return provider_context.capabilities.expose(
            SdkCapabilityDefinition(
                kind="generic",
                name="pr-feed",
                version="2.0.0",
                description="PR feed",
                input_schema=input_schema,
            ),
            handler,
        )

    def grant(self, ref: str, consumer: str = "plugin:consumer") -> Any:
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


@pytest.fixture(name="proxy_stack")
async def _proxy_stack(tmp_path: Path):
    stack = PermissionProxyStack(tmp_path / "home")
    await stack.start()
    try:
        yield stack
    finally:
        await stack.aclose()


# --- 1. Default deny (PERM-001) ---------------------------------------------


async def test_default_deny_inter_plugin_invocation(proxy_stack: PermissionProxyStack):
    ref = proxy_stack.expose_feed(handler=lambda payload: {"prs": []})
    consumer = proxy_stack.make_context("consumer")
    with pytest.raises(PermissionDenied):
        consumer.capabilities.invoke(ref, {})
    # ...and the refusal is audited (scenario 4, asserted once here too).
    entries = proxy_stack.audit_entries(principal="plugin:consumer")
    assert entries
    assert all(entry.action == AuditAction.ACCESS_DENIED.value for entry in entries)


async def test_own_event_space_allowed_foreign_events_denied(
    proxy_stack: PermissionProxyStack,
):
    consumer = proxy_stack.make_context("consumer")
    received: list[str] = []
    # Own space: the PERM-001 documented exception (publish + subscribe).
    consumer.events.subscribe("event.consumer.*", lambda event: received.append(event.type))
    published = consumer.events.publish("event.consumer.started", {"n": 1})
    assert published.type == "event.consumer.started"
    await asyncio.sleep(0.05)
    assert received == ["event.consumer.started"]
    # Foreign events: default deny, both directions.
    with pytest.raises(PermissionDenied):
        consumer.events.publish("event.provider.tick", {"n": 1})
    with pytest.raises(PermissionDenied):
        consumer.events.subscribe("event.provider.*", lambda event: None)


# --- 2. Hot revocation (PERM-005) --------------------------------------------


async def test_revocation_is_effective_at_the_next_invocation(
    proxy_stack: PermissionProxyStack,
):
    ref = proxy_stack.expose_feed(handler=lambda payload: {"prs": []})
    grant = proxy_stack.grant(ref)
    consumer = proxy_stack.make_context("consumer")
    assert consumer.capabilities.invoke(ref, {}) == {"prs": []}
    proxy_stack.permissions.authorization.revoke(grant.grant_id)
    # The very next invocation fails: no cache, no restart, no invalidation.
    with pytest.raises(PermissionDenied):
        consumer.capabilities.invoke(ref, {})


# --- 3. Quotas (arch. 12 §8) --------------------------------------------------


async def test_rate_quota_exceeded_raises_quota_exceeded_and_is_audited(
    proxy_stack: PermissionProxyStack,
):
    ref = proxy_stack.expose_feed(handler=lambda payload: {"ok": True})
    proxy_stack.grant(ref)
    consumer = proxy_stack.make_context("consumer")
    for _ in range(_TEST_QUOTAS.rate_per_minute):
        assert consumer.capabilities.invoke(ref, {}) == {"ok": True}
    with pytest.raises(QuotaExceeded):
        consumer.capabilities.invoke(ref, {})
    entries = proxy_stack.permissions.audit.query(action=AuditAction.QUOTA_EXCEEDED.value)
    assert entries
    assert entries[-1].principal == "plugin:consumer"
    assert entries[-1].object == ref


async def test_oversized_payload_is_rejected_before_the_handler(
    proxy_stack: PermissionProxyStack,
):
    executed: list[dict[str, Any]] = []

    def handler(payload: dict[str, Any]) -> dict[str, Any]:
        executed.append(payload)
        return {"ok": True}

    ref = proxy_stack.expose_feed(handler=handler)
    proxy_stack.grant(ref)
    consumer = proxy_stack.make_context("consumer")
    with pytest.raises(QuotaExceeded):
        consumer.capabilities.invoke(ref, {"blob": "x" * 1024})
    assert executed == []  # the plugin code never ran


# --- 4. Refusal audit ---------------------------------------------------------


async def test_every_refusal_is_audited_with_principal_object_and_context(
    proxy_stack: PermissionProxyStack,
):
    ref = proxy_stack.expose_feed(handler=lambda payload: {"prs": []})
    consumer = proxy_stack.make_context("consumer")
    with pytest.raises(PermissionDenied):
        consumer.capabilities.invoke(ref, {})
    entries = [
        entry
        for entry in proxy_stack.audit_entries(principal="plugin:consumer")
        if entry.object == ref
    ]
    assert entries
    entry = entries[-1]
    assert entry.action == AuditAction.ACCESS_DENIED.value
    assert entry.result == "denied"
    assert entry.principal == "plugin:consumer"
    assert entry.invocation_id  # the correlation context is recorded


# --- 5. Identity spoofing (PERM-004) ------------------------------------------


async def test_forged_identity_in_payload_is_ignored_and_audited(
    proxy_stack: PermissionProxyStack,
):
    seen: list[dict[str, Any]] = []

    def handler(payload: dict[str, Any]) -> dict[str, Any]:
        seen.append(payload)
        return {"ok": True}

    ref = proxy_stack.expose_feed(handler=handler)
    proxy_stack.grant(ref, consumer="plugin:consumer")
    consumer = proxy_stack.make_context("consumer")
    # The payload claims another principal: plain data the Core never trusts.
    assert consumer.capabilities.invoke(ref, {"principal": "plugin:admin"}) == {"ok": True}
    entries = [
        entry
        for entry in proxy_stack.audit_entries()
        if entry.object == ref and entry.action == AuditAction.ACCESS_GRANTED.value
    ]
    assert entries
    assert entries[-1].principal == "plugin:consumer"  # the verified identity
    # And without a grant for the *claimed* principal, nothing changes: the
    # evaluation never used the payload claim.
    assert all(entry.principal != "plugin:admin" for entry in entries)


# --- 6. Encadrement ------------------------------------------------------------


async def test_slow_handler_raises_operation_timeout(proxy_stack: PermissionProxyStack):
    async def slow_handler(payload: dict[str, Any]) -> dict[str, Any]:
        await asyncio.sleep(5.0)
        return {"ok": True}

    ref = proxy_stack.expose_feed(handler=slow_handler)
    proxy_stack.grant(ref)
    consumer = proxy_stack.make_context("consumer")
    with pytest.raises(OperationTimeout):
        consumer.capabilities.invoke(ref, {}, timeout=3.0)


async def test_handler_exception_leaves_as_a_canonical_sdk_error(
    proxy_stack: PermissionProxyStack,
):
    def broken_handler(payload: dict[str, Any]) -> dict[str, Any]:
        raise ZeroDivisionError("provider bug")

    ref = proxy_stack.expose_feed(handler=broken_handler)
    proxy_stack.grant(ref)
    consumer = proxy_stack.make_context("consumer")
    with pytest.raises(SdkError) as excinfo:
        consumer.capabilities.invoke(ref, {})
    # Never the raw exception (GLOB-003).
    assert "ZeroDivisionError" not in type(excinfo.value).__name__
    assert excinfo.value.__cause__ is not None


# --- 7. No SDK mutation (SDK-004, PERM-002) ------------------------------------


async def test_no_sdk_surface_creates_modifies_or_revokes_a_grant(
    proxy_stack: PermissionProxyStack,
):
    ref = proxy_stack.expose_feed(handler=lambda payload: {"prs": []})
    grant = proxy_stack.grant(ref)
    consumer = proxy_stack.make_context("consumer")
    provider = proxy_stack.make_context("provider")

    forbidden_names = ("grant", "revoke", "suspend", "restore", "permission")
    for context in (consumer, provider):
        surfaces = [context.capabilities, context.events]
        for surface in surfaces:
            for name in dir(surface):
                if name.startswith("_"):
                    continue
                assert not any(token in name.lower() for token in forbidden_names), (
                    f"{type(surface).__name__}.{name} looks like a permission mutation"
                )
    # The whole context too: no attribute reachable from the SDK creates,
    # modifies or revokes a grant (SDK-004). Since 05-03 (prompt 05-03
    # task 5) ``ctx.permissions`` is a legitimate surface of the context:
    # it is a strictly read-side consultation (its own no-mutation sweep
    # lives in test_access_requests_flow.py), so it is exempt here.
    for name in dir(consumer):
        if name.startswith("_"):
            continue
        if name == "permissions":
            continue
        assert not any(token in name.lower() for token in forbidden_names)
    # The grant itself is untouched by any SDK call made above.
    assert proxy_stack.permissions.authorization.get(grant.grant_id).state.value == "active"


async def test_manager_is_never_exposed_to_the_sdk(proxy_stack: PermissionProxyStack):
    """PERM-002: the PermissionManager is Core-internal — no SDK proxy
    carries it (the scenario-7 structural sweep, from the other side)."""
    consumer = proxy_stack.make_context("consumer")
    for surface in (consumer, consumer.capabilities, consumer.events):
        for name in dir(surface):
            if name.startswith("_"):
                continue
            attribute = getattr(surface, name, None)
            assert not isinstance(attribute, PermissionManager)
            assert type(attribute).__name__ != "PermissionManager"
