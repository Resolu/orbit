"""Recovery after an abrupt stop (prompt 12-02, arch. 06 §1.2, LC-003/LC-004).

A real Core process is started on an isolated Orbit home, a plugin is
installed and active, a grant is created, a notification is persisted and a
plugin data file is written. The process is then killed with ``SIGKILL`` (no
shutdown, no cleanup) and a second Core starts on the same home: the state
must be coherent again (no residual transient state), the grant, the
notification and the plugin data must survive, and the plugin must be usable.

Every assertion runs on a per-test temporary home: the test is re-executable.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from orbit.core.app import OrbitApp
from orbit.core.notifications.center import NotificationCenter
from orbit.core.paths import resolve_orbit_paths
from orbit.core.permissions.authorization import AuthorizationRegistry
from orbit.core.plugins.registry.registry import PluginRegistry
from orbit.core.plugins.registry.states import TRANSIENT_STATES, PluginState

pytestmark = [pytest.mark.e2e, pytest.mark.recovery, pytest.mark.slow]

REPO_ROOT = Path(__file__).resolve().parents[2]
HELLO_WORLD = REPO_ROOT / "examples" / "hello-world"
GRANT_ID_KEY = "grant_id"
NOTIFICATION_ID_KEY = "notification_id"

_CHILD_SCRIPT = r"""
import json
import os
import time
from pathlib import Path

from orbit.core.app import OrbitApp
from orbit.core.notifications.center import NotificationCenter
from orbit.core.paths import resolve_orbit_paths
from orbit.core.permissions.authorization import AuthorizationRegistry, GrantRequest
from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.plugins.registry.registry import PluginRegistry

home = Path(os.environ["ORBIT_HOME"])
app = OrbitApp(resolve_orbit_paths(), overrides={"server": {"port": int(os.environ["PROBE_PORT"])}})
import asyncio

async def main():
    await app.start()
    registry = app.registry.get(PluginRegistry)
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        record = registry.get("hello-world")
        if record is not None and record.state.value == "active":
            break
        await asyncio.sleep(0.1)
    else:
        raise SystemExit("hello-world never became active")

    grant = app.registry.get(AuthorizationRegistry).grant(
        GrantRequest(
            consumer="plugin:recovery-probe",
            capability=parse_capability_ref("generic:hello-world:probe@1"),
            granted_by="user",
            reason="recovery probe",
        )
    )
    notification = app.registry.get(NotificationCenter).emit(
        source="core", title="Recovery probe", body="persisted across a crash"
    )
    data_dir = home / "data" / "plugins" / "hello-world"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "recovery-probe.txt").write_text("plugin data survives", encoding="utf-8")
    (home / "recovery-probe.json").write_text(
        json.dumps({"grant_id": grant.grant_id, "notification_id": notification.id}),
        encoding="utf-8",
    )
    print("PROBE-READY", flush=True)
    # Abrupt stop: no app.stop(), no cleanup, no flush of the lifecycle.
    os._exit(9)

asyncio.run(main())
"""


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


async def _start_app(home: Path) -> OrbitApp:
    app = OrbitApp(resolve_orbit_paths(), overrides={"server": {"port": _free_port()}})
    await app.start()
    return app


async def _wait_for_state(registry: PluginRegistry, plugin_id: str, state: PluginState) -> None:
    import asyncio

    for _ in range(600):
        record = registry.get(plugin_id)
        if record is not None and record.state is state:
            return
        await asyncio.sleep(0.1)
    raise AssertionError(f"{plugin_id} never reached {state}")


async def test_crash_then_restart_keeps_a_coherent_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "orbit-home"
    plugins_dir = home / "plugins"
    plugins_dir.mkdir(parents=True)
    shutil.copytree(
        HELLO_WORLD,
        plugins_dir / "hello-world",
        ignore=shutil.ignore_patterns("__pycache__", ".orbit", "*.pyc"),
    )
    monkeypatch.setenv("ORBIT_HOME", str(home))
    monkeypatch.delenv("ORBIT_PLUGINS_DIR", raising=False)

    env = dict(os.environ)
    env["ORBIT_HOME"] = str(home)
    env["ORBIT_PLUGINS_DIR"] = str(plugins_dir)
    env["PROBE_PORT"] = str(_free_port())
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    completed = subprocess.run(
        [sys.executable, "-c", _CHILD_SCRIPT],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert completed.returncode == 9, completed.stderr
    assert "PROBE-READY" in completed.stdout
    probe = json.loads((home / "recovery-probe.json").read_text(encoding="utf-8"))

    app = await _start_app(home)
    try:
        registry = app.registry.get(PluginRegistry)
        await _wait_for_state(registry, "hello-world", PluginState.ACTIVE)
        record = registry.get("hello-world")
        assert record is not None
        assert record.state not in TRANSIENT_STATES

        # The grant survived the crash and is still effective.
        grant = app.registry.get(AuthorizationRegistry).get(probe[GRANT_ID_KEY])
        assert grant.grant_id == probe[GRANT_ID_KEY]
        assert grant.state.value == "active"

        # The notification survived.
        notification = app.registry.get(NotificationCenter).get(probe[NOTIFICATION_ID_KEY])
        assert notification.title == "Recovery probe"

        # The plugin data directory is intact.
        data_file = home / "data" / "plugins" / "hello-world" / "recovery-probe.txt"
        assert data_file.read_text(encoding="utf-8") == "plugin data survives"
    finally:
        await app.stop()
