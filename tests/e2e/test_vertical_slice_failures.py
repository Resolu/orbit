"""Vertical-slice E2E — the failure cases of prompt 04-08 §8.

Each test drives a **dedicated, real environment** (fresh temporary Orbit
home, real Core subprocess) so the failure scenarios cannot pollute the
reference journey of ``test_vertical_slice_journey.py``:

- **redémarrage pendant que le plugin est Disabled** — aucun auto-start
  (LC-007) ;
- **désinstallation puis réactivation du dossier** — état reconstruit
  proprement, données conservées (LC-008) ;
- **perte du Core API pendant la slice** — bandeau offline puis reprise ;
- **``on_stop`` lent** — timeout → arrêt forcé, état stable (LC-003).

The Core API loss case needs the UI Host (browser); the three others are
API/process level only — a lost API cannot be observed through it.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import expect as playwright_expect
from slice_harness import SliceEnvironment, make_slice_home

pytestmark = pytest.mark.e2e

#: ``on_stop`` of the slow plugin sleeps far beyond the per-plugin override.
SLOW_STOP_PLUGIN_ID = "slow-stop"

SLOW_STOP_MANIFEST = """\
apiVersion: 1
id: slow-stop
name: Slow Stop
version: 0.1.0
description: Failure-case plugin whose on_stop exceeds the stop timeout.
orbit:
  min: "0.1.0"
sdk:
  min: "1.0.0"
entry:
  module: plugin
  factory: create_plugin
"""

SLOW_STOP_PLUGIN_PY = '''\
"""Failure-case plugin: ``on_stop`` never completes in time (LC-003)."""

from __future__ import annotations

import asyncio


class SlowStopPlugin:
    async def on_initialize(self, ctx: object) -> None:
        return None

    async def on_start(self, ctx: object) -> None:
        return None

    async def on_stop(self, ctx: object) -> None:
        await asyncio.sleep(30)


def create_plugin() -> SlowStopPlugin:
    return SlowStopPlugin()
'''


def _environment(
    tmp_path: Path,
    *,
    with_vite: bool = False,
    config_extra: str = "",
    slow_stop: bool = False,
) -> Any:
    """A fresh real environment for one failure case."""
    home, plugins_dir = make_slice_home(tmp_path)
    if slow_stop:
        plugin_dir = plugins_dir / SLOW_STOP_PLUGIN_ID
        plugin_dir.mkdir()
        (plugin_dir / "orbit.plugin.yaml").write_text(SLOW_STOP_MANIFEST, encoding="utf-8")
        (plugin_dir / "plugin.py").write_text(SLOW_STOP_PLUGIN_PY, encoding="utf-8")
    env = SliceEnvironment(home, plugins_dir)
    env.core.start(config_extra=config_extra)
    env.core.wait_plugin_state("hello-world", ("active",), timeout=60.0)
    if slow_stop:
        env.core.wait_plugin_state(SLOW_STOP_PLUGIN_ID, ("active",), timeout=60.0)
    if with_vite:
        env.core.publish_hello_descriptor()
        env.vite.start()
    return env


class TestRestartWhileDisabled:
    """Redémarrage pendant que le plugin est Disabled — aucun auto-start."""

    def test_restart_keeps_the_plugin_disabled(self, tmp_path: Path) -> None:
        env = _environment(tmp_path)
        try:
            with env.core.client() as client:
                response = client.post("/api/core/plugins/hello-world/deactivate")
            assert response.status_code == 202
            assert env.core.wait_plugin_state("hello-world", ("disabled",), timeout=30.0) == (
                "disabled"
            )

            env.core.restart()  # a real process restart (LC-007)

            # LC-007: Disabled is a persisted state — the plugin is NOT
            # reloaded automatically even though its folder is still there.
            state = env.core.wait_plugin_state(
                "hello-world", ("disabled", "active", "installed"), timeout=60.0
            )
            assert state == "disabled"
        finally:
            env.down()


class TestUninstallThenFolderRestored:
    """Désinstallation puis réactivation du dossier — reconstruction propre."""

    def test_folder_restored_rebuilds_and_keeps_data(self, tmp_path: Path) -> None:
        env = _environment(tmp_path)
        try:
            with env.core.client() as client:
                detail = client.get("/api/core/plugins/hello-world").json()
            assert detail["data"]["data_dir_exists"] is True
            assert detail["data"]["size_bytes"] > 0

            with env.core.client() as client:
                response = client.post("/api/core/plugins/hello-world/uninstall")
            assert response.status_code == 202
            # LC-008: the uninstall leaves the registry in a stable terminal
            # state; the data space is kept (no purge requested).
            state = env.core.wait_plugin_state(
                "hello-world", ("absent", "uninstalled_data"), timeout=30.0
            )
            assert state in ("absent", "uninstalled_data")

            # Second actor: the plugin folder reappears on disk.
            shutil.copytree(
                Path(__file__).resolve().parents[2] / "examples" / "hello-world",
                env.core.plugins_dir / "hello-world",
                ignore=shutil.ignore_patterns("__pycache__"),
            )
            # The watcher revalidates it and — auto_activate — recharges it.
            assert env.core.wait_plugin_state("hello-world", ("active",), timeout=60.0) == "active"

            # The data space is re-associated, not recreated empty (LC-008).
            with env.core.client() as client:
                detail = client.get("/api/core/plugins/hello-world").json()
            assert detail["data"]["data_dir_exists"] is True
            assert detail["data"]["size_bytes"] > 0
        finally:
            env.down()


class TestSlowOnStop:
    """``on_stop`` lent — timeout → arrêt forcé, état stable (LC-003)."""

    def test_deactivate_forces_the_stop_and_stays_stable(self, tmp_path: Path) -> None:
        env = _environment(
            tmp_path,
            slow_stop=True,
            config_extra=("\n[plugins.overrides.slow-stop]\nstop_timeout_seconds = 1.0\n"),
        )
        try:
            assert env.core.wait_plugin_state(SLOW_STOP_PLUGIN_ID, ("active",), timeout=60.0)

            with env.core.client() as client:
                response = client.post(f"/api/core/plugins/{SLOW_STOP_PLUGIN_ID}/deactivate")
            assert response.status_code == 202

            # LC-003: the grace timeout fires, the stop is forced, and the
            # registry lands on a STABLE state (deactivation keeps Disabled
            # even when on_stop had to be forced — arch. 06 §3.4).
            state = env.core.wait_plugin_state(
                SLOW_STOP_PLUGIN_ID, ("disabled", "failed"), timeout=60.0
            )
            assert state in ("disabled", "failed")

            # The journal records the forced stop (incident, graceful=false).
            log = (env.core.home / "core-e2e.log").read_text(errors="replace")
            assert "forced" in log.lower()

            # The Core itself stays healthy and operational.
            with env.core.client() as client:
                health = client.get("/api/core/health").json()
            assert health["status"] == "running"

            # The system remains usable: the plugin can be activated again.
            with env.core.client() as client:
                response = client.post(f"/api/core/plugins/{SLOW_STOP_PLUGIN_ID}/activate")
            assert response.status_code == 202
            assert env.core.wait_plugin_state(SLOW_STOP_PLUGIN_ID, ("active",), timeout=60.0)
        finally:
            env.down()


class TestCoreApiLoss:
    """Perte du Core API pendant la slice — bandeau offline, puis reprise."""

    def test_offline_banner_appears_then_disappears(self, tmp_path: Path) -> None:
        env = _environment(tmp_path, with_vite=True)
        try:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                context = browser.new_context(viewport={"width": 1440, "height": 900})
                page = context.new_page()
                page.goto(f"{env.vite.url}/dashboard")
                page.wait_for_selector(".orbit-shell", timeout=20000)
                playwright_expect(page.locator(".transverse-banner--offline")).to_have_count(0)

                # The Core API disappears (real process stop, second actor).
                env.core.stop()
                page.reload()
                page.wait_for_selector(".orbit-shell", timeout=20000)
                banner = page.locator(".transverse-banner--offline")
                playwright_expect(banner).to_be_visible(timeout=20000)
                assert "Offline" in banner.inner_text()

                # The Core comes back — the banner is gone after a reload.
                env.core.start()
                page.reload()
                page.wait_for_selector(".orbit-shell", timeout=20000)
                playwright_expect(page.locator(".transverse-banner--offline")).to_have_count(
                    0, timeout=20000
                )
                context.close()
                browser.close()
        finally:
            env.down()
