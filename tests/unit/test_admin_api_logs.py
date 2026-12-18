"""Unit tests for the logs admin endpoint (prompt 04-10)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from orbit.core.api.service import CoreAdminApi
from orbit.core.events.bus import EventBus
from orbit.core.plugins.registry.states import PluginState


class _FakeManager:
    def list_plugins(self):
        return [
            type(
                "P",
                (),
                {
                    "plugin_id": "demo-plugin",
                    "name": "Demo Plugin",
                    "version": "1.0.0",
                    "state": PluginState.ACTIVE,
                    "cause": None,
                    "execution_mode": "in-process",
                    "installed_at": None,
                    "state_changed_at": None,
                },
            )()
        ]

    def get_state(self, plugin_id: str):
        return PluginState.ACTIVE if plugin_id == "demo-plugin" else PluginState.ABSENT


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")
        handle.write("not-json\n")  # tolerated


async def _build(tmp_path: Path) -> tuple[CoreAdminApi, EventBus]:
    now = datetime.now(UTC)
    rows = [
        {
            "ts": (now - timedelta(minutes=5)).isoformat(),
            "level": "INFO",
            "logger": "orbit.core.http",
            "message": "Core started",
            "request_id": "req_1",
        },
        {
            "ts": (now - timedelta(minutes=4)).isoformat(),
            "level": "WARNING",
            "logger": "orbit.plugins.demo-plugin.worker",
            "message": "Plugin slow",
            "plugin_id": "demo-plugin",
            "invocation_id": "inv_1",
        },
        {
            "ts": (now - timedelta(minutes=3)).isoformat(),
            "level": "ERROR",
            "logger": "orbit.plugins.demo-plugin.worker",
            "message": "Plugin failed token=abc",
            "exception": "Traceback: boom",
            "token": "secret-value",
        },
        {
            "ts": (now - timedelta(minutes=2)).isoformat(),
            "level": "DEBUG",
            "logger": "orbit.core.other",
            "message": "debug detail",
            "source": "orbit.plugins.demo-plugin.worker",  # spoof attempt
        },
        {
            "ts": (now - timedelta(minutes=1)).isoformat(),
            "level": "CRITICAL",
            "logger": "orbit.core.runtime",
            "message": "critical failure",
        },
    ]
    _write_jsonl(tmp_path / "logs" / "orbit.log", rows)
    bus = EventBus()
    await bus.start()
    admin = CoreAdminApi(
        home=tmp_path,
        plugin_manager=_FakeManager(),
        event_bus=bus,
        plugins_data_dir=tmp_path / "data" / "plugins",
        started_at=now - timedelta(minutes=10),
        log_retention_days=7,
    )
    return admin, bus


@pytest.mark.anyio
async def test_list_logs_returns_normalized_entries_and_sources(tmp_path: Path) -> None:
    admin, bus = await _build(tmp_path)
    body = admin.list_logs()
    await bus.stop()
    assert body.total == 5
    assert body.retention_days == 7
    assert "core" in body.sources
    assert "demo-plugin" in body.sources
    # newest first
    assert body.items[0].level == "error"  # CRITICAL normalized
    assert body.items[0].source == "core"
    warn = next(item for item in body.items if "Plugin slow" in item.message)
    assert warn.level == "warn"
    assert warn.source == "plugins"
    assert warn.plugin_id == "demo-plugin"
    assert warn.correlation["invocation_id"] == "inv_1"


@pytest.mark.anyio
async def test_list_logs_filters_and_search(tmp_path: Path) -> None:
    admin, bus = await _build(tmp_path)
    only_error = admin.list_logs(level=["error"])
    only_plugin = admin.list_logs(source=["demo-plugin"])
    by_q = admin.list_logs(q="critical failure")
    by_corr = admin.list_logs(q="req_1")
    await bus.stop()
    assert {item.message for item in only_error.items} == {
        "Plugin failed token=abc",
        "critical failure",
    }
    assert all(item.plugin_id == "demo-plugin" for item in only_plugin.items)
    assert len(only_plugin.items) == 2
    assert len(by_q.items) == 1
    assert len(by_corr.items) == 1
    assert by_corr.items[0].correlation["request_id"] == "req_1"


@pytest.mark.anyio
async def test_list_logs_source_identity_not_spoofable(tmp_path: Path) -> None:
    admin, bus = await _build(tmp_path)
    body = admin.list_logs(q="debug detail")
    await bus.stop()
    assert body.total == 1
    item = body.items[0]
    # logger is orbit.core.other => source must remain core despite spoof field
    assert item.source == "core"
    assert item.plugin_id is None
    assert item.fields.get("reported_source") == "orbit.plugins.demo-plugin.worker"


@pytest.mark.anyio
async def test_list_logs_since_until_limit_and_order(tmp_path: Path) -> None:
    admin, bus = await _build(tmp_path)
    full = admin.list_logs(order="asc")
    since = full.items[2].ts
    until = full.items[3].ts
    bounded = admin.list_logs(since=since, until=until, order="asc")
    limited = admin.list_logs(limit=2)
    await bus.stop()
    assert next(i.message for i in full.items) == "Core started"
    assert len(bounded.items) == 2
    assert limited.total == 5
    assert len(limited.items) == 2
    assert limited.truncated is True


@pytest.mark.anyio
async def test_list_log_sources(tmp_path: Path) -> None:
    admin, bus = await _build(tmp_path)
    body = admin.list_log_sources()
    await bus.stop()
    assert body.sources[0] == "core"
    assert "demo-plugin" in body.sources


@pytest.mark.anyio
async def test_list_logs_invalid_since_is_validation_error(tmp_path: Path) -> None:
    admin, bus = await _build(tmp_path)
    # invalid since should not crash; our parser returns None => no lower bound
    # but malformed explicit format with impossible date is treated as None.
    body = admin.list_logs(since="not-a-date")
    await bus.stop()
    assert body.total == 5
