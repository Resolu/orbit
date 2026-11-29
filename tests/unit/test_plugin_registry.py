"""Unit tests for the PluginRegistry (prompt 02-02).

Scenarios: registration `Installed` / `InstalledInvalid` with a structured
02-01 cause, re-validation update (InstalledInvalid → Installed), queries
through `PluginSummary`, identifier unicity (MANIFEST-002), the
LifecycleManager-reserved state mutation bound (CORE-002/LC-002), the
failure-cause persistence and the uninstall removal.

The tests run on a real ``orbit.db`` (migrations applied) inside a temporary
Orbit home; the registry only ever touches the storage layer (CORE-003).
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from typing import Any

import pytest

from orbit.core.manifest.validation import InstalledInvalidCause
from orbit.core.plugins.registry.registry import (
    LIFECYCLE_AUTHORITY,
    LifecycleManagerAuthority,
    PluginErrorCause,
    PluginIdConflictError,
    PluginNotFoundError,
    PluginRegistry,
    PluginRegistryError,
    PluginStateMutationError,
)
from orbit.core.plugins.registry.states import PluginState
from orbit.core.storage.manager import StorageManager

pytestmark = pytest.mark.unit

# The LifecycleManager arrives in prompt 02-04; the unit tests legitimately
# use the reserved authority instance to exercise the mutation API.
_AUTHORITY: Any = LIFECYCLE_AUTHORITY


@pytest.fixture
async def registry(tmp_path: Any) -> Any:
    """A PluginRegistry over a real, migrated ``orbit.db`` (temporary home)."""
    storage = StorageManager(tmp_path)
    await storage.start()
    plugin_registry = PluginRegistry(storage)
    await plugin_registry.start()
    try:
        yield plugin_registry
    finally:
        await plugin_registry.stop()
        await storage.stop()


def _installed_kwargs(plugin_id: str = "demo-plugin", **overrides: Any) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "plugin_id": plugin_id,
        "name": "Demo Plugin",
        "version": "1.2.3",
        "execution_mode": "in-process",
        "folder_path": "/plugins/demo-plugin",
        "folder_fingerprint": "abc123",
    }
    kwargs.update(overrides)
    return kwargs


def _invalid_cause(message: str = "apiVersion must be an integer") -> InstalledInvalidCause:
    return InstalledInvalidCause(
        control="syntax",
        field="apiVersion",
        message=message,
        details={},
        detected_at=datetime.now(UTC).isoformat(),
    )


class TestRegisterInstalled:
    def test_register_returns_a_conforming_summary(self, registry: PluginRegistry) -> None:
        summary = registry.register_installed(**_installed_kwargs())
        assert summary.plugin_id == "demo-plugin"
        assert summary.name == "Demo Plugin"
        assert summary.version == "1.2.3"
        assert summary.state is PluginState.INSTALLED
        assert summary.execution_mode == "in-process"
        assert summary.cause is None
        assert summary.folder_path == "/plugins/demo-plugin"
        # ISO 8601 UTC timestamps (TIME-001).
        assert summary.installed_at is not None
        assert summary.state_changed_at is not None
        datetime.fromisoformat(summary.installed_at)
        datetime.fromisoformat(summary.state_changed_at)

    def test_registered_plugin_is_readable(self, registry: PluginRegistry) -> None:
        registry.register_installed(**_installed_kwargs())
        record = registry.get("demo-plugin")
        assert record is not None
        assert record.plugin_id == "demo-plugin"
        assert record.state is PluginState.INSTALLED
        assert record.name == "Demo Plugin"
        assert record.version == "1.2.3"
        assert record.execution_mode == "in-process"
        assert record.folder_path == "/plugins/demo-plugin"
        assert record.folder_fingerprint == "abc123"
        assert record.error_cause is None
        assert registry.exists("demo-plugin") is True
        assert registry.exists("other") is False

    def test_get_missing_plugin_returns_none(self, registry: PluginRegistry) -> None:
        assert registry.get("ghost") is None
        assert registry.get_summary("ghost") is None

    def test_list_summaries_returns_every_plugin_sorted(self, registry: PluginRegistry) -> None:
        registry.register_installed(**_installed_kwargs("zeta"))
        registry.register_installed(**_installed_kwargs("alpha"))
        summaries = registry.list_summaries()
        assert [summary.plugin_id for summary in summaries] == ["alpha", "zeta"]
        assert all(isinstance(summary.state, PluginState) for summary in summaries)


class TestRegisterInstalledInvalid:
    def test_invalid_plugin_keeps_the_structured_cause(self, registry: PluginRegistry) -> None:
        cause = _invalid_cause("apiVersion must be an integer, got 'one'")
        summary = registry.register_installed_invalid(**_installed_kwargs(), cause=cause)
        assert summary.state is PluginState.INSTALLED_INVALID
        assert summary.cause == "apiVersion must be an integer, got 'one'"

        record = registry.get("demo-plugin")
        assert record is not None
        stored = record.error_cause
        assert stored is not None
        # The 02-01 structured cause round-trips readable.
        assert stored.control == "syntax"
        assert stored.field == "apiVersion"
        assert stored.message == "apiVersion must be an integer, got 'one'"
        assert stored.detected_at == cause.detected_at

    def test_revalidated_folder_promotes_to_installed(self, registry: PluginRegistry) -> None:
        registry.register_installed_invalid(**_installed_kwargs(), cause=_invalid_cause())
        summary = registry.record_revalidated(
            "demo-plugin",
            name="Demo Plugin",
            version="1.2.3",
            execution_mode="in-process",
            folder_path="/plugins/demo-plugin",
            folder_fingerprint="def456",
        )
        assert summary.state is PluginState.INSTALLED
        assert summary.cause is None
        record = registry.get("demo-plugin")
        assert record is not None
        assert record.error_cause is None
        assert record.folder_fingerprint == "def456"

    def test_revalidated_requires_an_invalid_plugin(self, registry: PluginRegistry) -> None:
        registry.register_installed(**_installed_kwargs())
        with pytest.raises(PluginRegistryError):
            registry.record_revalidated(
                "demo-plugin",
                name="Demo Plugin",
                version="1.2.3",
                execution_mode="in-process",
                folder_path="/plugins/demo-plugin",
                folder_fingerprint="def456",
            )
        with pytest.raises(PluginRegistryError):
            registry.record_revalidated(
                "ghost",
                name="Ghost",
                version="0.0.1",
                execution_mode="in-process",
                folder_path="/plugins/ghost",
                folder_fingerprint="x",
            )


class TestIdentifierUnicity:
    def test_second_registration_of_same_id_is_refused(self, registry: PluginRegistry) -> None:
        registry.register_installed(**_installed_kwargs())
        with pytest.raises(PluginIdConflictError) as excinfo:
            registry.register_installed(**_installed_kwargs(name="Other", version="9.9.9"))
        # Readable "identifiant en conflit" cause (MANIFEST-002).
        assert "identifiant en conflit" in str(excinfo.value)
        # The first registration is intact.
        record = registry.get("demo-plugin")
        assert record is not None
        assert record.name == "Demo Plugin"
        assert record.version == "1.2.3"

    def test_invalid_registration_of_existing_id_is_refused_too(
        self, registry: PluginRegistry
    ) -> None:
        registry.register_installed(**_installed_kwargs())
        with pytest.raises(PluginIdConflictError):
            registry.register_installed_invalid(**_installed_kwargs(), cause=_invalid_cause())

    def test_re_registration_after_uninstall_is_allowed(self, registry: PluginRegistry) -> None:
        registry.register_installed(**_installed_kwargs())
        assert registry.unregister("demo-plugin") is True
        summary = registry.register_installed(**_installed_kwargs(version="2.0.0"))
        assert summary.state is PluginState.INSTALLED


class TestStateMutations:
    def test_state_change_is_persisted_and_timestamped(self, registry: PluginRegistry) -> None:
        summary = registry.register_installed(**_installed_kwargs())
        before = summary.state_changed_at
        changed = registry.apply_state_change(
            "demo-plugin", PluginState.DISABLED, authority=_AUTHORITY
        )
        assert changed.state is PluginState.DISABLED
        assert changed.state_changed_at >= before
        record = registry.get("demo-plugin")
        assert record is not None
        assert record.state is PluginState.DISABLED

    def test_mutation_without_the_lifecycle_authority_is_refused(
        self, registry: PluginRegistry
    ) -> None:
        registry.register_installed(**_installed_kwargs())
        with pytest.raises(PluginStateMutationError) as excinfo:
            registry.apply_state_change("demo-plugin", PluginState.ACTIVE, authority=None)
        assert "LifecycleManager" in str(excinfo.value)

    def test_mutation_with_a_foreign_authority_object_is_refused(
        self, registry: PluginRegistry
    ) -> None:
        registry.register_installed(**_installed_kwargs())

        class FakeAuthority:
            """Anything not issued by the registry module is refused."""

        with pytest.raises(PluginStateMutationError):
            registry.apply_state_change(
                "demo-plugin",
                PluginState.ACTIVE,
                authority=FakeAuthority(),  # type: ignore[arg-type]
            )

    def test_mutation_of_unknown_plugin_is_refused(self, registry: PluginRegistry) -> None:
        with pytest.raises(PluginNotFoundError):
            registry.apply_state_change("ghost", PluginState.ACTIVE, authority=_AUTHORITY)

    def test_absent_is_not_a_mutation_target(self, registry: PluginRegistry) -> None:
        registry.register_installed(**_installed_kwargs())
        with pytest.raises(PluginStateMutationError):
            registry.apply_state_change("demo-plugin", PluginState.ABSENT, authority=_AUTHORITY)
        assert registry.exists("demo-plugin") is True

    def test_failed_state_keeps_its_cause_until_action(self, registry: PluginRegistry) -> None:
        registry.register_installed(**_installed_kwargs())
        cause = PluginErrorCause.for_failure("Start hook timed out after 20s")
        registry.apply_state_change(
            "demo-plugin", PluginState.FAILED, authority=_AUTHORITY, cause=cause
        )
        record = registry.get("demo-plugin")
        assert record is not None
        assert record.error_cause is not None
        assert record.error_cause.message == "Start hook timed out after 20s"
        assert record.error_cause.kind == "lifecycle"
        # The next successful transition (the "action") clears the cause.
        registry.apply_state_change("demo-plugin", PluginState.INSTALLED, authority=_AUTHORITY)
        record = registry.get("demo-plugin")
        assert record is not None
        assert record.error_cause is None

    def test_uninstalled_data_is_a_representable_persistent_state(
        self, registry: PluginRegistry
    ) -> None:
        registry.register_installed(**_installed_kwargs())
        summary = registry.apply_state_change(
            "demo-plugin", PluginState.UNINSTALLED_DATA, authority=_AUTHORITY
        )
        assert summary.state is PluginState.UNINSTALLED_DATA
        assert registry.get_summary("demo-plugin") is not None


class TestUnregister:
    def test_unregister_removes_the_row(self, registry: PluginRegistry) -> None:
        registry.register_installed(**_installed_kwargs())
        assert registry.unregister("demo-plugin") is True
        assert registry.exists("demo-plugin") is False
        assert registry.list_summaries() == []

    def test_unregister_missing_plugin_returns_false(self, registry: PluginRegistry) -> None:
        assert registry.unregister("ghost") is False


class TestInputValidation:
    def test_empty_plugin_id_is_refused(self, registry: PluginRegistry) -> None:
        with pytest.raises(PluginRegistryError):
            registry.register_installed(**_installed_kwargs(plugin_id=""))

    def test_unknown_execution_mode_is_refused(self, registry: PluginRegistry) -> None:
        with pytest.raises(PluginRegistryError):
            registry.register_installed(**_installed_kwargs(execution_mode="remote"))

    def test_counterfeit_authority_construction_is_refused(self) -> None:
        with pytest.raises(PluginStateMutationError):
            LifecycleManagerAuthority(token=object())  # type: ignore[arg-type]


class TestRobustness:
    def test_corrupted_persisted_cause_does_not_break_the_reads(
        self, registry: PluginRegistry, tmp_path: Any
    ) -> None:
        registry.register_installed_invalid(**_installed_kwargs(), cause=_invalid_cause())
        # Raw injection of a corrupted cause (test only; the Core keeps its
        # single storage-layer connection).
        connection = sqlite3.connect(tmp_path / "data" / "core" / "orbit.db")
        try:
            connection.execute(
                "UPDATE plugin_registry SET error_cause = '{not json' WHERE plugin_id = ?",
                ("demo-plugin",),
            )
            connection.commit()
        finally:
            connection.close()
        record = registry.get("demo-plugin")
        assert record is not None
        assert record.error_cause is not None
        assert "Unreadable persisted error cause" in record.error_cause.message


class TestServiceWiring:
    async def test_registry_is_a_storage_only_service(self, tmp_path: Any) -> None:
        storage = StorageManager(tmp_path)
        await storage.start()
        try:
            plugin_registry = PluginRegistry(storage)
            assert plugin_registry.name == "plugin-registry"
            assert plugin_registry.dependencies == ("storage",)
        finally:
            await storage.stop()
