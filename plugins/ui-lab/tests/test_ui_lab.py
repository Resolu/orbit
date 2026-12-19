"""Tests of the ``ui-lab`` reference plugin.

Two layers:

- **unit** tests of the descriptor and of the plugin state, importing only the
  plugin package (no Core module, ARCH-002);
- one **integration** test driving a real Core process over its loopback HTTP
  API (folder copy → watcher validation → Active → views served → action →
  configuration write → deactivate). It never imports a Core module.

Run from the repository root:

    uv run pytest plugins/ui-lab/tests -q --no-cov
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest

PLUGIN_ID = "ui-lab"
PLUGIN_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = PLUGIN_DIR.parents[1]
_WAIT_SECONDS = 60.0

if str(PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR))

from ui_lab_plugin.plugin import UiLabPlugin  # noqa: E402

# --------------------------------------------------------------------- unit ---


class TestDescriptor:
    """The published descriptor is a closed, self-contained v2 document."""

    def test_it_is_a_v2_document_with_the_expected_nodes(self) -> None:
        descriptor = UiLabPlugin()._overview_descriptor()
        assert descriptor["format"] == "orbit.view/2"
        assert descriptor["view_id"] == "ui-lab.overview"
        assert "revision" not in descriptor  # a Core field, never plugin-provided
        root = descriptor["root"]
        types = {child["type"] for child in root["children"] if isinstance(child, dict)}
        assert {"Text", "Columns", "Tabs", "Button"} <= types
        column_children = root["children"][1]["children"]
        assert {child["type"] for child in column_children} == {"Metric Card", "Chart"}
        tabs = root["children"][2]
        assert {item["id"] for item in tabs["items"]} == {"advice", "settings"}

    def test_markdown_is_a_catalogue_key_never_free_html(self) -> None:
        descriptor = UiLabPlugin()._overview_descriptor()
        markdown = descriptor["root"]["children"][2]["items"][0]["children"][0]
        assert markdown["type"] == "Markdown"
        assert set(markdown["text"]) == {"key"}

    def test_the_increment_action_mutates_state_and_the_trend(self) -> None:
        plugin = UiLabPlugin()
        plugin._record(plugin._counter + 1)
        assert plugin._counter == 1
        assert plugin._trend[-1] == 1

    def test_the_web_assets_have_no_third_party_dependency(self) -> None:
        """T14: every script/style source is a relative plugin asset."""
        root = PLUGIN_DIR / "ui"
        html = (root / "index.html").read_text(encoding="utf-8")
        assert html.count("__orbit__/bridge.js") == 1
        for source in ("app.js", "app.css", "index.html"):
            text = (root / source).read_text(encoding="utf-8")
            assert "http://" not in text
            assert "https://" not in text
            assert "cdn" not in text.lower()
        assert "import " not in (root / "app.js").read_text(encoding="utf-8")


# -------------------------------------------------------------- integration ---


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait(client: httpx.Client, path: str, predicate: Any, timeout: float = _WAIT_SECONDS) -> Any:
    deadline = time.monotonic() + timeout
    last: Any = None
    while time.monotonic() < deadline:
        try:
            response = client.get(path)
            last = response.json()
            if predicate(last):
                return last
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(0.2)
    raise AssertionError(f"condition not reached in time (last response: {last!r})")


@pytest.mark.integration
def test_ui_lab_installs_activates_serves_acts_and_configures(tmp_path: Path) -> None:
    home = tmp_path / "home"
    plugins_dir = home / "plugins"
    plugins_dir.mkdir(parents=True)
    shutil.copytree(
        PLUGIN_DIR,
        plugins_dir / PLUGIN_ID,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".orbit", "tests"),
    )
    port = _free_port()
    (home / "config").mkdir()
    (home / "config" / "orbit.toml").write_text(f"[server]\nport = {port}\n", encoding="utf-8")
    log_path = tmp_path / "core.log"
    environment = {**os.environ, "ORBIT_HOME": str(home)}
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "orbit.core.cli", "start"],
            cwd=REPO_ROOT,
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    base = f"http://127.0.0.1:{port}"
    try:
        token_path = home / "state" / "loopback-token"
        deadline = time.monotonic() + _WAIT_SECONDS
        while not token_path.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        assert token_path.exists(), "the Core did not create its loopback token"
        headers = {"Authorization": f"Bearer {token_path.read_text(encoding='utf-8').strip()}"}
        with httpx.Client(base_url=base, headers=headers, timeout=15.0) as client:
            _wait(
                client,
                f"/api/core/plugins/{PLUGIN_ID}",
                lambda body: body.get("state") == "active",
            )

            navigation = _wait(
                client,
                "/api/core/navigation",
                lambda body: any(
                    view.get("view_id") == "ui-lab.console" for view in body.get("views", [])
                ),
            )
            renderers = {view["view_id"]: view.get("renderer") for view in navigation["views"]}
            assert renderers["ui-lab.overview"] == "declarative"
            assert renderers["ui-lab.console"] == "web"

            descriptor = client.get(f"/api/plugins/{PLUGIN_ID}/ui/views/overview/descriptor")
            assert descriptor.status_code == 200
            body = descriptor.json()
            assert body["format"] == "orbit.view/2"
            assert body["revision"] == 1

            invocation_id = str(uuid4())
            invoked = client.post(
                f"/api/plugins/{PLUGIN_ID}/ui/invoke",
                json={
                    "view_id": "ui-lab.overview",
                    "action": "increment",
                    "invocation_id": invocation_id,
                    "args": {},
                },
            )
            assert invoked.status_code == 200, invoked.text
            assert invoked.json()["status"] == "completed"
            refreshed = client.get(f"/api/plugins/{PLUGIN_ID}/ui/views/overview/descriptor").json()
            assert refreshed["state"]["counter"] == 1
            assert refreshed["revision"] == 2

            grant = client.post(
                "/api/core/permissions/grants",
                json={
                    "consumer": f"plugin:{PLUGIN_ID}",
                    "capability": f"config:write:{PLUGIN_ID}",
                    "reason": "ui-lab integration test",
                },
            )
            assert grant.status_code in (200, 201), grant.text

            config = client.get(f"/api/core/plugins/{PLUGIN_ID}/config").json()
            saved = client.put(
                f"/api/core/plugins/{PLUGIN_ID}/config",
                json={
                    "patch": {"greeting": "Configured by the test"},
                    "if_revision": config["revision"],
                },
            )
            assert saved.status_code == 200, saved.text
            reloaded = client.get(f"/api/core/plugins/{PLUGIN_ID}/config").json()
            assert reloaded["config"]["greeting"] == "Configured by the test"

            deactivated = client.post(f"/api/core/plugins/{PLUGIN_ID}/deactivate")
            assert deactivated.status_code == 202
            _wait(
                client,
                f"/api/core/plugins/{PLUGIN_ID}",
                lambda body: body.get("state") == "disabled",
            )
    finally:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:  # pragma: no cover - defensive
            process.kill()
            process.wait(timeout=10)
