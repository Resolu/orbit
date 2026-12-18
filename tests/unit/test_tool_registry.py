"""Unit tests of the ToolRegistry (prompt 06-01 task 2, arch. 14 §3).

The registry is the inventory of the **tool-specific** contract fields
(risk, forced audit, default timeout) keyed by the canonical capability
reference. Like every register it describes and never judges (CORE-003:
storage only), and its active set is rebuilt at each Core start (nothing
is active before the plugins are activated, arch. 06 §1.2).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.storage.manager import StorageManager
from orbit.core.tools.models import ToolMetadata, ToolRecord, ToolRegistryError, ToolRisk
from orbit.core.tools.registry import ToolRegistry

# No module-level ``pytest.mark.asyncio`` here: pytest-asyncio runs in
# ``auto`` mode (pyproject.toml), so the async fixtures/tests need no
# marker, while the two synchronous classes at the bottom must not
# inherit one (they raised PytestWarnings otherwise).


@pytest.fixture
async def storage(tmp_path: Path) -> StorageManager:
    manager = StorageManager(tmp_path / "home")
    await manager.start()
    yield manager
    await manager.stop()


@pytest.fixture
async def registry(storage: StorageManager) -> ToolRegistry:
    tool_registry = ToolRegistry(storage)
    await tool_registry.start()
    yield tool_registry
    await tool_registry.stop()


def _metadata(
    *,
    name: str = "github.list-prs",
    provider: str = "github-connector",
    major: int = 1,
    risk: ToolRisk = ToolRisk.EFFECTFUL,
    audited: bool = False,
) -> ToolMetadata:
    return ToolMetadata(
        ref=parse_capability_ref(f"tool:{provider}:{name}@{major}"),
        provider_id=provider,
        version=f"{major}.4.2",
        description="Lists the pull requests of the configured repositories.",
        input_schema={"type": "object", "required": ["repository"]},
        output_schema={"type": "object"},
        idempotent=True,
        risk=risk,
        audited=audited,
        timeout_default=12.5,
    )


class TestRegisterAndQuery:
    async def test_register_then_get_returns_the_full_record(self, registry: ToolRegistry) -> None:
        record = registry.register(_metadata())
        assert record.metadata.ref == parse_capability_ref(
            "tool:github-connector:github.list-prs@1"
        )
        fetched = registry.get(record.ref)
        assert fetched == record
        assert fetched.risk is ToolRisk.EFFECTFUL
        assert fetched.audited is False
        assert fetched.timeout_default == pytest.approx(12.5)
        assert fetched.registered_at  # TIME-001 timestamp

    async def test_list_filters_by_provider(self, registry: ToolRegistry) -> None:
        registry.register(_metadata())
        registry.register(_metadata(name="format-date", provider="core"))
        assert len(registry.list()) == 2
        assert [record.ref.name for record in registry.list(provider="github-connector")] == [
            "github.list-prs"
        ]
        assert registry.list(provider="absent") == []

    async def test_get_optional_answers_none_for_an_unknown_ref(
        self, registry: ToolRegistry
    ) -> None:
        assert registry.get_optional(parse_capability_ref("tool:x:nope@1")) is None
        with pytest.raises(ToolRegistryError, match="not registered"):
            registry.get(parse_capability_ref("tool:x:nope@1"))

    async def test_duplicate_registration_of_the_same_ref_is_refused(
        self, registry: ToolRegistry
    ) -> None:
        registry.register(_metadata())
        with pytest.raises(ToolRegistryError, match="already registered"):
            registry.register(_metadata())

    async def test_a_non_tool_reference_is_refused(self, registry: ToolRegistry) -> None:
        metadata = _metadata()
        object.__setattr__(  # bypass the frozen dataclass to exercise the guard
            metadata,
            "ref",
            parse_capability_ref("generic:github-connector:pr-feed@2"),
        )
        with pytest.raises(ToolRegistryError, match="kind 'tool'"):
            registry.register(metadata)

    async def test_a_tool_without_input_schema_is_refused_tool_001(
        self, registry: ToolRegistry
    ) -> None:
        """TOOL-001: the defence in depth closes at registration — the
        Core never stores a tool contract without a declared schema."""
        metadata = _metadata()
        object.__setattr__(metadata, "input_schema", {})
        with pytest.raises(ToolRegistryError, match="TOOL-001"):
            registry.register(metadata)


class TestWithdraw:
    async def test_withdraw_removes_the_row_and_is_idempotent(self, registry: ToolRegistry) -> None:
        record = registry.register(_metadata())
        registry.withdraw(record.ref)
        assert registry.get_optional(record.ref) is None
        registry.withdraw(record.ref)  # LC-006 compensation may run twice

    async def test_start_reconciles_to_the_empty_active_set(self, storage: StorageManager) -> None:
        first = ToolRegistry(storage)
        await first.start()
        first.register(_metadata())
        await first.stop()
        # A Core restart rebuilds the active set: nothing is active before
        # the providers register again (arch. 06 §1.2).
        second = ToolRegistry(storage)
        await second.start()
        assert second.list() == []
        await second.stop()


class TestToolRisk:
    def test_dangerous_is_a_distinct_level(self) -> None:
        assert ToolRisk("dangerous") is ToolRisk.DANGEROUS
        assert {risk.value for risk in ToolRisk} == {"safe", "effectful", "dangerous"}

    def test_an_unknown_risk_is_refused(self) -> None:
        with pytest.raises(ValueError):
            ToolRisk("critical")


class TestToolRecordAliases:
    def test_the_record_projects_its_metadata(self) -> None:
        record = ToolRecord(metadata=_metadata(), registered_at="t0", updated_at="t0")
        assert record.risk is ToolRisk.EFFECTFUL
        assert record.audited is False
        assert record.timeout_default == pytest.approx(12.5)
        assert record.provider_id == "github-connector"
