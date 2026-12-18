"""Integration tests of the permission registers on real components
(prompt 05-01 §8): a real ``orbit.db``, a real EventBus, the real
LifecycleManager, PluginLoader and installation pipeline, fake plugins in a
temporary plugins directory.

Scenarios: the lifecycle of a capability aligned on the transitions
(Activate → available; Stop → withdrawn **before** ``on_stop``, LC-006;
Pause → unavailable; failed Initialize → no residual registration), the
lifecycle of a grant (creation, suspension at the consumer uninstallation,
restoration after confirmation, revocation, COMPAT-003), the append-only
audit, the persistence across a restart and the CORE-003 decoupling.
"""

from __future__ import annotations

import asyncio
import textwrap
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from conftest import LIFECYCLE_TEST_TIMEOUTS
from orbit.core.events.bus import EventBus
from orbit.core.permissions.audit import AuditLog
from orbit.core.permissions.authorization import AuthorizationRegistry, GrantRequest
from orbit.core.permissions.availability import CapabilityAvailabilityWatcher
from orbit.core.permissions.capabilities import (
    CapabilityDefinition,
    CapabilityRegistry,
    CapabilityStatus,
)
from orbit.core.permissions.errors import (
    CapabilityNotFoundError,
    CapabilityUnavailableError,
    GrantStateError,
)
from orbit.core.permissions.manager import PermissionManager
from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.plugins.installation.pipeline import InstallationPipeline
from orbit.core.plugins.lifecycle.manager import LifecycleManager, LifecycleTransitionFailed
from orbit.core.plugins.lifecycle.timeouts import TimeoutPolicy
from orbit.core.plugins.loader.loader import PluginLoader
from orbit.core.plugins.registry.registry import PluginRegistry
from orbit.core.plugins.registry.states import PluginState
from orbit.core.sdkhost.factory import SdkContextFactory
from orbit.core.storage.manager import StorageManager

pytestmark = pytest.mark.integration


# --------------------------------------------------------------------------
# Stack: storage → permission registers → plugin system, with the SDK
# capability bridge and the PERM-006 uninstallation hook wired (the app
# bootstrap wiring of prompt 05-01).
# --------------------------------------------------------------------------


class PermissionStack(SimpleNamespace):
    async def aclose(self) -> None:
        await self.manager.stop()
        await self.permission_manager.stop()
        if self.watcher is not None:
            await self.watcher.stop()
        await self.bus.stop()
        await self.loader.stop()
        await self.plugin_registry.stop()
        await self.authorization.stop()
        await self.capabilities.stop()
        await self.audit.stop()
        await self.storage.stop()


@pytest.fixture(name="permission_stack_factory")
async def _permission_stack_factory(tmp_path: Path):
    stacks: list[PermissionStack] = []

    async def _make(home: Path | None = None, *, with_watcher: bool = False) -> PermissionStack:
        home = home if home is not None else tmp_path / f"home-{len(stacks)}"
        storage = StorageManager(home)
        await storage.start()
        audit = AuditLog(storage)
        await audit.start()
        capabilities = CapabilityRegistry(storage)
        await capabilities.start()
        authorization = AuthorizationRegistry(storage, audit)
        await authorization.start()
        plugin_registry = PluginRegistry(storage)
        await plugin_registry.start()
        plugins_dir = home / "plugins"
        plugins_dir.mkdir(parents=True, exist_ok=True)
        loader = PluginLoader(plugins_dir, plugin_registry)
        await loader.start()
        bus = EventBus()
        await bus.start()
        # Since 05-02 the SDK host is wired with the real authorization
        # stack: the PermissionManager guards every capability invocation
        # and event publish/subscription (prompt 05-02, arch. 12 §2/§3).
        permission_manager = PermissionManager(
            capability_registry=capabilities,
            authorization_registry=authorization,
            audit_log=audit,
        )
        await permission_manager.start()
        factory = SdkContextFactory(
            event_bus=bus,
            storage=storage,
            capability_registry=capabilities,
            permission_manager=permission_manager,
            audit_log=audit,
        )
        manager = LifecycleManager(
            plugin_registry,
            loader,
            bus,
            timeout_policy=TimeoutPolicy(defaults=LIFECYCLE_TEST_TIMEOUTS),
            context_factory=factory,
        )
        await manager.start()
        pipeline = InstallationPipeline(
            registry=plugin_registry,
            loader=loader,
            lifecycle=manager,
            storage=storage,
            plugins_dir=plugins_dir,
        )
        # PERM-006: the uninstallation suspends the consumer's grants — the
        # hook announced by prompt 02-05, wired like the app bootstrap does.
        pipeline.grant_suspension_hook = authorization.suspend_consumer_grants
        stack = PermissionStack(
            home=home,
            storage=storage,
            audit=audit,
            capabilities=capabilities,
            authorization=authorization,
            plugin_registry=plugin_registry,
            loader=loader,
            bus=bus,
            factory=factory,
            manager=manager,
            permission_manager=permission_manager,
            pipeline=pipeline,
            plugins_dir=plugins_dir,
            watcher=None,
        )
        if with_watcher:
            stack.watcher = CapabilityAvailabilityWatcher(bus, capabilities)
            await stack.watcher.start()
        stacks.append(stack)
        return stack

    yield _make
    for stack in reversed(stacks):
        if stack.watcher is not None:
            await stack.watcher.stop()
        await stack.aclose()


def _plugin_source(*, fail_initialize: bool = False) -> str:
    """A plugin exposing one generic capability and recording its SDK
    observations (LC-006 order, late exposure, double exposure)."""
    return textwrap.dedent(
        f"""
        from orbit.sdk import CapabilityDefinition, PluginContext


        class Plugin:
            def __init__(self):
                self.observations = []

            async def on_initialize(self, ctx: PluginContext):
                try:
                    ref = ctx.capabilities.expose(
                        CapabilityDefinition(
                            kind="generic",
                            name="pr-feed",
                            version="2.0.0",
                            description="Paged pull-request feed.",
                        ),
                        lambda payload: {{"echo": payload}},
                    )
                    self.observations.append(("exposed", ref))
                except Exception as error:
                    self.observations.append(("expose-error", type(error).__name__))
                if {fail_initialize!r}:
                    msg = "boom"
                    raise RuntimeError(msg)

            async def on_start(self, ctx: PluginContext):
                try:
                    ctx.capabilities.expose(
                        CapabilityDefinition(kind="generic", name="late", version="1.0.0"),
                        lambda payload: None,
                    )
                except Exception as error:
                    self.observations.append(("late-expose-error", type(error).__name__))

            async def on_stop(self, ctx: PluginContext):
                ctx.events.publish("event.cap-demo.stopped-marker", {{"bye": True}})


        def create_plugin():
            return Plugin()
        """
    )


def _manifest(plugin_id: str) -> str:
    return (
        textwrap.dedent(
            f"""
        apiVersion: 1
        id: {plugin_id}
        name: Capability Demo
        version: 0.1.0
        description: Fake plugin exposing one capability.
        orbit:
          min: "0.1.0"
        sdk:
          min: "0.1.0"
        entry:
          module: plugin
          factory: create_plugin
        capabilities:
          - kind: generic
            name: pr-feed
            description: pr-feed
        """
        )
        + "\n"
    )


def _write_plugin(
    plugins_dir: Path,
    plugin_id: str,
    *,
    source: str | None = None,
) -> Path:
    folder = plugins_dir / plugin_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "orbit.plugin.yaml").write_text(_manifest(plugin_id), encoding="utf-8")
    (folder / "plugin.py").write_text(
        source if source is not None else _plugin_source(), encoding="utf-8"
    )
    return folder


def _register(stack: PermissionStack, folder: Path, plugin_id: str) -> None:
    stack.plugin_registry.register_installed(
        plugin_id=plugin_id,
        name="Capability Demo",
        version="0.1.0",
        execution_mode="in-process",
        folder_path=str(folder),
        folder_fingerprint="fp-capabilities",
    )


async def _wait_for(predicate: Callable[[], bool], timeout: float = 3.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not predicate():
        if loop.time() > deadline:
            msg = "condition not reached in time"
            raise AssertionError(msg)
        await asyncio.sleep(0.01)


# --------------------------------------------------------------------------
# Lifecycle of a capability (arch. 11 §6, LC-006)
# --------------------------------------------------------------------------


class TestCapabilityLifecycle:
    async def test_activate_registers_then_stop_withdraws_before_on_stop(
        self, permission_stack_factory: Callable[..., Any]
    ) -> None:
        stack = await permission_stack_factory()
        events: list[Any] = []
        stack.bus.subscribe(
            "plugin.*.capability.*", lambda event: events.append(event), consumer="test"
        )
        stack.bus.subscribe(
            "event.cap-demo.stopped-marker",
            lambda event: events.append(event),
            consumer="test-marker",
        )
        folder = _write_plugin(stack.plugins_dir, "cap-demo")
        _register(stack, folder, "cap-demo")

        handle = stack.manager.request_transition("cap-demo", PluginState.ACTIVE)
        assert await handle.result() is PluginState.ACTIVE
        ref = parse_capability_ref("generic:cap-demo:pr-feed@2")
        record = stack.capabilities.get(ref)
        assert record.provider_id == "cap-demo"
        assert record.status is CapabilityStatus.AVAILABLE
        assert record.description == "Paged pull-request feed."
        await _wait_for(lambda: len(events) >= 1)
        assert events[0].type == "plugin.cap-demo.capability.registered"
        assert events[0].data["capability_ref"] == str(ref)

        # Stop: the withdrawal event precedes the on_stop marker (LC-006:
        # the capability leaves the registry BEFORE on_stop runs).
        stopped = stack.manager.request_transition("cap-demo", PluginState.INSTALLED)
        assert await stopped.result() is PluginState.INSTALLED
        with pytest.raises(CapabilityNotFoundError):
            stack.capabilities.get(ref)
        await _wait_for(lambda: len(events) >= 2)
        assert events[1].type == "plugin.cap-demo.capability.withdrawn"
        marker_index = next(
            (
                index
                for index, event in enumerate(events)
                if event.type == "event.cap-demo.stopped-marker"
            ),
            None,
        )
        assert marker_index is not None, "the on_stop marker event was not published"
        assert marker_index > 1, "the withdrawal must precede the on_stop marker (LC-006)"

    async def test_pause_makes_the_capability_unavailable_but_listed(
        self, permission_stack_factory: Callable[..., Any]
    ) -> None:
        stack = await permission_stack_factory(with_watcher=True)
        folder = _write_plugin(stack.plugins_dir, "cap-demo")
        _register(stack, folder, "cap-demo")
        await stack.manager.request_transition("cap-demo", PluginState.ACTIVE).result()

        await stack.manager.request_transition("cap-demo", PluginState.PAUSED).result()
        ref = parse_capability_ref("generic:cap-demo:pr-feed@2")
        await _wait_for(lambda: stack.capabilities.get(ref).status is CapabilityStatus.PAUSED)
        record = stack.capabilities.get(ref)
        assert record.status is CapabilityStatus.PAUSED  # still inventoried...
        with pytest.raises(CapabilityUnavailableError):
            stack.capabilities.ensure_invokable(ref)  # ...but not invokable

        await stack.manager.request_transition("cap-demo", PluginState.ACTIVE).result()
        await _wait_for(lambda: stack.capabilities.get(ref).status is CapabilityStatus.AVAILABLE)

    async def test_failed_initialize_leaves_no_residual_registration(
        self, permission_stack_factory: Callable[..., Any]
    ) -> None:
        stack = await permission_stack_factory()
        folder = _write_plugin(
            stack.plugins_dir,
            "cap-demo",
            source=_plugin_source(fail_initialize=True),
        )
        _register(stack, folder, "cap-demo")
        with pytest.raises(LifecycleTransitionFailed):
            await stack.manager.request_transition("cap-demo", PluginState.ACTIVE).result()
        # Compensation (arch. 06 §6): no half-exposed state survives.
        assert stack.capabilities.list() == []

    async def test_late_exposure_is_refused(
        self, permission_stack_factory: Callable[..., Any]
    ) -> None:
        stack = await permission_stack_factory()
        folder = _write_plugin(stack.plugins_dir, "cap-demo")
        _register(stack, folder, "cap-demo")
        await stack.manager.request_transition("cap-demo", PluginState.ACTIVE).result()
        instance = stack.loader.get_loaded("cap-demo").instance
        # on_start is outside the Initialize window (arch. 06 §3.1): the
        # registration is refused and nothing is registered.
        assert instance.observations[-1] == ("late-expose-error", "CapabilityExposeError")
        assert [record.ref.name for record in stack.capabilities.list()] == ["pr-feed"]

    async def test_the_registered_provider_is_the_verified_identity(
        self, permission_stack_factory: Callable[..., Any]
    ) -> None:
        stack = await permission_stack_factory()
        folder = _write_plugin(stack.plugins_dir, "cap-demo")
        _register(stack, folder, "cap-demo")
        await stack.manager.request_transition("cap-demo", PluginState.ACTIVE).result()
        instance = stack.loader.get_loaded("cap-demo").instance
        # PERM-004: the reference is derived from the Core-verified plugin
        # identity, never from a plugin-declared value.
        assert instance.observations[0] == ("exposed", "generic:cap-demo:pr-feed@2")


# --------------------------------------------------------------------------
# Lifecycle of a grant (arch. 12 §6, PERM-006, COMPAT-003)
# --------------------------------------------------------------------------


class TestGrantLifecycle:
    async def test_uninstallation_suspends_then_confirmation_restores(
        self, permission_stack_factory: Callable[..., Any]
    ) -> None:
        stack = await permission_stack_factory()
        grant = stack.authorization.grant(
            GrantRequest(
                consumer="plugin:cap-demo",
                capability=parse_capability_ref("generic:cap-demo:pr-feed@2"),
                granted_by="user",
                reason="Suivi des PR",
            )
        )
        folder = _write_plugin(stack.plugins_dir, "cap-demo")
        _register(stack, folder, "cap-demo")
        # The uninstallation of the consumer suspends its grants (PERM-006):
        # the pipeline hook wired above, exactly like the app bootstrap.
        outcome = await stack.pipeline.uninstall("cap-demo")
        assert outcome.kind == "uninstalled", outcome.message
        suspended = stack.authorization.get(grant.grant_id)
        assert suspended.state.value == "suspended"
        assert suspended.suspended_at is not None

        # Restoration requires the explicit confirmation (PERM-006).
        with pytest.raises(GrantStateError):
            stack.authorization.restore_consumer_grants("plugin:cap-demo", confirmed=False)
        restored = stack.authorization.restore_consumer_grants("plugin:cap-demo", confirmed=True)
        assert restored == 1
        assert stack.authorization.get(grant.grant_id).state.value == "active"

    async def test_grant_changes_are_published_and_audited(
        self, permission_stack_factory: Callable[..., Any]
    ) -> None:
        stack = await permission_stack_factory()
        grant = stack.authorization.grant(
            GrantRequest(
                consumer="plugin:ci-monitor",
                capability=parse_capability_ref("generic:github-connector:pr-feed@2"),
                granted_by="user",
            )
        )
        stack.authorization.revoke(grant.grant_id)
        actions = [entry.action for entry in stack.audit.query(principal="user")]
        assert actions == ["grant.created", "grant.revoked"]
        history = stack.authorization.history()
        assert [entry.action for entry in history] == ["grant.created", "grant.revoked"]

    async def test_major_version_is_part_of_the_grant_identity_compat_003(
        self, permission_stack_factory: Callable[..., Any]
    ) -> None:
        stack = await permission_stack_factory()
        stack.authorization.grant(
            GrantRequest(
                consumer="plugin:ci-monitor",
                capability=parse_capability_ref("generic:github-connector:pr-feed@1"),
                granted_by="user",
            )
        )
        # A grant for @1 never covers @2 (arch. 18 §2.2)...
        assert stack.authorization.list(capability="generic:github-connector:pr-feed@2") == []
        # ...and a grant exists without any active capability (DEC-V13
        # decoupling: the provider is not even installed here — arch. 11 §6:
        # the grant is kept, without effect, and listing raises nothing).
        assert stack.capabilities.list() == []
        assert len(stack.authorization.list(provider="github-connector")) == 1


# --------------------------------------------------------------------------
# Append-only audit and persistence
# --------------------------------------------------------------------------


class TestAuditAndPersistence:
    async def test_audit_and_grants_survive_a_restart(
        self, permission_stack_factory: Callable[..., Any], tmp_path: Path
    ) -> None:
        home = tmp_path / "restart-home"
        first = await permission_stack_factory(home=home)
        grant = first.authorization.grant(
            GrantRequest(
                consumer="plugin:ci-monitor",
                capability=parse_capability_ref("generic:github-connector:pr-feed@2"),
                granted_by="user",
                reason="Suivi des PR",
            )
        )
        first.authorization.suspend_consumer_grants("plugin:ci-monitor")
        first.capabilities.register(
            provider_id="github-connector",
            definition=CapabilityDefinition(kind="generic", name="pr-feed", version="2.0.0"),
        )
        await first.aclose()

        second_storage = StorageManager(home)
        await second_storage.start()
        try:
            second_audit = AuditLog(second_storage)
            await second_audit.start()
            second_capabilities = CapabilityRegistry(second_storage)
            await second_capabilities.start()
            second_authorization = AuthorizationRegistry(second_storage, second_audit)
            await second_authorization.start()
            # The grants survive the restart with their suspended state...
            fetched = second_authorization.get(grant.grant_id)
            assert fetched.state.value == "suspended"
            assert fetched.reason == "Suivi des PR"
            # ...the audit history too...
            assert second_audit.query(principal="user")
            # ...and the active capability set is reconciled to empty
            # (arch. 11 §1: rebuilt at each activation).
            assert second_capabilities.list() == []
            with pytest.raises(CapabilityNotFoundError):
                second_capabilities.get(parse_capability_ref("generic:github-connector:pr-feed@2"))
        finally:
            await second_authorization.stop()
            await second_capabilities.stop()
            await second_audit.stop()
            await second_storage.stop()
