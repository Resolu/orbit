"""Unit tests of the append-only AuditLog (prompt 05-01 task 4, PERM-007,
arch. 12 §7, arch. 03 §6).

The audit journal is a **proof**, distinct from the diagnostic LoggingSystem:
an entry can never be modified or deleted through the Core API; the only
deletion path is the explicit, authority-gated retention command.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from orbit.core.permissions.audit import (
    AUDIT_RETENTION_AUTHORITY,
    AuditAction,
    AuditLog,
)
from orbit.core.permissions.errors import AuditAccessError
from orbit.core.storage.manager import StorageManager

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def storage(tmp_path: Path) -> StorageManager:
    manager = StorageManager(tmp_path / "home")
    await manager.start()
    yield manager
    await manager.stop()


@pytest.fixture
def audit(storage: StorageManager) -> AuditLog:
    return AuditLog(storage)


def _append(audit: AuditLog, **overrides: Any) -> Any:
    params: dict[str, Any] = {
        "principal": "plugin:ci-monitor",
        "object": "generic:github-connector:pr-feed@2",
        "action": AuditAction.ACCESS_GRANTED,
        "result": "allowed",
        "request_id": "req-123",
        "invocation_id": "inv-456",
        "details": {"scope": {}},
    }
    params.update(overrides)
    return audit.append(**params)


class TestAppend:
    async def test_entry_carries_the_documented_shape(self, audit: AuditLog) -> None:
        entry = _append(audit)
        assert entry.entry_id
        assert entry.ts  # ISO 8601 UTC (TIME-001)
        assert entry.principal == "plugin:ci-monitor"
        assert entry.object == "generic:github-connector:pr-feed@2"
        assert entry.action == AuditAction.ACCESS_GRANTED
        assert entry.request_id == "req-123"
        assert entry.invocation_id == "inv-456"
        assert entry.result == "allowed"
        assert entry.details == {"scope": {}}

    async def test_entries_are_persisted_and_queryable(self, audit: AuditLog) -> None:
        _append(audit)
        _append(
            audit,
            principal="user",
            object="generic:github-connector:pr-feed@2",
            action=AuditAction.GRANT_CREATED,
            result="committed",
        )
        assert len(audit.query()) == 2
        grants = audit.query(action=AuditAction.GRANT_CREATED)
        assert len(grants) == 1
        assert grants[0].principal == "user"
        by_principal = audit.query(principal="plugin:ci-monitor")
        assert len(by_principal) == 1

    async def test_append_is_chronologically_ordered(self, audit: AuditLog) -> None:
        first = _append(audit, action=AuditAction.ACCESS_GRANTED)
        second = _append(audit, action=AuditAction.ACCESS_DENIED)
        assert audit.query()[0].entry_id == first.entry_id
        assert audit.query()[-1].entry_id == second.entry_id


class TestAppendOnly:
    async def test_no_mutation_api_exists(self, audit: AuditLog) -> None:
        """The public surface exposes no update/delete path (PERM-007):
        nothing outside the retention authority can rewrite history."""
        for forbidden in ("update", "delete", "remove", "edit", "rewrite", "truncate"):
            assert not hasattr(audit, forbidden)

    async def test_direct_mutation_through_the_api_is_impossible(self, audit: AuditLog) -> None:
        entry = _append(audit)
        # An entry is immutable once returned (frozen value object).
        with pytest.raises(AttributeError):
            entry.result = "tampered"  # type: ignore[misc]

    async def test_retention_prune_without_authority_fails(self, audit: AuditLog) -> None:
        _append(audit)
        with pytest.raises(AuditAccessError):
            audit.prune_expired()  # type: ignore[call-arg]
        with pytest.raises(AuditAccessError):
            audit.prune_expired(authority="user")  # type: ignore[arg-type]
        assert len(audit.query()) == 1

    async def test_retention_prune_with_authority_removes_only_expired(
        self, storage: StorageManager, tmp_path: Path
    ) -> None:
        audit = AuditLog(storage, retention_days=30)
        recent = _append(audit)
        assert audit.prune_expired(authority=AUDIT_RETENTION_AUTHORITY) == 0
        assert [e.entry_id for e in audit.query()] == [recent.entry_id]


class TestExport:
    async def test_export_jsonl_writes_every_entry(self, audit: AuditLog, tmp_path: Path) -> None:
        _append(audit)
        _append(audit, action=AuditAction.ACCESS_DENIED, result="denied")
        target = tmp_path / "export" / "audit.jsonl"
        count = audit.export_jsonl(target)
        assert count == 2
        lines = target.read_text().splitlines()
        assert len(lines) == 2
        first = json.loads(lines[0])
        assert first["principal"] == "plugin:ci-monitor"
        assert first["action"] == AuditAction.ACCESS_GRANTED.value

    async def test_export_of_an_empty_journal_creates_an_empty_file(
        self, audit: AuditLog, tmp_path: Path
    ) -> None:
        target = tmp_path / "empty.jsonl"
        assert audit.export_jsonl(target) == 0
        assert target.read_text() == ""


class TestPersistence:
    async def test_entries_survive_a_storage_roundtrip(self, storage: StorageManager) -> None:
        first = AuditLog(storage)
        entry = _append(first)
        second = AuditLog(storage)
        assert [e.entry_id for e in second.query()] == [entry.entry_id]
