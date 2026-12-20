"""Unit coverage of the view-action registry and framed dispatch (15-06).

The registry, the SDK proxy and the dispatcher are exercised for real:
duplicate/thread-safety, Initialize-only registration, lifecycle cleanup,
permission re-evaluation, timeout, masked plugin errors and idempotence.
"""

from __future__ import annotations

import asyncio
import json
import threading
from types import SimpleNamespace
from typing import Any

import pytest

from orbit.core.errors import (
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from orbit.core.events.bus import EventBus
from orbit.core.ui.view_actions import (
    ViewActionDispatcher,
    ViewActionError,
    ViewActionRegistry,
)
from orbit.sdk._state import ContextState, Identity
from orbit.sdk.errors import CapabilityUnavailable, UiRegistrationError, ValidationFailed
from orbit.sdk.ui import UiAccess

pytestmark = pytest.mark.unit

PLUGIN_ID = "demo"
VIEW_ID = "demo.main"
INVOCATION_ID = "9c3f1b2a-4d6e-4a2f-9b41-8f0c2f1e7a55"


# ------------------------------------------------------------------ doubles ---


class _FakeUiBridge:
    def __init__(self, permission: str | None = None, renderer: str = "declarative") -> None:
        self.permission = permission
        self.renderer = renderer

    def views(self, plugin_id: str | None = None) -> tuple[Any, ...]:
        _ = plugin_id
        return (
            SimpleNamespace(view_id=VIEW_ID, permission=self.permission, renderer=self.renderer),
        )


class _FakeDecision:
    def __init__(self, allowed: bool) -> None:
        self.allowed = allowed


class _FakePermissionManager:
    def __init__(self, allowed: bool = True) -> None:
        self.allowed = allowed
        self.calls: list[tuple[str, str]] = []

    def evaluate(self, consumer: str, capability: str) -> _FakeDecision:
        self.calls.append((consumer, capability))
        return _FakeDecision(self.allowed)


class _FakeAudit:
    def __init__(self) -> None:
        self.entries: list[dict[str, Any]] = []

    def append(self, **kwargs: Any) -> None:
        self.entries.append(kwargs)


class _FakeDescriptors:
    def __init__(self, descriptor: dict[str, Any]) -> None:
        self.descriptor = descriptor

    def get(self, plugin_id: str, view_id: str) -> dict[str, Any]:
        _ = (plugin_id, view_id)
        return json.loads(json.dumps(self.descriptor))


def _descriptor(handler: str = "run") -> dict[str, Any]:
    return {
        "format": "orbit.view/1",
        "view_id": VIEW_ID,
        "revision": 1,
        "locale": "en",
        "root": {"id": "panel", "type": "Panel", "variant": "standard", "children": []},
        "actions": {
            "go": {
                "kind": "invoke",
                "invocation_id": INVOCATION_ID,
                "handler": handler,
            }
        },
    }


def _dispatcher(
    *,
    handler: Any,
    descriptors: _FakeDescriptors | None = None,
    permission: str | None = None,
    allowed: bool = True,
    audit: _FakeAudit | None = None,
    timeout: float = 1.0,
    renderer: str = "declarative",
) -> tuple[ViewActionDispatcher, ViewActionRegistry, _FakePermissionManager, _FakeAudit]:
    registry = ViewActionRegistry(EventBus(), ui_bridge=_FakeUiBridge(permission))
    registry.register(PLUGIN_ID, "run", handler)
    permissions = _FakePermissionManager(allowed)
    journal = audit or _FakeAudit()
    dispatcher = ViewActionDispatcher(
        registry=registry,
        descriptors=descriptors or _FakeDescriptors(_descriptor()),
        ui_bridge=_FakeUiBridge(permission, renderer),
        permission_manager=permissions,
        audit_log=journal,
        timeout=timeout,
    )
    return dispatcher, registry, permissions, journal


async def _invoke(dispatcher: ViewActionDispatcher, **overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "plugin_id": PLUGIN_ID,
        "view_id": VIEW_ID,
        "action": "go",
        "invocation_id": INVOCATION_ID,
        "args": {},
        "request_id": "req_test",
    }
    values.update(overrides)
    return await dispatcher.dispatch(**values)


# ----------------------------------------------------------------- registry ---


class TestRegistry:
    async def test_register_resolve_drop_and_duplicate(self) -> None:
        bus = EventBus()
        await bus.start()
        registry = ViewActionRegistry(bus)
        await registry.start()
        try:
            assert registry.register(PLUGIN_ID, "run", lambda _args: 1) == "demo.run"
            assert registry.resolve(PLUGIN_ID, "run") is not None
            assert registry.names(PLUGIN_ID) == ("run",)
            with pytest.raises(ViewActionError, match="already registered"):
                registry.register(PLUGIN_ID, "run", lambda _args: 2)
            registry.drop_plugin(PLUGIN_ID)
            assert registry.resolve(PLUGIN_ID, "run") is None
            assert registry.unregister(PLUGIN_ID, "run") is False  # idempotent
        finally:
            await registry.stop()
            await bus.stop()

    async def test_invalid_name_source_and_non_callable_are_refused(self) -> None:
        registry = ViewActionRegistry(EventBus())
        with pytest.raises(ViewActionError, match="Invalid action name"):
            registry.register(PLUGIN_ID, "not a name", lambda _args: 1)
        with pytest.raises(ViewActionError, match="Unknown action source"):
            registry.register(PLUGIN_ID, "run", lambda _args: 1, source="elsewhere")
        with pytest.raises(ViewActionError, match="callable"):
            registry.register(PLUGIN_ID, "run", 42)  # type: ignore[arg-type]

    async def test_lifecycle_removes_handlers_outside_serving_states(self) -> None:
        bus = EventBus()
        await bus.start()
        registry = ViewActionRegistry(bus)
        await registry.start()
        try:
            registry.register(PLUGIN_ID, "run", lambda _args: 1)
            bus.publish(
                "plugin.demo.state.changed",
                {"plugin_id": PLUGIN_ID, "old_state": "active", "new_state": "stopped"},
                producer=bus.create_producer("test"),
            )
            await asyncio.sleep(0.05)
            assert registry.resolve(PLUGIN_ID, "run") is None
        finally:
            await registry.stop()
            await bus.stop()

    async def test_stale_state_event_keeps_the_current_activation_handlers(self) -> None:
        """Arch. 06 §7 restart reconcile vs. arch. 03 §5 async delivery.

        A ghost-stop's ``installed`` state change can be delivered *after* the
        auto re-activation already registered its fresh handlers: the drop is
        honoured only when the authoritative current state is non-serving.
        """
        bus = EventBus()
        await bus.start()
        registry = ViewActionRegistry(bus, plugin_state=lambda _pid: "starting")
        await registry.start()
        try:
            registry.register(PLUGIN_ID, "run", lambda _args: 1)
            bus.publish(
                "plugin.demo.state.changed",
                {"plugin_id": PLUGIN_ID, "old_state": "active", "new_state": "installed"},
                producer=bus.create_producer("test"),
            )
            await asyncio.sleep(0.05)
            assert registry.resolve(PLUGIN_ID, "run") is not None
        finally:
            await registry.stop()
            await bus.stop()

    async def test_state_event_drops_handlers_when_the_current_state_agrees(self) -> None:
        bus = EventBus()
        await bus.start()
        registry = ViewActionRegistry(bus, plugin_state=lambda _pid: "disabled")
        await registry.start()
        try:
            registry.register(PLUGIN_ID, "run", lambda _args: 1)
            bus.publish(
                "plugin.demo.state.changed",
                {"plugin_id": PLUGIN_ID, "old_state": "active", "new_state": "disabled"},
                producer=bus.create_producer("test"),
            )
            await asyncio.sleep(0.05)
            assert registry.resolve(PLUGIN_ID, "run") is None
        finally:
            await registry.stop()
            await bus.stop()

    async def test_concurrent_registrations_keep_one_handler(self) -> None:
        registry = ViewActionRegistry(EventBus())
        outcomes: list[str] = []

        def _attempt() -> None:
            try:
                registry.register(PLUGIN_ID, "run", lambda _args: 1)
                outcomes.append("ok")
            except ViewActionError:
                outcomes.append("refused")

        threads = [threading.Thread(target=_attempt) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert outcomes.count("ok") == 1
        assert outcomes.count("refused") == 7


# ----------------------------------------------------------------- SDK proxy ---


class _FakeUiProvider:
    def __init__(self) -> None:
        self.actions: dict[str, Any] = {}
        self.unregistered: list[str] = []
        self.published: list[tuple[str, str, dict[str, Any]]] = []

    def publish_view(
        self, plugin_id: str, view_id: str, descriptor: dict[str, Any]
    ) -> dict[str, Any]:
        self.published.append((plugin_id, view_id, dict(descriptor)))
        return {"view_id": f"{plugin_id}.{view_id}", "revision": len(self.published)}

    def register_action(
        self, plugin_id: str, name: str, handler: Any, *, source: str = "in-process"
    ) -> str:
        _ = (plugin_id, source)
        if name in self.actions:
            raise UiRegistrationError(f"already registered {name}")
        self.actions[name] = handler
        return f"{PLUGIN_ID}.{name}"

    def unregister_action(self, plugin_id: str, name: str) -> None:
        _ = plugin_id
        self.actions.pop(name, None)
        self.unregistered.append(name)


def _state() -> ContextState:
    return ContextState(
        Identity(plugin_id=PLUGIN_ID, plugin_version="1.0.0", instance_id="i", sdk_version="1")
    )


class TestSdkUiAccess:
    async def test_register_during_initialize_records_a_reversible_undo(self) -> None:
        state = _state()
        provider = _FakeUiProvider()
        recorded: list[tuple[str, Any]] = []
        ui = UiAccess(state, provider, lambda key, undo: recorded.append((key, undo)))
        assert ui.register_action("run", lambda args: args) == "demo.run"
        assert len(recorded) == 1 and recorded[0][0] == "ui.action.run"
        recorded[0][1]()
        assert provider.unregistered == ["run"]

    async def test_late_registration_is_refused(self) -> None:
        state = _state()
        state.end_initialize()
        ui = UiAccess(state, _FakeUiProvider())
        with pytest.raises(UiRegistrationError, match="Initialize"):
            ui.register_action("run", lambda args: args)

    async def test_invalid_name_and_handler_are_canonical_validation_errors(self) -> None:
        ui = UiAccess(_state(), _FakeUiProvider())
        with pytest.raises(ValidationFailed, match="Invalid action name"):
            ui.register_action("bad name", lambda args: args)
        with pytest.raises(ValidationFailed, match="callable"):
            ui.register_action("run", 42)  # type: ignore[arg-type]

    async def test_unwired_provider_is_capability_unavailable(self) -> None:
        ui = UiAccess(_state(), None)
        with pytest.raises(CapabilityUnavailable):
            ui.register_action("run", lambda args: args)


# ---------------------------------------------------------- publish_view ---


def _view_descriptor() -> dict[str, Any]:
    return {
        "format": "orbit.view/1",
        "locale": "en",
        "state": {},
        "root": {"id": "panel", "type": "Panel", "variant": "standard", "children": []},
    }


class TestSdkPublishView:
    """15-07: ``ctx.ui.publish_view`` validates the plugin half."""

    async def test_publishes_during_initialize_and_active(self) -> None:
        state = _state()
        provider = _FakeUiProvider()
        ui = UiAccess(state, provider)
        assert ui.publish_view("main", _view_descriptor()) == {
            "view_id": "demo.main",
            "revision": 1,
        }
        state.end_initialize()  # Active lifetime: still available
        assert ui.publish_view("main", _view_descriptor()) == {
            "view_id": "demo.main",
            "revision": 2,
        }
        assert provider.published[0][:2] == ("demo", "main")

    async def test_revision_is_a_core_field(self) -> None:
        descriptor = _view_descriptor()
        descriptor["revision"] = 3
        ui = UiAccess(_state(), _FakeUiProvider())
        with pytest.raises(ValidationFailed, match="revision"):
            ui.publish_view("main", descriptor)

    async def test_format_is_required_and_supported(self) -> None:
        descriptor = _view_descriptor()
        descriptor["format"] = "orbit.view/99"
        ui = UiAccess(_state(), _FakeUiProvider())
        with pytest.raises(ValidationFailed, match="format"):
            ui.publish_view("main", descriptor)
        without = _view_descriptor()
        del without["format"]
        with pytest.raises(ValidationFailed, match="format"):
            ui.publish_view("main", without)

    async def test_oversized_descriptor_is_refused_before_the_provider(self) -> None:
        from orbit.sdk.ui import VIEW_DESCRIPTOR_MAX_BYTES

        provider = _FakeUiProvider()
        ui = UiAccess(_state(), provider)
        descriptor = _view_descriptor()
        descriptor["state"] = {"huge": "x" * (VIEW_DESCRIPTOR_MAX_BYTES + 1)}
        with pytest.raises(ValidationFailed, match="bound"):
            ui.publish_view("main", descriptor)
        assert provider.published == []

    async def test_qualified_view_id_is_refused(self) -> None:
        ui = UiAccess(_state(), _FakeUiProvider())
        with pytest.raises(ValidationFailed, match="qualified"):
            ui.publish_view("demo.main", _view_descriptor())

    async def test_stopped_and_invalidated_contexts_are_unloaded(self) -> None:
        from orbit.sdk.errors import PluginUnloadedError

        stopped = _state()
        ui = UiAccess(stopped, _FakeUiProvider())
        stopped.stopped = True
        with pytest.raises(PluginUnloadedError):
            ui.publish_view("main", _view_descriptor())
        invalidated = _state()
        ui = UiAccess(invalidated, _FakeUiProvider())
        invalidated.invalidate()
        with pytest.raises(PluginUnloadedError):
            ui.publish_view("main", _view_descriptor())

    async def test_unwired_provider_is_capability_unavailable(self) -> None:
        ui = UiAccess(_state(), None)
        with pytest.raises(CapabilityUnavailable):
            ui.publish_view("main", _view_descriptor())


# ------------------------------------------------------------ IPC bridge ---


class _FakeConnection:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def request(self, method: str, params: dict[str, Any], timeout_ms: int) -> dict[str, Any]:
        _ = timeout_ms
        self.calls.append((method, params))
        return {"result": {"echo": params["arguments"]["args"].get("value")}}


class TestIpcBridgeRegistration:
    async def test_action_registration_stores_a_remote_stub(self) -> None:
        """15-06: the Core registry gets a stub; the handler stays remote."""
        from orbit.core.runtime.ipc_bridge import HostAgentBridge
        from orbit.core.sdkhost.providers import SdkUiProvider
        from orbit.sdk._host import SdkProviders

        registry = ViewActionRegistry(EventBus())
        connection = _FakeConnection()
        bridge = HostAgentBridge(
            connection,  # type: ignore[arg-type]
            plugin_id=PLUGIN_ID,
            providers=SdkProviders(ui=SdkUiProvider(_FakeUiBridge(), view_actions=registry)),
            event_bus=EventBus(),
            registration_observer=lambda params: None,
        )
        confirmed = bridge._register(
            "registry/registerAction",
            {
                "registration_id": "action:run",
                "kind": "action",
                "descriptor": {"name": "run"},
            },
        )
        assert confirmed == {"id": "demo.run"}
        registered = registry.resolve(PLUGIN_ID, "run")
        assert registered is not None and registered.source == "subprocess"
        assert registered.handler({"value": 5}) == {"echo": 5}
        assert connection.calls[0][0] == "invoke/call"
        assert connection.calls[0][1]["capability"] == "action:run"
        assert connection.calls[0][1]["arguments"]["args"] == {"value": 5}

        bridge._unregister({"registration_id": "action:run", "kind": "action"})
        assert registry.resolve(PLUGIN_ID, "run") is None

    async def test_view_publication_crosses_ipc_and_is_served(self) -> None:
        """15-07: the satellite publishes through the Core registry."""
        from orbit.core.runtime.ipc_bridge import HostAgentBridge
        from orbit.core.sdkhost.providers import SdkUiProvider
        from orbit.core.ui.descriptors import ViewDescriptorRegistry
        from orbit.sdk._host import SdkProviders

        bus = EventBus()
        await bus.start()
        descriptors = ViewDescriptorRegistry(bus, ui_bridge=_FakeUiBridge())
        await descriptors.start()
        try:
            bridge = HostAgentBridge(
                _FakeConnection(),  # type: ignore[arg-type]
                plugin_id=PLUGIN_ID,
                providers=SdkProviders(
                    ui=SdkUiProvider(_FakeUiBridge(), descriptor_registry=descriptors)
                ),
                event_bus=bus,
                registration_observer=lambda params: None,
            )
            answer = bridge._ui_publish_view(
                {
                    "view_id": "main",
                    "descriptor": {
                        "format": "orbit.view/1",
                        "locale": "en",
                        "state": {},
                        "root": {
                            "id": "main-panel",
                            "type": "Panel",
                            "variant": "standard",
                            "children": [
                                {
                                    "id": "title",
                                    "type": "Text",
                                    "variant": "title-md",
                                    "text": {"key": "view.main.title"},
                                }
                            ],
                        },
                    },
                }
            )
            assert answer == {"view_id": VIEW_ID, "revision": 1}
            assert descriptors.get(PLUGIN_ID, VIEW_ID)["revision"] == 1
        finally:
            await descriptors.stop()
            await bus.stop()


# ---------------------------------------------------------------- dispatcher ---


class TestInvocationMemory:
    """15-07: the result memory is bounded, expires and is purged at Stop."""

    def test_ttl_expires_a_memorized_answer(self) -> None:
        from orbit.core.ui.view_actions import _InvocationLedger

        now = [0.0]
        ledger = _InvocationLedger(ttl=10.0, clock=lambda: now[0])
        assert ledger.begin("demo:inv", "fp") is None
        ledger.finish("demo:inv", {"payload": "kept"})
        now[0] = 5.0
        assert ledger.begin("demo:inv", "fp") == {"payload": "kept"}
        now[0] = 11.0
        assert ledger.begin("demo:inv", "fp") is None

    def test_byte_bound_evicts_the_oldest_finished_answer(self) -> None:
        from orbit.core.ui.view_actions import _InvocationLedger

        ledger = _InvocationLedger(max_entries=10, max_bytes=200)
        for index in range(4):
            key = f"demo:inv{index}"
            assert ledger.begin(key, "fp") is None
            ledger.finish(key, {"blob": "x" * 80})
        # 4 answers of ~90 bytes exceed 200: only the newest ones remain.
        assert ledger.begin("demo:inv0", "fp") is None
        assert ledger.begin("demo:inv3", "fp") is not None

    def test_purge_plugin_drops_only_its_answers(self) -> None:
        from orbit.core.ui.view_actions import _InvocationLedger

        ledger = _InvocationLedger()
        for plugin in ("demo", "other"):
            key = f"{plugin}:inv"
            ledger.begin(key, "fp")
            ledger.finish(key, {"ok": True})
        assert ledger.purge_plugin("demo") == 1
        assert ledger.begin("demo:inv", "fp") is None
        assert ledger.begin("other:inv", "fp") == {"ok": True}

    def test_registry_drop_purges_the_wired_memory(self) -> None:
        registry = ViewActionRegistry(EventBus())
        purged: list[str] = []
        registry.on_drop_plugin = purged.append
        registry.register(PLUGIN_ID, "run", lambda args: args)
        registry.drop_plugin(PLUGIN_ID)
        assert purged == [PLUGIN_ID]


class TestDispatcher:
    async def test_a_web_view_invokes_its_registered_action_without_descriptor(self) -> None:
        """WEB-002: a web view has no descriptor; the bridge names the action.

        15-11 E2E fix: the dispatcher used to read the descriptor for every
        view, so `action.invoke` from a web view always failed (`view-is-web`).
        """
        calls: list[dict[str, Any]] = []

        def handler(args: dict[str, Any]) -> dict[str, Any]:
            calls.append(args)
            return {"counter": 1}

        dispatcher, _registry, _permissions, journal = _dispatcher(
            handler=handler,
            descriptors=_FakeDescriptors({}),  # never read for a web view
            renderer="web",
        )
        answer = await _invoke(dispatcher, action="run", args={"step": 2})
        assert answer["status"] == "completed"
        assert answer["payload"] == {"counter": 1}
        assert calls == [{"step": 2}]
        assert journal.entries and journal.entries[0]["object"] == "action:demo.run"

    async def test_a_web_view_still_checks_the_view_permission(self) -> None:
        dispatcher, _registry, _permissions, _journal = _dispatcher(
            handler=lambda args: {"ok": True},
            descriptors=_FakeDescriptors({}),
            renderer="web",
            permission="plugin.demo.view",
            allowed=False,
        )
        with pytest.raises(PermissionDeniedError):
            await _invoke(dispatcher, action="run")

    async def test_async_handler_payload_is_returned_and_audited(self) -> None:
        async def handler(args: dict[str, Any]) -> dict[str, Any]:
            return {"echo": args.get("value")}

        audit = _FakeAudit()
        dispatcher, _, _, _ = _dispatcher(handler=handler, audit=audit)
        answer = await _invoke(dispatcher, args={"value": 7})
        assert answer == {
            "invocation_id": INVOCATION_ID,
            "status": "completed",
            "payload": {"echo": 7},
        }
        assert audit.entries and audit.entries[0]["action"] == "action.invoke"
        assert audit.entries[0]["result"] == "completed"
        assert "args" not in audit.entries[0]["details"]

    async def test_sync_handler_runs_off_the_event_loop(self) -> None:
        main_thread = threading.get_ident()
        seen: list[int] = []

        def handler(args: dict[str, Any]) -> str:
            seen.append(threading.get_ident())
            return "done"

        dispatcher, _, _, _ = _dispatcher(handler=handler)
        answer = await _invoke(dispatcher)
        assert answer["status"] == "completed"
        assert seen and seen[0] != main_thread

    async def test_unknown_action_and_unknown_handler_are_not_found(self) -> None:
        dispatcher, _, _, _ = _dispatcher(handler=lambda args: "ok")
        with pytest.raises(NotFoundError):
            await _invoke(dispatcher, action="missing")
        orphan, _, _, _ = _dispatcher(
            handler=lambda args: "ok", descriptors=_FakeDescriptors(_descriptor("ghost"))
        )
        with pytest.raises(NotFoundError, match="No handler"):
            await _invoke(orphan)

    async def test_invalid_uuid_and_oversized_args_are_validation_errors(self) -> None:
        dispatcher, _, _, _ = _dispatcher(handler=lambda args: "ok")
        with pytest.raises(ValidationError, match="UUID v4"):
            await _invoke(dispatcher, invocation_id="not-a-uuid")
        with pytest.raises(ValidationError, match=r"16 keys|exceed"):
            await _invoke(
                dispatcher,
                invocation_id="1f4b9d1e-3a72-4c88-9e10-2b6d5f7a9c03",
                args={"blob": "x" * (16 * 1024 + 1)},
            )

    async def test_view_permission_is_re_evaluated_on_every_call(self) -> None:
        dispatcher, _, permissions, _ = _dispatcher(
            handler=lambda args: "ok", permission="plugin:demo:report"
        )
        await _invoke(dispatcher)
        await _invoke(dispatcher, invocation_id="1f4b9d1e-3a72-4c88-9e10-2b6d5f7a9c03")
        assert permissions.calls == [
            ("user", "plugin:demo:report"),
            ("user", "plugin:demo:report"),
        ]

    async def test_permission_denied_is_audited_and_never_executes(self) -> None:
        runs: list[int] = []

        def handler(args: dict[str, Any]) -> str:
            runs.append(1)
            return "ok"

        audit = _FakeAudit()
        dispatcher, _, _, _ = _dispatcher(
            handler=handler, permission="plugin:demo:report", allowed=False, audit=audit
        )
        with pytest.raises(PermissionDeniedError):
            await _invoke(dispatcher)
        assert runs == []
        assert audit.entries[0]["result"] == "denied"

    async def test_plugin_exception_is_masked_with_request_id(self) -> None:
        def handler(args: dict[str, Any]) -> str:
            raise RuntimeError("boom /secret/path.py")

        dispatcher, _, _, _ = _dispatcher(handler=handler)
        answer = await _invoke(dispatcher)
        assert answer["status"] == "failed"
        assert answer["error"]["code"] == "PLUGIN_ERROR"
        assert answer["error"]["request_id"] == "req_test"
        serialized = json.dumps(answer)
        assert "boom" not in serialized
        assert "/secret/path.py" not in serialized
        assert "RuntimeError" not in serialized

    async def test_timeout_is_typed_and_bounded(self) -> None:
        async def handler(args: dict[str, Any]) -> str:
            await asyncio.sleep(0.3)
            return "late"

        dispatcher, _, _, _ = _dispatcher(handler=handler, timeout=0.02)
        answer = await _invoke(dispatcher)
        assert answer["status"] == "failed"
        assert answer["error"]["code"] == "TIMEOUT"

    async def test_invalid_payload_is_a_masked_plugin_error(self) -> None:
        dispatcher, _, _, _ = _dispatcher(handler=lambda args: {"bad": object()})
        answer = await _invoke(dispatcher)
        assert answer["status"] == "failed"
        assert answer["error"]["code"] == "PLUGIN_ERROR"

    async def test_same_invocation_id_never_runs_twice_and_is_memoized(self) -> None:
        gate = asyncio.Event()
        started = asyncio.Event()
        runs: list[int] = []

        async def handler(args: dict[str, Any]) -> dict[str, Any]:
            runs.append(1)
            started.set()
            await gate.wait()
            return {"run": len(runs)}

        dispatcher, _, _, _ = _dispatcher(handler=handler, timeout=5.0)
        first = asyncio.create_task(_invoke(dispatcher))
        await started.wait()
        with pytest.raises(ViewActionError, match="already running"):
            await _invoke(dispatcher)
        gate.set()
        answer = await first
        assert answer["status"] == "completed"
        replay = await _invoke(dispatcher)
        assert replay == answer
        assert len(runs) == 1

    async def test_one_concurrent_action_per_view(self) -> None:
        gate = asyncio.Event()
        started = asyncio.Event()

        async def handler(args: dict[str, Any]) -> str:
            started.set()
            await gate.wait()
            return "ok"

        dispatcher, _, _, _ = _dispatcher(handler=handler, timeout=5.0)
        first = asyncio.create_task(_invoke(dispatcher))
        await started.wait()
        with pytest.raises(ViewActionError, match="already running"):
            await _invoke(dispatcher, invocation_id="1f4b9d1e-3a72-4c88-9e10-2b6d5f7a9c03")
        gate.set()
        await first
