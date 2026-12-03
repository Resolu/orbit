"""Vertical-slice E2E — the reference journey of `prompts/README.md` §6
(prompt 04-08), driven by a real browser (Playwright Chromium) against a
**real Core process** and the UI Host dev server.

The tests run in definition order and share the module-scoped environment
(``tests/e2e/conftest.py``): the journey is a stateful scenario (the
deactivation of step 5 must still be in force at the restart of step 6).

Covered here:

- the six steps of the journey (démarrage → découverte → chargement →
  intégration UI → désactivation → redémarrage), with explicit assertions;
- the palette path to the plugin view (CUI-308);
- the **live removal** (CUI-504/CUI-1505) with a **second actor**: the
  deactivation is issued through the admin API while the browser stays on
  the plugin page — the UI can never have caused it;
- LC-007 (disable survives a real process restart) and LC-008 (the plugin
  data space survives deactivation).

Not covered here (by design, phases 05+): permissions, tools, MCP, plugin
API gateway, notifications. See the manual validation procedure and the
compte rendu for the exact scope of the slice.
"""

from __future__ import annotations

from typing import Any

import pytest
from playwright.sync_api import expect as playwright_expect
from slice_harness import SliceEnvironment, make_slice_home

pytestmark = pytest.mark.e2e

SIDEBAR_ITEM = '[data-nav-section="plugins"] .sidebar-item__label'


def _sidebar_labels(page: Any) -> list[str]:
    return page.locator(SIDEBAR_ITEM).all_inner_texts()


@pytest.fixture(scope="module")
def slice_env(tmp_path_factory: pytest.TempPathFactory) -> Any:
    """Module-scoped slice environment (real Core + UI dev server)."""
    home, plugins_dir = make_slice_home(tmp_path_factory.mktemp("slice-journey"))
    env = SliceEnvironment(home, plugins_dir)
    env.up()
    yield env
    env.down()


@pytest.fixture(scope="module")
def slice_page(slice_env: SliceEnvironment) -> Any:
    """One Chromium page for the whole module (journey continuity)."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        yield page
        context.close()
        browser.close()


class TestJourneyStep1Demarrage:
    """Démarrage — Core up, components initialised, plugins searched."""

    def test_core_answers_health_with_components(self, slice_env: Any) -> None:
        with slice_env.core.client() as client:
            response = client.get("/api/core/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "running"
        component_states = {c["name"]: c["state"] for c in body["components"]}
        assert component_states, "the bootstrap must report its components"
        assert all(state == "running" for state in component_states.values())
        assert body["plugin_total"] >= 1

    def test_ui_shows_the_dashboard_shell(self, slice_env: Any, slice_page: Any) -> None:
        slice_page.goto(f"{slice_env.vite.url}/dashboard")
        slice_page.wait_for_selector(".orbit-shell", timeout=20000)
        assert slice_page.locator("header").count() >= 1
        assert slice_page.locator("nav.sidebar-frame").count() == 1
        # The dashboard metric cards render (DASH-002) with the plugins card.
        assert slice_page.locator('[data-page="dashboard"], main').first.inner_text() != ""


class TestJourneyStep2Decouverte:
    """Découverte — hello-world found in plugins/, manifest validated,
    registered (auto-activate default: it then activates)."""

    def test_hello_world_is_registered_and_active(self, slice_env: Any) -> None:
        state = slice_env.core.wait_plugin_state("hello-world", ("active",), timeout=10.0)
        assert state == "active"
        with slice_env.core.client() as client:
            detail = client.get("/api/core/plugins/hello-world").json()
        # Découverte ≠ autorisation (ARCH-004): registration metadata only.
        assert detail["plugin_id"] == "hello-world"
        assert detail["version"] == "0.1.0"
        assert detail["cause"] is None

    def test_manifest_validation_rejects_a_corrupted_plugin(self, slice_env: Any) -> None:
        """Failure case: a corrupted manifest → InstalledInvalid with a
        cause, never activated (arch. 08 §8)."""
        broken = slice_env.core.plugins_dir / "broken-plugin"
        broken.mkdir(exist_ok=True)
        (broken / "orbit.plugin.yaml").write_text(
            "apiVersion: 1\nid: [unclosed\n", encoding="utf-8"
        )
        try:
            state = slice_env.core.wait_plugin_state(
                "broken-plugin", ("installed_invalid",), timeout=30.0
            )
            assert state == "installed_invalid"
            with slice_env.core.client() as client:
                detail = client.get("/api/core/plugins/broken-plugin").json()
            assert detail["state"] == "installed_invalid"
            assert detail["cause"], "the readable cause must be exposed (CUI-510)"
            assert detail["views"] == []
        finally:
            import shutil

            shutil.rmtree(broken, ignore_errors=True)
            # LC-008: the folder removal keeps the data space — the registry
            # ends in `uninstalled_data` (never a silent purge).
            slice_env.core.wait_plugin_state(
                "broken-plugin", ("absent", "uninstalled_data"), timeout=30.0
            )


class TestJourneyStep3Chargement:
    """Chargement — on_initialize/on_start executed, state tracked (LC-004)."""

    def test_state_transitions_are_tracked_and_published(self, slice_env: Any) -> None:
        state = slice_env.core.wait_plugin_state("hello-world", ("active",), timeout=10.0)
        assert state == "active"
        with slice_env.core.client() as client:
            detail = client.get("/api/core/plugins/hello-world").json()
        # LC-004: the state changes are persisted in the registry (the GET
        # reads the registry, never a cache) and traced in the diagnostics.
        assert detail["state"] == "active"
        recent = " ".join(str(event) for event in detail["recent_events"])
        assert "hello-world" in recent
        # The plugin really executed on_start: its storage was written.
        assert detail["data"]["data_dir_exists"] is True
        assert detail["data"]["size_bytes"] > 0


class TestJourneyStep4IntegrationUi:
    """Intégration UI — page registered, in the sidebar, openable, in the
    palette index (CUI-308)."""

    def test_view_is_in_the_sidebar_under_plugins(self, slice_env: Any, slice_page: Any) -> None:
        slice_page.goto(f"{slice_env.vite.url}/dashboard")
        slice_page.wait_for_selector(SIDEBAR_ITEM, timeout=20000)
        assert "Hello World" in _sidebar_labels(slice_page)

    def test_view_is_indexed_in_the_command_palette(self, slice_env: Any, slice_page: Any) -> None:
        slice_page.keyboard.press("Control+k")
        slice_page.wait_for_selector('[data-testid="command-palette"]', timeout=10000)
        slice_page.keyboard.type("Hello")
        results = slice_page.locator('[data-testid="command-palette"]').inner_text()
        assert "Hello World" in results
        slice_page.keyboard.press("Escape")

    def test_view_opens_and_renders_the_descriptor(self, slice_env: Any, slice_page: Any) -> None:
        slice_page.goto(f"{slice_env.vite.url}/plugins/hello-world/main")
        # The shadow-DOM view renders the descriptor bindings (state served
        # by the Core from the plugin data). The mount is asynchronous
        # (descriptor GET + Shadow DOM): the expect() helpers retry, and —
        # unlike `inner_text()` — they pierce the open shadow root.
        main_text = slice_page.locator("main")
        playwright_expect(main_text).to_contain_text("Hello World", timeout=20000)
        playwright_expect(main_text).to_contain_text("Hello from Orbit!")
        playwright_expect(main_text).to_contain_text("Activations")
        # No rendering error boundary took over (CUI-1508 confinement).
        playwright_expect(main_text).not_to_contain_text("could not be rendered")


class TestJourneyStep5Desactivation:
    """Désactivation — full lifecycle, page removed from navigation live
    (CUI-504), direct route shows the replacement screen (CUI-1505)."""

    def test_deactivate_from_the_plugin_detail_page(self, slice_env: Any, slice_page: Any) -> None:
        slice_page.goto(f"{slice_env.vite.url}/plugins/hello-world")
        slice_page.wait_for_selector('[data-page="plugin-detail"]', timeout=20000)
        # CUI-503: the lifecycle actions live in the "More actions" menu.
        slice_page.get_by_role("button", name="More actions").click()
        slice_page.get_by_role("menuitem", name="Deactivate").click()
        # The API answers 202; the transition is observed through the state.
        assert slice_env.core.wait_plugin_state("hello-world", ("disabled",), timeout=30.0) == (
            "disabled"
        )

    def test_page_disappears_from_navigation_and_palette(
        self, slice_env: Any, slice_page: Any
    ) -> None:
        # CUI-504: the sidebar and the palette index lose the page in live,
        # without any reload of the page the user is on.
        slice_page.wait_for_timeout(1500)
        assert "Hello World" not in _sidebar_labels(slice_page)
        slice_page.keyboard.press("Control+k")
        slice_page.wait_for_selector('[data-testid="command-palette"]', timeout=10000)
        slice_page.keyboard.type("Hello")
        results = slice_page.locator('[data-testid="command-palette"]').inner_text()
        assert "Hello World" not in results
        slice_page.keyboard.press("Escape")

    def test_direct_route_shows_the_replacement_screen(
        self, slice_env: Any, slice_page: Any
    ) -> None:
        slice_page.goto(f"{slice_env.vite.url}/plugins/hello-world/main")
        slice_page.wait_for_timeout(1500)
        content = slice_page.locator("main").inner_text()
        # CUI-1505 replacement screen: explicit, with recovery actions.
        assert "disabled" in content.lower()
        assert "Dashboard" in content or "plugins" in content.lower()


class TestLiveRemovalSecondActor:
    """Retrait en direct (CUI-504/CUI-1505) with a second actor: the
    deactivation is issued by the admin API while the browser is inside
    the plugin page. The UI reacts to the `ui.navigation.changed` and
    `plugin.<id>.state.changed` events — never to a local action."""

    def test_banner_and_recovery_while_the_page_is_open(
        self, slice_env: Any, slice_page: Any
    ) -> None:
        # Second actor reactivates the plugin (API side, no browser).
        with slice_env.core.client() as client:
            response = client.post("/api/core/plugins/hello-world/activate")
        assert response.status_code == 202
        assert slice_env.core.wait_plugin_state("hello-world", ("active",), timeout=30.0)
        # 03-06 §7: a plugin (re)publishes its descriptor at Initialize. In
        # this slice the harness plays the operator: the Core dropped the
        # descriptor at deactivation (03-06 §7 retrait), so it is
        # re-published here before the view is consulted again.
        slice_env.core.publish_hello_descriptor()
        # The live event re-adds the sidebar entry (CUI-504, réactivation).
        slice_page.wait_for_timeout(1500)

        slice_page.goto(f"{slice_env.vite.url}/plugins/hello-world/main")
        main_text = slice_page.locator("main")
        playwright_expect(main_text).to_contain_text("Hello from Orbit!", timeout=20000)

        # The second actor deactivates **while the page is displayed**.
        with slice_env.core.client() as client:
            response = client.post("/api/core/plugins/hello-world/deactivate")
        assert response.status_code == 202
        assert slice_env.core.wait_plugin_state("hello-world", ("disabled",), timeout=30.0)

        # CUI-1505: banner + proposed redirection, never a frozen shell.
        slice_page.wait_for_selector(".plugin-view-banner", timeout=15000)
        banner = slice_page.locator(".plugin-view-banner").inner_text()
        assert "was deactivated" in banner.lower()
        # The shell stays interactive: the user can still navigate.
        slice_page.get_by_role("button", name="Back to Dashboard").click()
        slice_page.wait_for_selector(".orbit-shell", timeout=10000)
        assert slice_page.locator("nav.sidebar-frame").count() == 1
        assert "Hello World" not in _sidebar_labels(slice_page)


class TestJourneyStep6Redemarrage:
    """Redémarrage — a **real process restart**; LC-007 (Disabled is
    persisted, no auto-start) and LC-008 (data kept); no ghost view."""

    def test_plugin_stays_disabled_after_a_real_restart(self, slice_env: Any) -> None:
        assert slice_env.core.plugin_state("hello-world") == "disabled"
        slice_env.core.restart()  # true SIGTERM + fresh process (02-02 persistence)
        state = slice_env.core.wait_plugin_state(
            "hello-world", ("disabled", "active", "installed"), timeout=60.0
        )
        # LC-007: the disabled state is persisted — the plugin is NOT
        # reloaded automatically even though its folder is still there.
        assert state == "disabled"

    def test_plugin_data_survive_the_restart(self, slice_env: Any) -> None:
        """LC-008: the data written at Start are still there (read at the
        detail of the plugin, zone Données)."""
        with slice_env.core.client() as client:
            detail = client.get("/api/core/plugins/hello-world").json()
        assert detail["data"]["data_dir_exists"] is True
        assert detail["data"]["size_bytes"] > 0

    def test_no_ghost_view_after_restart(self, slice_env: Any, slice_page: Any) -> None:
        slice_page.goto(f"{slice_env.vite.url}/dashboard")
        slice_page.wait_for_selector(".orbit-shell", timeout=20000)
        slice_page.wait_for_timeout(2000)
        # The disabled plugin exposes no view: the sidebar (and the
        # navigation snapshot) stay coherent (no ghost entry).
        assert "Hello World" not in _sidebar_labels(slice_page)
        with slice_env.core.client() as client:
            snapshot = client.get("/api/core/navigation").json()
        assert snapshot["views"] == []
        assert snapshot["plugins"]["hello-world"] == "disabled"

    def test_plugin_can_be_reactivated_after_restart(self, slice_env: Any) -> None:
        """Activation ≠ installation (LC-007): an installed+disabled plugin
        can be activated again; its data are re-associated."""
        with slice_env.core.client() as client:
            response = client.post("/api/core/plugins/hello-world/activate")
        assert response.status_code == 202
        assert slice_env.core.wait_plugin_state("hello-world", ("active",), timeout=30.0)
        with slice_env.core.client() as client:
            detail = client.get("/api/core/plugins/hello-world").json()
        assert detail["data"]["data_dir_exists"] is True
