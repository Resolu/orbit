"""Unit tests of the persistent, bounded HealthMonitor history
(prompt 10-01, arch. 16 §8, MON-005/ERR-003)."""

from __future__ import annotations

from pathlib import Path

import pytest

from orbit.core.health.model import HealthIncident, IncidentKind, new_incident_id, utc_now_iso
from orbit.core.health.store import HealthHistoryStore
from orbit.core.storage.manager import StorageManager

pytestmark = pytest.mark.unit


def _incident(plugin_id: str = "demo", kind: IncidentKind = IncidentKind.HANDLER_TIMEOUT):
    return HealthIncident(
        incident_id=new_incident_id(),
        plugin_id=plugin_id,
        timestamp=utc_now_iso(),
        kind=kind,
        severity="failure",
        message=f"incident on {plugin_id}",
        details={"error_type": "TimeoutError", "timeout": True},
        invocation_id="inv-1",
        action="restart",
        result="restart scheduled",
        consecutive_failures=1,
    )


class TestBoundedHistory:
    async def test_fifo_purge_keeps_the_newest_rows(self, tmp_path: Path) -> None:
        storage = StorageManager(tmp_path / "home")
        await storage.start()
        try:
            store = HealthHistoryStore(storage)
            for index in range(6):
                store.insert(_incident(f"plugin-{index}"), limit=3)
            assert store.count() == 3
            # The three newest plugins survived, the oldest were purged.
            assert store.list_for_plugin("plugin-0") == []
            assert store.list_for_plugin("plugin-1") == []
            assert len(store.list_for_plugin("plugin-5")) == 1
        finally:
            await storage.stop()

    async def test_history_is_persistent_across_a_core_restart(self, tmp_path: Path) -> None:
        home = tmp_path / "home"
        first = StorageManager(home)
        await first.start()
        try:
            HealthHistoryStore(first).insert(_incident("demo"), limit=10)
        finally:
            await first.stop()

        second = StorageManager(home)
        await second.start()
        try:
            store = HealthHistoryStore(second)
            assert store.count("demo") == 1
            (row,) = store.list_for_plugin("demo")
            assert row.kind is IncidentKind.HANDLER_TIMEOUT
            assert row.details == {"error_type": "TimeoutError", "timeout": True}
            assert row.invocation_id == "inv-1"
        finally:
            await second.stop()

    async def test_action_result_can_be_completed_after_insertion(self, tmp_path: Path) -> None:
        storage = StorageManager(tmp_path / "home")
        await storage.start()
        try:
            store = HealthHistoryStore(storage)
            incident = _incident()
            store.insert(incident, limit=10)
            store.update_action(incident.incident_id, action="disable", result="disabled")
            (row,) = store.list_for_plugin("demo")
            assert row.action == "disable"
            assert row.result == "disabled"
        finally:
            await storage.stop()


class TestCrossPluginListing:
    """Prompt 10-02: additive filtered read of the same bounded history."""

    async def test_filters_by_plugin_severity_and_since(self, tmp_path: Path) -> None:
        storage = StorageManager(tmp_path / "home")
        await storage.start()
        try:
            store = HealthHistoryStore(storage)
            old = _incident("alpha")
            store.insert(old, limit=10)
            recent = HealthIncident(
                incident_id=new_incident_id(),
                plugin_id="beta",
                timestamp="2099-01-01T00:00:00+00:00",
                kind=IncidentKind.HEARTBEAT_MISSING,
                severity="degraded",
                message="no heartbeat",
                details={},
                invocation_id=None,
                action="alert",
                result="degradation followed",
                consecutive_failures=1,
            )
            store.insert(recent, limit=10)

            # Newest first, across plugins.
            assert [item.plugin_id for item in store.list_incidents()] == ["beta", "alpha"]
            assert store.list_incidents(plugin_id="alpha")[0].incident_id == old.incident_id
            assert [item.plugin_id for item in store.list_incidents(severity="degraded")] == [
                "beta"
            ]
            assert [item.plugin_id for item in store.list_incidents(since="2098-01-01")] == ["beta"]
            assert store.count_incidents() == 2
            assert store.count_incidents(plugin_id="alpha") == 1
            assert store.count_incidents(severity="failure") == 1
            assert store.list_incidents(limit=1)[0].plugin_id == "beta"
        finally:
            await storage.stop()
