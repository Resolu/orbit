"""Unit tests of the SDK tool surface (prompt 06-01 task 4, arch. 07
§3.5, arch. 14 §2/§4).

The proxy is validated on its own contract: registration window, PERM-004
(no declared provider), TOOL-001 (mandatory input schema), TOOL-002
(dangerous ⇒ audited), reversibility recording, destroyed context and the
unwired deployment.
"""

from __future__ import annotations

from typing import Any

import pytest

from orbit.sdk._host import ToolsProvider
from orbit.sdk._state import ContextState, Identity
from orbit.sdk.capabilities import AuthorizationState
from orbit.sdk.errors import (
    CapabilityExposeError,
    CapabilityUnavailable,
    PluginUnloadedError,
)
from orbit.sdk.tools import ToolAccess, ToolDefinition, ToolDescription, ToolResult

SDK_VERSION_TEST = "1.3.0"

_REF = "tool:provider-a:github.list-prs@1"


class FakeToolsProvider(ToolsProvider):
    def __init__(self) -> None:
        self.registered: dict[str, Any] = {}
        self.withdrawn: list[tuple[str, str]] = []
        self.invoked: list[tuple[str, str, dict[str, Any], float | None]] = []
        self.discovered: list[tuple[str, str]] = []
        self.consulted: list[tuple[str, str]] = []

    def register_tool(
        self,
        *,
        plugin_id: str,
        plugin_version: str,
        definition: Any,
        handler: Any,
    ) -> str:
        ref = f"tool:{plugin_id}:{definition.name}@{definition.version.split('.')[0]}"
        if ref in self.registered:
            msg = f"Tool {ref!r} is already registered (double registration)"
            raise CapabilityExposeError(msg)
        self.registered[ref] = (plugin_id, definition, handler)
        return ref

    def withdraw_tool(self, plugin_id: str, ref: str) -> None:
        self.withdrawn.append((plugin_id, ref))
        self.registered.pop(ref, None)

    def discover_tools(self, *, plugin_id: str, pattern: str = "*") -> list[dict[str, Any]]:
        self.discovered.append((plugin_id, pattern))
        return [
            {
                "ref": _REF,
                "provider": "provider-a",
                "name": "github.list-prs",
                "major": 1,
                "version": "1.4.2",
                "description": "Lists the pull requests.",
                "input_schema": {"type": "object"},
                "output_schema": {},
                "idempotent": True,
                "risk": "effectful",
                "audited": False,
                "timeout_default": 10.0,
                "status": "available",
                "authorization_state": AuthorizationState.NOT_AUTHORIZED.value,
            }
        ]

    def invoke_tool(
        self,
        *,
        plugin_id: str,
        ref: str,
        args: Any,
        timeout: float | None = None,
    ) -> Any:
        self.invoked.append((plugin_id, ref, dict(args), timeout))
        return {"echo": dict(args)}

    def is_tool_authorized(self, *, plugin_id: str, tool: str) -> bool:
        self.consulted.append((plugin_id, tool))
        return False


def _definition(**overrides: Any) -> ToolDefinition:
    params: dict[str, Any] = {
        "name": "github.list-prs",
        "version": "1.4.2",
        "description": "Lists the pull requests of the configured repositories.",
        "input_schema": {"type": "object", "required": ["repository"]},
        "output_schema": {"type": "object"},
        "idempotent": True,
        "risk": "effectful",
    }
    params.update(overrides)
    return ToolDefinition(**params)


def _access(
    *,
    provider: FakeToolsProvider | None = None,
    recorder: Any = None,
    initializing: bool = True,
    invalidated: bool = False,
) -> tuple[ToolAccess, FakeToolsProvider, ContextState]:
    state = ContextState(
        Identity(
            plugin_id="provider-a",
            plugin_version="1.0.0",
            instance_id="inst-1",
            sdk_version=SDK_VERSION_TEST,
        )
    )
    state.initializing = initializing
    state.invalidated = invalidated
    provider = provider if provider is not None else FakeToolsProvider()
    return ToolAccess(state, provider, recorder), provider, state


def _handler(args: Any) -> dict[str, Any]:
    return {"received": dict(args)}


class TestDefinition:
    def test_a_definition_without_input_schema_is_refused_tool_001(self) -> None:
        with pytest.raises(CapabilityExposeError, match="TOOL-001"):
            _definition(input_schema=None)

    def test_a_declared_provider_is_refused_perm_004(self) -> None:
        with pytest.raises(CapabilityExposeError, match="PERM-004"):
            _definition(provider="other-plugin")

    def test_an_unknown_risk_is_refused(self) -> None:
        with pytest.raises(CapabilityExposeError, match="risk"):
            _definition(risk="critical")

    def test_a_non_positive_timeout_default_is_refused(self) -> None:
        with pytest.raises(CapabilityExposeError, match="timeout_default"):
            _definition(timeout_default=0.0)

    def test_a_dangerous_tool_is_always_audited_tool_002(self) -> None:
        """The plugin-side half of TOOL-002: a provider cannot opt out of
        the audit of a dangerous tool (the Core forces it again)."""
        definition = _definition(risk="dangerous", audited=False)
        assert definition.audited is True

    def test_a_non_dangerous_tool_keeps_its_declared_audit_flag(self) -> None:
        assert _definition(risk="safe", audited=False).audited is False
        assert _definition(risk="effectful", audited=True).audited is True


class TestRegister:
    def test_register_returns_the_canonical_ref_built_from_the_verified_identity(
        self,
    ) -> None:
        access, provider, _state = _access()
        ref = access.register(_definition(), _handler)
        assert ref == _REF
        registered_plugin_id, definition, handler = provider.registered[ref]
        assert registered_plugin_id == "provider-a"  # PERM-004: Core-stamped
        assert definition.name == "github.list-prs"
        assert handler is _handler

    def test_register_outside_initialize_is_rejected(self) -> None:
        access, provider, _state = _access(initializing=False)
        with pytest.raises(CapabilityExposeError, match="Initialize"):
            access.register(_definition(), _handler)
        assert provider.registered == {}

    def test_register_after_destroy_is_rejected_sdk_002(self) -> None:
        access, provider, _state = _access()
        provider.register_tool(
            plugin_id="provider-a",
            plugin_version="1.0.0",
            definition=_definition(),
            handler=_handler,
        )
        _state.invalidate()
        with pytest.raises(PluginUnloadedError):
            access.register(_definition(), _handler)

    def test_double_registration_of_the_same_ref_is_rejected(self) -> None:
        access, _provider, _state = _access()
        access.register(_definition(), _handler)
        with pytest.raises(CapabilityExposeError, match="double registration"):
            access.register(_definition(), _handler)

    def test_register_records_a_reversible_registration(self) -> None:
        access, provider, _state = _access()
        recorded: list[tuple[str, Any]] = []

        def _record(key: str, undo: Any) -> None:
            recorded.append((key, undo))

        access_with_recorder, provider2, _ = _access(provider=provider, recorder=_record)
        access = access_with_recorder
        ref = access.register(_definition(), _handler)
        assert recorded[0][0] == "github.list-prs"
        recorded[0][1]()  # the LC-006 undo withdraws the tool
        assert provider2.withdrawn == [("provider-a", ref)]
        assert ref not in provider2.registered

    def test_a_recorder_failure_compensates_the_registration(self) -> None:
        def _refusing_record(key: str, undo: Any) -> None:
            raise RuntimeError("ledger closed")

        access, provider, _state = _access(recorder=_refusing_record)
        with pytest.raises(RuntimeError, match="ledger closed"):
            access.register(_definition(), _handler)
        # Atomic: the tool was withdrawn when the undo could not be recorded.
        assert provider.registered == {}
        assert provider.withdrawn == [("provider-a", _REF)]

    def test_register_without_a_provider_is_capability_unavailable(self) -> None:
        access, _provider, _state = _access()
        access._provider = None  # type: ignore[assignment]
        with pytest.raises(CapabilityUnavailable, match="not wired"):
            access.register(_definition(), _handler)


class TestDiscover:
    def test_discover_passes_the_verified_identity_and_maps_the_rows(self) -> None:
        access, provider, _state = _access()
        descriptions = access.discover(pattern="github.*")
        assert provider.discovered == [("provider-a", "github.*")]
        assert len(descriptions) == 1
        row = descriptions[0]
        assert isinstance(row, ToolDescription)
        assert row.ref == _REF
        assert row.risk == "effectful"
        assert row.status == "available"
        assert row.authorization_state is AuthorizationState.NOT_AUTHORIZED

    def test_discover_after_destroy_is_rejected_sdk_002(self) -> None:
        access, _provider, state = _access()
        state.invalidate()
        with pytest.raises(PluginUnloadedError):
            access.discover()

    def test_discover_without_a_provider_is_capability_unavailable(self) -> None:
        access, _provider, _state = _access()
        access._provider = None  # type: ignore[assignment]
        with pytest.raises(CapabilityUnavailable, match="not wired"):
            access.discover()


class TestInvoke:
    def test_invoke_passes_identity_args_and_timeout_to_the_provider(self) -> None:
        access, provider, _state = _access()
        result = access.invoke(_REF, {"repository": "orbit"}, timeout=7.5)
        assert result == {"echo": {"repository": "orbit"}}
        assert provider.invoked == [("provider-a", _REF, {"repository": "orbit"}, 7.5)]

    def test_invoke_without_an_explicit_timeout_passes_none(self) -> None:
        access, provider, _state = _access()
        access.invoke(_REF, {})
        assert provider.invoked[0][3] is None

    def test_invoke_after_destroy_is_rejected_sdk_002(self) -> None:
        access, _provider, state = _access()
        state.invalidate()
        with pytest.raises(PluginUnloadedError):
            access.invoke(_REF, {})

    def test_invoke_without_a_provider_is_capability_unavailable(self) -> None:
        access, _provider, _state = _access()
        access._provider = None  # type: ignore[assignment]
        with pytest.raises(CapabilityUnavailable, match="not wired"):
            access.invoke(_REF, {})

    async def test_invoke_async_off_the_loop(self) -> None:
        access, provider, _state = _access()
        result = await access.invoke_async(_REF, {"repository": "orbit"})
        assert result == {"echo": {"repository": "orbit"}}
        assert provider.invoked == [("provider-a", _REF, {"repository": "orbit"}, None)]


class TestIsAuthorized:
    def test_is_authorized_is_a_fresh_point_in_time_consultation(self) -> None:
        access, provider, _state = _access()
        assert access.is_authorized(_REF) is False
        assert provider.consulted == [("provider-a", _REF)]

    def test_is_authorized_after_destroy_is_rejected_sdk_002(self) -> None:
        access, _provider, state = _access()
        state.invalidate()
        with pytest.raises(PluginUnloadedError):
            access.is_authorized(_REF)

    def test_is_authorized_without_a_provider_is_capability_unavailable(self) -> None:
        access, _provider, _state = _access()
        access._provider = None  # type: ignore[assignment]
        with pytest.raises(CapabilityUnavailable, match="not wired"):
            access.is_authorized(_REF)


class TestToolResult:
    def test_a_handler_may_wrap_its_result(self) -> None:
        assert ToolResult(data={"prs": []}).data == {"prs": []}
        assert ToolResult().data is None
