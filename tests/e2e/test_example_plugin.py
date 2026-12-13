"""E2E example-plugin journey (prompt 12-01, arch. 11 §8).

Real Core subprocess, no browser: the reference connector
(``plugins/github-connector``) and its consumer (``plugins/ci-monitor``) are
copied into a temporary Orbit home and driven through the administration and
plugin APIs. The scenario follows arch. 11 §8:

discovery (``not_authorized``) → non-blocking access request → degraded mode
→ human grant → authorized invocation → provider minor update (no consumer
action) → restart → revocation → clean ``PermissionDenied`` degraded mode →
provider stopped → uninstall keeping the data.

A second, isolated Core covers the blocking MANIFEST-001 reconciliation gap.
"""

from __future__ import annotations

import shutil
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from slice_harness import CoreProcess, free_port

pytestmark = pytest.mark.e2e

REPO_ROOT = Path(__file__).resolve().parents[2]
PLUGINS_ROOT = REPO_ROOT / "plugins"
GITHUB_CONNECTOR = PLUGINS_ROOT / "github-connector"
CI_MONITOR = PLUGINS_ROOT / "ci-monitor"
API_PROVIDER = REPO_ROOT / "tests" / "fixtures" / "api_provider"

GENERIC_REF = "generic:github-connector:pr-feed@2"


def _copy_plugin(source: Path, target: Path) -> None:
    shutil.copytree(
        source,
        target,
        ignore=shutil.ignore_patterns("__pycache__", ".orbit", "*.pyc"),
    )


def _make_home(root: Path, *sources: Path) -> tuple[Path, Path]:
    home = root / "orbit-home"
    plugins_dir = home / "plugins"
    plugins_dir.mkdir(parents=True)
    for source in sources:
        _copy_plugin(source, plugins_dir / source.name)
    return home, plugins_dir


def _wait_for[T](
    probe: Callable[[], T | None],
    *,
    timeout: float = 30.0,
    interval: float = 0.1,
    message: str = "condition",
) -> T:
    deadline = time.monotonic() + timeout
    last: T | None = None
    while time.monotonic() < deadline:
        last = probe()
        if last:
            return last
        time.sleep(interval)
    raise AssertionError(f"{message} not met within {timeout}s (last value: {last!r})")


def _json(response: httpx.Response) -> Any:
    assert response.status_code < 400, (
        f"{response.request.method} {response.request.url}: {response.status_code} {response.text}"
    )
    return response.json()


def _wait_ok(client: httpx.Client, path: str, *, timeout: float = 90.0) -> Any:
    """Poll a route until it answers 200 (tolerates the startup window)."""

    def probe() -> Any:
        try:
            response = client.get(path)
        except httpx.HTTPError:
            return None
        return response.json() if response.status_code == 200 else None

    return _wait_for(probe, timeout=timeout, message=f"GET {path} ready")


@pytest.fixture(scope="module")
def core_env(tmp_path_factory: pytest.TempPathFactory) -> Iterator[CoreProcess]:
    home, plugins_dir = _make_home(
        tmp_path_factory.mktemp("example-plugin-families"),
        GITHUB_CONNECTOR,
        CI_MONITOR,
        API_PROVIDER,
    )
    core = CoreProcess(home, plugins_dir, free_port())
    core.start()
    try:
        for plugin_id in ("github-connector", "ci-monitor", "api-provider"):
            core.wait_plugin_state(plugin_id, ("active",), timeout=60.0)
        yield core
    finally:
        core.stop()


@pytest.fixture()
def client(core_env: CoreProcess) -> Iterator[httpx.Client]:
    with core_env.client() as http:
        yield http


@pytest.fixture(scope="module")
def journey_env(tmp_path_factory: pytest.TempPathFactory) -> Iterator[CoreProcess]:
    home, plugins_dir = _make_home(
        tmp_path_factory.mktemp("example-plugin-journey"),
        GITHUB_CONNECTOR,
        CI_MONITOR,
    )
    # Fast watch loop for the consumer (plugin configuration file, arch. 15).
    config_dir = home / "data" / "plugins" / "ci-monitor"
    config_dir.mkdir(parents=True)
    (config_dir / "config.toml").write_text("poll_interval_seconds = 1.0\n", encoding="utf-8")
    core = CoreProcess(home, plugins_dir, free_port())
    core.start()
    try:
        for plugin_id in ("github-connector", "ci-monitor"):
            core.wait_plugin_state(plugin_id, ("active",), timeout=60.0)
        yield core
    finally:
        core.stop()


class TestExamplePlugin:
    # ----------------------------------------------------- five families ---

    def test_reference_plugin_exposes_the_five_capability_families(
        self, core_env: CoreProcess, client: httpx.Client
    ) -> None:
        inventory = _json(client.get("/api/core/permissions/capabilities"))
        refs = {item["ref"] for item in inventory["items"]}
        assert {
            "api:github-connector:pulls@1",
            "tool:github-connector:github.list-prs@1",
            "tool:github-connector:github.sync@1",
            "mcp:github-connector:tool.list-prs@1",
            GENERIC_REF,
        } <= refs

        tools = _json(client.get("/api/core/tools"))
        tool_refs = {item["ref"] for item in tools["items"]}
        assert "tool:github-connector:github.list-prs@1" in tool_refs
        assert "tool:github-connector:github.sync@1" in tool_refs

        mcp = _json(client.get("/api/core/mcp"))
        exposure = next(item for item in mcp["exposure"] if item["plugin_id"] == "github-connector")
        assert exposure["tools"] >= 1
        assert exposure["status"] == "available"

        detail = _json(client.get("/api/core/plugins/github-connector"))
        views = detail["views"]
        assert len(views) == 1
        assert views[0]["view_id"] == "github-connector.pulls"
        assert views[0]["route"] == "/plugins/github-connector/pulls"
        assert views[0]["permission"] == "plugin.github-connector.view"
        assert views[0]["icon"] == "git-pull-request"

        # The API surface is served by the Core under its own prefix.
        pulls = _json(client.get("/api/plugins/github-connector/pulls/v1/pulls"))
        assert pulls["total"] == 3
        assert pulls["request_id"]

        # The event is published in the plugin's own space and the clock comes
        # from the native core provider (OQ-09 perimeter).
        synced = _json(client.post("/api/plugins/github-connector/pulls/v1/sync", json={}))
        assert synced["event_id"]
        assert synced["event_type"] == "event.github-connector.synced"
        assert synced["clock_source"] == "native"

        openapi = _json(client.get("/api/plugins/github-connector/openapi.json"))
        assert any("/pulls" in path for path in openapi.get("paths", {}))

    # ------------------------------------------------- external principal ---

    def test_external_client_without_grant_is_refused_and_audited(
        self, client: httpx.Client
    ) -> None:
        created = _json(client.post("/api/core/api-keys", json={"name": "example-e2e"}))
        secret = created["secret"]
        headers = {"Authorization": f"Bearer {secret}"}

        refused = client.get("/api/plugins/github-connector/pulls/v1/pulls", headers=headers)
        assert refused.status_code == 403, refused.text
        body = refused.json()
        assert body["error"]["code"] == "PERMISSION_DENIED"
        assert body["error"]["request_id"]

        audit = _json(
            client.get(
                "/api/core/permissions/audit",
                params={"principal": "http-client:example-e2e"},
            )
        )
        assert audit["total"] >= 1
        assert any(
            entry["object"].startswith("api:github-connector:pulls@1")
            and entry["result"] == "denied"
            for entry in audit["items"]
        )

    # ----------------------------------------------- contained API error ---

    def test_route_handler_exception_is_contained(self, client: httpx.Client) -> None:
        response = client.post("/api/plugins/api-provider/report/v1/boom", json={})
        assert response.status_code == 502, response.text
        body = response.json()
        assert body["error"]["code"] == "PLUGIN_ERROR"
        assert body["error"]["request_id"]
        text = response.text
        assert "Traceback" not in text
        assert str(REPO_ROOT) not in text

    # ------------------------------------------------------------ journey ---

    def test_full_capability_journey(self, journey_env: CoreProcess) -> None:
        core = journey_env
        with core.client() as client:
            status_route = "/api/plugins/ci-monitor/feed/v1/status"
            sync_route = "/api/plugins/ci-monitor/feed/v1/sync"

            # 1. Discovery is not authorization: the consumer sees the
            #    capability, requests access non-blockingly and stays degraded.
            def degraded_awaiting() -> dict[str, Any] | None:
                status = _json(client.get(status_route))
                if status["mode"] == "degraded" and status["reason"] == "awaiting_grant":
                    return status
                return None

            degraded = _wait_for(degraded_awaiting, message="consumer degraded awaiting grant")
            assert degraded["capability"] == GENERIC_REF
            assert degraded["request_id"]

            requests = _json(
                client.get("/api/core/permissions/requests", params={"state": "pending"})
            )
            assert requests["total"] == 1
            request = requests["items"][0]
            assert request["consumer"] == "plugin:ci-monitor"
            assert request["capability"] == GENERIC_REF
            assert request["reason"]

            # 2. Human decision through the administration API (CAP-004).
            granted = _json(
                client.post(f"/api/core/permissions/requests/{request['request_id']}/grant")
            )
            grant_id = granted["grant_id"]
            assert granted["request"]["state"] == "granted"

            # 3. Authorized invocation (the background task or an explicit
            #    refresh both consume it).
            def active_status() -> dict[str, Any] | None:
                status = _json(client.post(sync_route, json={}))
                return status if status["mode"] == "active" else None

            active = _wait_for(active_status, message="consumer active after the grant")
            assert active["item_count"] == 3
            assert active["clock_source"] == "native"

            # 4. Provider minor update: version only, capability unchanged
            #    (@2), so the consumer needs no action (arch. 11 §8 step 6).
            manifest = core.plugins_dir / "github-connector" / "orbit.plugin.yaml"
            manifest.write_text(
                manifest.read_text(encoding="utf-8").replace("version: 1.0.0", "version: 1.0.1", 1),
                encoding="utf-8",
            )

            def provider_updated() -> bool | None:
                detail = _json(client.get("/api/core/plugins/github-connector"))
                if detail.get("version") == "1.0.1" and detail.get("state") == "active":
                    return True
                return None

            _wait_for(provider_updated, timeout=60.0, message="provider updated to 1.0.1")
            after_update = _json(client.post(sync_route, json={}))
            assert after_update["mode"] == "active"
            assert after_update["capability"] == GENERIC_REF

            # 5. Real process restart: the state is coherent and the
            #    background tasks are recreated by the new activation.
            core.restart()
            _wait_ok(client, "/api/plugins/github-connector/pulls/v1/pulls")
            _wait_ok(client, status_route)

            def active_after_restart() -> bool | None:
                return True if _json(client.get(status_route))["mode"] == "active" else None

            _wait_for(active_after_restart, message="consumer active after restart")

            # 6. Revocation: the very next invocation is refused and the
            #    consumer degrades cleanly (no crash, no retry loop).
            _json(client.post(f"/api/core/permissions/grants/{grant_id}/revoke"))
            revoked = _json(client.post(sync_route, json={}))
            assert revoked["mode"] == "degraded"
            assert revoked["reason"] == "permission_denied"
            assert "denied" in revoked["detail"].lower()
            time.sleep(1.2)  # let the watch loop run at least once
            assert _json(client.get(status_route))["mode"] == "degraded"
            pending_after_revoke = _json(
                client.get("/api/core/permissions/requests", params={"state": "pending"})
            )
            assert pending_after_revoke["total"] == 0  # no request loop

            # 7. Provider stopped: the capability disappears, still clean.
            _json(client.post("/api/core/plugins/github-connector/deactivate"))
            core.wait_plugin_state("github-connector", ("disabled",), timeout=30.0)
            stopped = _json(client.post(sync_route, json={}))
            assert stopped["mode"] == "degraded"
            assert stopped["reason"] in {"capability_not_found", "capability_unavailable"}

            # 8. Uninstall keeps the data space (LC-008, DAT-001).
            _json(client.post("/api/core/plugins/ci-monitor/uninstall", json={}))
            _wait_for(
                lambda: (
                    True if core.plugin_state("ci-monitor") in {"uninstalled_data", None} else None
                ),
                message="ci-monitor uninstalled",
            )
            data_dir = core.home / "data" / "plugins" / "ci-monitor"
            assert data_dir.is_dir()
            assert any(data_dir.iterdir())

    # --------------------------------------------------- invalid manifest ---

    def test_manifest_reconciliation_gap_fails_the_activation(self, tmp_path: Path) -> None:
        home = tmp_path / "orbit-home"
        plugins_dir = home / "plugins"
        plugins_dir.mkdir(parents=True)
        broken = plugins_dir / "github-connector-broken"
        _copy_plugin(GITHUB_CONNECTOR, broken)
        manifest = broken / "orbit.plugin.yaml"
        text = manifest.read_text(encoding="utf-8")
        text = text.replace("github-connector", "github-connector-broken")
        text = text.replace(
            "capabilities:\n",
            "capabilities:\n  - kind: tool\n    name: ghost.tool\n"
            "    description: Declared but never registered.\n",
            1,
        )
        manifest.write_text(text, encoding="utf-8")

        core = CoreProcess(home, plugins_dir, free_port())
        core.start()
        try:
            state = _wait_for(
                lambda: (
                    "failed" if core.plugin_state("github-connector-broken") == "failed" else None
                ),
                timeout=60.0,
                message="broken plugin failed",
            )
            assert state == "failed"
            with core.client() as client:
                detail = _json(client.get("/api/core/plugins/github-connector-broken"))
            assert detail["state"] == "failed"
            cause = detail["error_cause"]["message"]
            assert "MANIFEST-001" in cause
            assert "ghost.tool" in cause
            # The compensation withdrew every partial registration.
            assert detail["active_registrations"] == []
        finally:
            core.stop()
