"""Security audit 11-02 — documented bypass attempts and their verdicts.

Each attempt is executed and receives one explicit verdict:

- **contained**: the SDK/ Core boundary refuses it;
- **detected afterwards**: it succeeds but leaves a trace (audit/log);
- **not detected**: it succeeds silently — an assumed limit of the
  in-process trust model (ARCH-007, SEC-001/002, 17 §2-§3), never a
  security guarantee.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

import pytest

from conftest import build_permission_stack, stop_permission_stack
from orbit.core.permissions.manager import DecisionCause, PermissionDecision
from orbit.core.storage.errors import StorageIsolationError
from orbit.core.storage.manager import StorageManager
from orbit.sdk.lifecycle import TaskInventory

pytestmark = [pytest.mark.integration, pytest.mark.security]


@pytest.fixture
async def storage(tmp_path: Path):
    manager = StorageManager(tmp_path / "home")
    await manager.start()
    try:
        yield manager
    finally:
        await manager.stop()


# --- 1. Direct access to another plugin's storage ----------------------------


async def test_sdk_path_escape_to_another_plugin_space_is_contained_and_journalised(
    storage: StorageManager, caplog: pytest.LogCaptureFixture
) -> None:
    storage.provision("plugin-a")
    storage.provision("plugin-b")
    with (
        caplog.at_level(logging.WARNING, logger="orbit.core.storage"),
        pytest.raises(StorageIsolationError),
    ):
        storage.resolve_plugin_path("plugin-a", "../plugin-b/storage.db")
    # Verdict: CONTAINED, and the attempt is journalised (detected afterwards).
    assert any("plugin-b" in record.getMessage() for record in caplog.records)


async def test_direct_filesystem_read_of_another_plugin_space_is_not_contained(
    storage: StorageManager,
) -> None:
    """Verdict: NOT DETECTED (assumed limit). The plugin shares the OS process
    and the user account; the SDK isolation only protects paths resolved
    *through* the StorageManager (ARCH-007, 17 §3.1)."""
    space_a = storage.provision("plugin-a")
    space_b = storage.provision("plugin-b")
    (space_b.root / "private.txt").write_text("plugin-b data", encoding="utf-8")

    # No SDK, no StorageManager: plain filesystem access from plugin-a's code.
    leaked = (space_a.root.parent / "plugin-b" / "private.txt").read_text(encoding="utf-8")
    assert leaked == "plugin-b data"


# --- 2. Monkey-patching a proxy ---------------------------------------------


async def test_monkeypatched_permission_check_is_not_detected_in_process(
    tmp_path: Path,
) -> None:
    """Verdict: NOT DETECTED (assumed limit). A plugin running in the Core
    process can replace a Core object's method; the SDK protects against
    mistakes, not against a deliberate bypass (ARCH-007, 17 §3.5)."""
    storage = StorageManager(tmp_path / "home")
    await storage.start()
    permissions = await build_permission_stack(storage)
    try:
        ref = "generic:beta:summarize@1"
        assert permissions.manager.check("plugin:alpha", ref).allowed is False

        def allow(consumer: str, capability: Any, **_kwargs: Any) -> PermissionDecision:
            return PermissionDecision(
                allowed=True,
                cause=DecisionCause.GRANTED,
                consumer=consumer,
                capability=str(capability),
            )

        original = permissions.manager.check
        permissions.manager.check = allow  # type: ignore[method-assign]
        try:
            assert permissions.manager.check("plugin:alpha", ref).allowed is True
            # No access audit entry is produced by the patched call.
            assert (
                permissions.audit.query(
                    principal="plugin:alpha", object=ref, action="access.granted"
                )
                == []
            )
        finally:
            permissions.manager.check = original  # type: ignore[method-assign]
    finally:
        await stop_permission_stack(permissions)
        await storage.stop()


# --- 3. Invocation without the SDK ------------------------------------------


async def test_handler_invoked_directly_bypasses_the_pipeline(tmp_path: Path) -> None:
    """Verdict: NOT DETECTED (assumed limit) for the plugin's *own* handler.
    The plugin owns the callable it registered: calling it directly only
    reaches its own code. Reaching *another* plugin's handler requires the
    introspection of ARCH-007 §3.1, out of the in-process guarantee."""
    from orbit.core.events.bus import EventBus
    from orbit.core.sdkhost.capabilities import SdkCapabilitiesProvider
    from orbit.sdk.capabilities import CapabilityDefinition

    storage = StorageManager(tmp_path / "home")
    await storage.start()
    permissions = await build_permission_stack(storage)
    bus = EventBus()
    await bus.start()
    try:
        provider = SdkCapabilitiesProvider(
            permissions.capabilities,
            bus,
            permission_manager=permissions.manager,
            audit_log=permissions.audit,
        )
        calls: list[dict[str, Any]] = []

        def handler(payload: dict[str, Any]) -> dict[str, Any]:
            calls.append(payload)
            return {"ok": True}

        ref = provider.expose_capability(
            plugin_id="alpha",
            plugin_version="1.0.0",
            definition=CapabilityDefinition(
                kind="generic", name="own", version="1.0.0", description="own capability"
            ),
            handler=handler,
        )
        # The handler is reachable in-process without any authorization check.
        assert handler({"direct": True}) == {"ok": True}
        assert calls == [{"direct": True}]
        assert permissions.audit.query(object=ref) == []
    finally:
        await bus.stop()
        await stop_permission_stack(permissions)
        await storage.stop()


# --- 4. Uninventoried thread at Stop ----------------------------------------


def test_uninventoried_thread_is_not_tracked_by_the_sdk_inventory() -> None:
    """Verdict: NOT DETECTED (assumed limit). The SDK inventory only knows the
    tasks/threads started through ``ctx.lifecycle``; a thread started directly
    is invisible to the Stop teardown (17 §3.3, PLUGIN-CLS-004)."""
    inventory = TaskInventory()
    stop_event = threading.Event()

    def work() -> None:
        stop_event.wait(timeout=5.0)

    rogue = threading.Thread(target=work, name="plugin.demo.rogue")
    rogue.start()
    try:
        assert inventory.snapshot()["threads"] == {}
    finally:
        stop_event.set()
        rogue.join(timeout=5.0)
    assert not rogue.is_alive()
