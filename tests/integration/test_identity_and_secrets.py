"""Integration tests of prompt 11-01: the shared identity path and the
secret store behind the real SDK context.

- an in-process activation and a subprocess activation both take their
  ``(plugin_id, instance_id, token)`` from the same Core registry (DEC-P08);
- the Destroy step revokes the claim (SDK-002);
- ``ctx.secrets`` is audited by the Core and raises ``PluginUnloadedError``
  after Destroy.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import LifecycleStack, register_lifecycle_plugin
from orbit.core.permissions.audit import AuditLog
from orbit.core.plugins.lifecycle.manager import LifecycleTransitionFailed
from orbit.core.plugins.registry.states import PluginState
from orbit.core.runtime.manager import RuntimeSpawnError
from orbit.core.sdkhost.providers import SdkSecretsProvider
from orbit.core.secrets.manager import SecretsManager
from orbit.core.storage.manager import StorageManager
from orbit.sdk import PluginContext, PluginUnloadedError
from orbit.sdk._host import SdkProviders

pytestmark = pytest.mark.integration


class _CapturingRuntime:
    """RuntimeManager double: captures the PluginIdentity, then aborts."""

    def __init__(self) -> None:
        self.identity: Any = None

    async def spawn(
        self,
        manifest: Any,
        data_dir: Path,
        identity: Any,
        *,
        limits: Any = None,
    ) -> Any:
        self.identity = identity
        raise RuntimeSpawnError("captured identity; aborting the test spawn")


async def test_in_process_activation_issues_and_revokes_identity(
    lifecycle_stack_factory: Callable[..., Any],
    make_lifecycle_plugin: Callable[..., Path],
) -> None:
    stack: LifecycleStack = await lifecycle_stack_factory()
    folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin")
    register_lifecycle_plugin(stack, folder, "demo-plugin")

    handle = stack.manager.request_transition("demo-plugin", PluginState.ACTIVE)
    assert await handle.result() is PluginState.ACTIVE

    registry = stack.manager._identity_registry
    claim = registry.current("demo-plugin")
    context = stack.manager._contexts["demo-plugin"]
    assert claim is not None
    assert claim.instance_id == context.instance_id
    assert registry.verify(claim.token, plugin_id="demo-plugin") == claim
    token = claim.token

    stop = stack.manager.request_transition("demo-plugin", PluginState.INSTALLED)
    assert await stop.result() is PluginState.INSTALLED
    assert registry.current("demo-plugin") is None
    assert registry.verify(token) is None


async def test_subprocess_activation_uses_the_same_identity_registry(
    lifecycle_stack_factory: Callable[..., Any],
    make_lifecycle_plugin: Callable[..., Path],
) -> None:
    stack: LifecycleStack = await lifecycle_stack_factory()
    folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin")
    manifest_path = folder / "orbit.plugin.yaml"
    manifest_path.write_text(
        manifest_path.read_text(encoding="utf-8") + "runtime:\n  mode: subprocess\n",
        encoding="utf-8",
    )
    register_lifecycle_plugin(stack, folder, "demo-plugin")
    runtime = _CapturingRuntime()
    stack.manager._runtime_manager = runtime

    handle = stack.manager.request_transition("demo-plugin", PluginState.ACTIVE)
    with pytest.raises(LifecycleTransitionFailed):
        await handle.result()

    identity = runtime.identity
    assert identity is not None
    assert identity.plugin_id == "demo-plugin"
    assert identity.instance_id
    assert identity.token
    # The failed activation leaves no live claim: the token is revoked.
    assert stack.manager._identity_registry.verify(identity.token) is None
    assert stack.manager._identity_registry.active_plugins() == ()


async def test_ctx_secrets_is_audited_and_unloaded_after_destroy(tmp_path: Path) -> None:
    storage = StorageManager(tmp_path / "home")
    await storage.start()
    audit = AuditLog(storage)
    await audit.start()
    manager = SecretsManager(storage, audit_log=audit)
    await manager.start()
    context = PluginContext(
        plugin_id="plugin-a",
        plugin_version="1.0.0",
        instance_id="instance-1",
        providers=SdkProviders(secrets=SdkSecretsProvider(manager)),
    )
    try:
        context.secrets.set("token", "integration-secret-value")
        assert context.secrets.get("token") == "integration-secret-value"
        masked = context.secrets.get_secret("token")
        assert masked is not None
        assert str(masked) == "[REDACTED]"
        assert masked.reveal() == "integration-secret-value"
        entries = audit.query(principal="plugin:plugin-a")
        assert entries
        assert all("integration-secret-value" not in str(entry.details) for entry in entries)

        context._invalidate()
        with pytest.raises(PluginUnloadedError):
            context.secrets.get("token")
    finally:
        await manager.stop()
        await audit.stop()
        await storage.stop()
