"""Unit tests of the SDK capability exposure (prompt 05-01 task 5,
arch. 07 §3.7, arch. 11 §2, PERM-004).

The proxy is validated on its own contract: registration window, PERM-004
(no declared provider), reversibility recording, destroyed context.
"""

from __future__ import annotations

from typing import Any

import pytest

from orbit.sdk._host import CapabilitiesProvider
from orbit.sdk._state import ContextState, Identity
from orbit.sdk.capabilities import CapabilityAccess, CapabilityDefinition
from orbit.sdk.errors import (
    CapabilityExposeError,
    PluginUnloadedError,
)

SDK_VERSION_TEST = "1.1.0"


class FakeCapabilitiesProvider(CapabilitiesProvider):
    def __init__(self) -> None:
        self.exposed: dict[str, Any] = {}
        self.withdrawn: list[str] = []

    def expose_capability(
        self,
        *,
        plugin_id: str,
        plugin_version: str,
        definition: CapabilityDefinition,
        handler: Any,
    ) -> str:
        ref = f"{definition.kind}:{plugin_id}:{definition.name}@{definition.version.split('.')[0]}"
        if ref in self.exposed:
            msg = f"Registration {ref!r} is already registered (double registration)"
            raise RuntimeError(msg)
        self.exposed[ref] = (plugin_id, definition, handler)
        return ref

    def withdraw_capability(self, plugin_id: str, ref: str) -> None:
        self.withdrawn.append((plugin_id, ref))
        self.exposed.pop(ref, None)


def _definition(**overrides: Any) -> CapabilityDefinition:
    params: dict[str, Any] = {
        "kind": "generic",
        "name": "pr-feed",
        "version": "2.0.0",
        "description": "Paged pull-request feed.",
    }
    params.update(overrides)
    return CapabilityDefinition(**params)


def _access(
    *,
    provider: FakeCapabilitiesProvider | None = None,
    recorder: Any = None,
    initializing: bool = True,
    invalidated: bool = False,
) -> tuple[CapabilityAccess, FakeCapabilitiesProvider, ContextState]:
    state = ContextState(
        Identity(
            plugin_id="ci-monitor",
            plugin_version="1.0.0",
            instance_id="inst-1",
            sdk_version=SDK_VERSION_TEST,
        )
    )
    state.initializing = initializing
    state.invalidated = invalidated
    provider = provider if provider is not None else FakeCapabilitiesProvider()
    return CapabilityAccess(state, provider, recorder), provider, state


def _handler(payload: Any) -> dict[str, Any]:
    return {"echo": payload}


class TestExpose:
    def test_expose_returns_the_canonical_ref_built_from_the_verified_identity(self) -> None:
        access, provider, _state = _access()
        ref = access.expose(_definition(), _handler)
        assert ref == "generic:ci-monitor:pr-feed@2"
        registered_plugin_id, _registered_def, handler = provider.exposed[ref]
        assert registered_plugin_id == "ci-monitor"  # PERM-004: Core-stamped
        assert handler is _handler

    def test_expose_outside_initialize_is_rejected(self) -> None:
        access, provider, _state = _access(initializing=False)
        with pytest.raises(CapabilityExposeError, match="Initialize"):
            access.expose(_definition(), _handler)
        assert provider.exposed == {}

    def test_double_registration_of_the_same_ref_is_rejected(self) -> None:
        access, _provider, _state = _access()
        access.expose(_definition(), _handler)
        with pytest.raises(RuntimeError, match="double registration"):
            access.expose(_definition(), _handler)

    def test_declared_provider_is_rejected_perm_004(self) -> None:
        access, _provider, _state = _access()
        with pytest.raises(CapabilityExposeError, match="PERM-004"):
            _definition(provider="other-plugin")
        assert access.expose(_definition(), _handler) == "generic:ci-monitor:pr-feed@2"

    def test_malformed_definition_is_rejected(self) -> None:
        _access()
        with pytest.raises(CapabilityExposeError, match="kind"):
            _definition(kind="event")  # manifest-level grant object
        with pytest.raises(CapabilityExposeError):
            _definition(name="")

    def test_registration_is_recorded_as_reversible(self) -> None:
        recorded: dict[str, Any] = {}

        def recorder(key: str, undo: Any) -> None:
            recorded[key] = undo

        access, provider, _state = _access(recorder=recorder)
        ref = access.expose(_definition(), _handler)
        assert list(recorded) == ["pr-feed"]  # ledger key: the capability name
        recorded["pr-feed"]()
        assert provider.withdrawn == [("ci-monitor", ref)]

    def test_registration_failure_is_atomic(self) -> None:
        def recorder(key: str, undo: Any) -> None:
            msg = "ledger refused"
            raise RuntimeError(msg)

        access, provider, _state = _access(recorder=recorder)
        with pytest.raises(RuntimeError, match="ledger refused"):
            access.expose(_definition(), _handler)
        # The capability is withdrawn: the registry stays consistent with
        # the (refused) ledger entry.
        assert provider.exposed == {}
        assert provider.withdrawn == [("ci-monitor", "generic:ci-monitor:pr-feed@2")]

    def test_expose_after_destroy_fails(self) -> None:
        access, _provider, _state = _access(invalidated=True)
        with pytest.raises(PluginUnloadedError):
            access.expose(_definition(), _handler)

    def test_unwired_provider_raises_capability_unavailable(self) -> None:
        state = ContextState(
            Identity(
                plugin_id="ci-monitor",
                plugin_version="1.0.0",
                instance_id="inst-1",
                sdk_version=SDK_VERSION_TEST,
            )
        )
        access = CapabilityAccess(state, None)
        with pytest.raises(Exception, match="not wired"):
            access.expose(_definition(), _handler)
