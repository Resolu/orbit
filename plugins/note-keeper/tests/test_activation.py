"""Installation and activation check of the ``note-keeper`` plugin.

This is the plugin's own test (the Core never runs it). It drives a **real
Core process** over its loopback HTTP API, without importing any Core module
(ARCH-002: plugin-side code only speaks to ``orbit.sdk``; the test speaks
HTTP):

    folder copy → watcher validation → Installed → Active
    → view registered → deactivate → Disabled

Run it from the repository root:

    uv run pytest plugins/note-keeper/tests/test_activation.py -q --no-cov
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.integration

PLUGIN_ID = "note-keeper"
PLUGIN_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = PLUGIN_DIR.parents[1]
_WAIT_SECONDS = 40.0


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_http(url: str, headers: dict[str, str], predicate, timeout: float = _WAIT_SECONDS):
    deadline = time.monotonic() + timeout
    last: Any = None
    while time.monotonic() < deadline:
        try:
            request = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(request, timeout=2) as response:
                last = json.loads(response.read().decode("utf-8"))
            if predicate(last):
                return last
        except (urllib.error.URLError, ConnectionError, TimeoutError, json.JSONDecodeError):
            pass
        time.sleep(0.2)
    raise AssertionError(f"condition not reached in time (last response: {last!r})")


def test_note_keeper_installs_activates_and_exposes_its_view(tmp_path: Path) -> None:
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

        listing = _wait_http(
            f"{base}/api/core/plugins",
            headers,
            lambda body: any(
                item["plugin_id"] == PLUGIN_ID and item["state"] == "active"
                for item in body.get("items", [])
            ),
        )
        assert listing["items"][0]["state"] == "active"

        detail = _wait_http(
            f"{base}/api/core/plugins/{PLUGIN_ID}",
            headers,
            lambda body: body.get("state") == "active",
        )
        assert f"ui.view.{PLUGIN_ID}.notes" in detail["active_registrations"]

        # Deactivate through the same administration API.
        request = urllib.request.Request(
            f"{base}/api/core/plugins/{PLUGIN_ID}/deactivate",
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            assert response.status == 202
        _wait_http(
            f"{base}/api/core/plugins/{PLUGIN_ID}",
            headers,
            lambda body: body.get("state") == "disabled",
        )
    finally:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:  # pragma: no cover - defensive
            process.kill()
