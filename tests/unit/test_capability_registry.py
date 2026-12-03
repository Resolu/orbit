"""Unit tests of the CapabilityRegistry (prompt 05-01 task 2, arch. 11 §1/§6).

The registry is the **truth of what is exposed**: it describes, it never
judges (the evaluation belongs to the 05-02 PermissionManager). It is
decoupled from the AuthorizationRegistry (DEC-V13) and depends on the
storage layer only (CORE-003).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from conftest import LIFECYCLE_TEST_TIMEOUTS  # noqa: F401  (fixture side effects)
from orbit.core.permissions.capabilities import (
    CapabilityDefinition,
    CapabilityRegistry,
    CapabilityStatus,
)
from orbit.core.permissions.errors import (
    CapabilityNotFoundError,
    CapabilityUnavailableError,
    DuplicateCapabilityError,
)
from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.storage.manager import StorageManager

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def storage(tmp_path: Path) -> StorageManager:
    manager = StorageManager(tmp_path / "home")
    await manager.start()
    yield manager
    await manager.stop()


@pytest.fixture
def registry(storage: StorageManager) -> CapabilityRegistry:
    return CapabilityRegistry(storage)


def _definition(
    name: str = "pr-feed", kind: str = "generic", major: int = 2
) -> CapabilityDefinition:
    return CapabilityDefinition(
        kind=kind,
        name=name,
        version=f"{major}.0.0",
        description="Paged pull-request feed.",
        input_schema={"type": "object"},
        output_schema={"type": "object"},
        idempotent=True,
    )


class TestRegisterAndList:
    async def test_register_then_get_returns_the_full_record(
        self, registry: CapabilityRegistry
    ) -> None:
        record = registry.register(provider_id="github-connector", definition=_definition())
        assert record.ref == parse_capability_ref("generic:github-connector:pr-feed@2")
        assert record.status is CapabilityStatus.AVAILABLE
        fetched = registry.get(record.ref)
        assert fetched == record
        assert fetched.description == "Paged pull-request feed."
        assert fetched.input_schema == {"type": "object"}
        assert fetched.idempotent is True
        assert fetched.registered_at  # TIME-001 timestamp

    async def test_list_filters_by_kind_and_provider(self, registry: CapabilityRegistry) -> None:
        registry.register(provider_id="github-connector", definition=_definition())
        registry.register(provider_id="github-connector", definition=_definition("pulls", "api", 1))
        registry.register(provider_id="other", definition=_definition("feed", "generic", 1))
        assert len(registry.list()) == 3
        assert [record.ref.name for record in registry.list(kind="api")] == ["pulls"]
        assert len(registry.list(provider="github-connector")) == 2
        assert registry.list(provider="absent") == []

    async def test_duplicate_registration_of_the_same_ref_is_refused(
        self, registry: CapabilityRegistry
    ) -> None:
        registry.register(provider_id="github-connector", definition=_definition())
        with pytest.raises(DuplicateCapabilityError):
            registry.register(provider_id="github-connector", definition=_definition())

    async def test_major_is_part_of_the_identity_compat_003(
        self, registry: CapabilityRegistry
    ) -> None:
        """``@1`` and ``@2`` of the same capability coexist (arch. 18 §2.2)."""
        registry.register(provider_id="github-connector", definition=_definition(major=1))
        registry.register(provider_id="github-connector", definition=_definition(major=2))
        assert len(registry.list()) == 2

    async def test_definitions_with_a_provider_id_are_refused(
        self, registry: CapabilityRegistry
    ) -> None:
        """PERM-004: the provider is the **verified** identity handed by the
        Core — a definition may never declare (or forge) it."""
        with pytest.raises(ValueError, match="PERM-004"):
            CapabilityDefinition(
                kind="generic",
                name="pr-feed",
                version="2.0.0",
                provider="some-other-plugin",
            )


class TestWithdrawAndAvailability:
    async def test_withdraw_removes_the_capability(self, registry: CapabilityRegistry) -> None:
        record = registry.register(provider_id="github-connector", definition=_definition())
        registry.withdraw(record.ref)
        with pytest.raises(CapabilityNotFoundError):
            registry.get(record.ref)

    async def test_withdraw_is_idempotent(self, registry: CapabilityRegistry) -> None:
        record = registry.register(provider_id="github-connector", definition=_definition())
        registry.withdraw(record.ref)
        registry.withdraw(record.ref)  # compensation runs undos once, robustly

    async def test_ensure_invokable_raises_typed_caller_errors(
        self, registry: CapabilityRegistry
    ) -> None:
        ref = parse_capability_ref("generic:github-connector:pr-feed@2")
        with pytest.raises(CapabilityNotFoundError):
            registry.ensure_invokable(ref)
        registry.register(provider_id="github-connector", definition=_definition())
        registry.set_status(ref, CapabilityStatus.PAUSED)
        with pytest.raises(CapabilityUnavailableError):
            registry.ensure_invokable(ref)
        registry.set_status(ref, CapabilityStatus.AVAILABLE)
        assert registry.ensure_invokable(ref).status is CapabilityStatus.AVAILABLE
        registry.set_status(ref, CapabilityStatus.STOPPING)
        with pytest.raises(CapabilityUnavailableError):
            registry.ensure_invokable(ref)

    async def test_pause_keeps_the_record_but_blocks_invocation(
        self, registry: CapabilityRegistry
    ) -> None:
        """Arch. 11 §6: Pause → disponible mais indisponible pour invocation."""
        record = registry.register(provider_id="github-connector", definition=_definition())
        registry.set_status(record.ref, CapabilityStatus.PAUSED)
        fetched = registry.get(record.ref)
        assert fetched.status is CapabilityStatus.PAUSED  # still listed...
        with pytest.raises(CapabilityUnavailableError):
            registry.ensure_invokable(record.ref)  # ...but not invokable


class TestPersistenceAndReconciliation:
    async def test_active_set_survives_a_storage_roundtrip(self, storage: StorageManager) -> None:
        first = CapabilityRegistry(storage)
        record = first.register(provider_id="github-connector", definition=_definition())
        second = CapabilityRegistry(storage)
        assert second.get(record.ref) == record

    async def test_start_clears_residual_rows_after_a_crash(self, storage: StorageManager) -> None:
        """Nothing is active at Core start (arch. 06 §1.2): the table is
        reconciled to the empty active set (arch. 11 §1: rebuilt at each
        activation)."""
        first = CapabilityRegistry(storage)
        first.register(provider_id="github-connector", definition=_definition())
        second = CapabilityRegistry(storage)
        await second.start()
        assert second.list() == []
