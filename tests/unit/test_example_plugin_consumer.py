"""Unit coverage of the ``ci-monitor`` consumer degraded modes (prompt 12-01).

The end-to-end journey exercises the real Core for the reachable states
(``PermissionDenied`` after a revocation, ``CapabilityNotFound`` after the
provider stop). ``CapabilityUnavailable`` is only observable while a provider
is paused/stopping (arch. 11 §6), a window the administration API does not
hold open: it is covered here with a fake context, at the SDK boundary.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

from orbit.sdk import CapabilityUnavailable

REPO_ROOT = Path(__file__).resolve().parents[2]
CI_MONITOR = REPO_ROOT / "plugins" / "ci-monitor"

sys.path.insert(0, str(CI_MONITOR))
try:
    from ci_monitor_plugin.plugin import CiMonitorPlugin
finally:
    sys.path.remove(str(CI_MONITOR))


class _Capabilities:
    async def invoke_async(self, capability: str, payload: dict[str, Any]) -> Any:
        del capability, payload
        raise CapabilityUnavailable("The provider is paused (arch. 11 §6)")


class _Storage:
    def __init__(self) -> None:
        self.written: list[tuple[str, str, dict[str, Any]]] = []

    async def set_async(self, collection: str, key: str, document: dict[str, Any]) -> None:
        self.written.append((collection, key, document))


class _Lifecycle:
    def __init__(self) -> None:
        self.reports: list[tuple[str, str]] = []

    def set_health(self, status: str, *, message: str = "", details: Any = None) -> None:
        del details
        self.reports.append((status, message))


class _Events:
    def __init__(self) -> None:
        self.published: list[tuple[str, dict[str, Any]]] = []

    def publish(self, event_type: str, data: dict[str, Any] | None = None) -> None:
        self.published.append((event_type, dict(data or {})))


class _Context:
    plugin_id = "ci-monitor"

    def __init__(self) -> None:
        self.capabilities = _Capabilities()
        self.storage = _Storage()
        self.lifecycle = _Lifecycle()
        self.events = _Events()


async def test_capability_unavailable_falls_back_to_the_degraded_mode() -> None:
    plugin = CiMonitorPlugin()
    context = _Context()

    await plugin._invoke_once(context, "generic:provider:pr-feed@2")

    status = plugin.status()
    assert status["mode"] == "degraded"
    assert status["reason"] == "capability_unavailable"
    assert "paused" in status["detail"]
    assert context.lifecycle.reports[-1][0] == "degraded"
    assert context.storage.written[-1][2]["reason"] == "capability_unavailable"
    assert context.events.published[-1][0] == "event.ci-monitor.degraded"


@pytest.mark.parametrize("reason", ["capability_unavailable", "permission_denied"])
def test_health_check_reports_the_degraded_state(reason: str) -> None:
    plugin = CiMonitorPlugin()
    plugin._reason = reason
    plugin._mode = "degraded"

    report = plugin.health_check()

    assert report is not None
    assert report.status == "degraded"
    assert reason in report.message
