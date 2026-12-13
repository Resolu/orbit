"""E2E MCP page (prompt 08-03) — real Core + Vite + Chromium.

Proves the journeys of ui 10 against a real stack:

- navigation from the sidebar and the strict separation of the two roles
  (CUI-1001: exposure table vs external servers table);
- two external sessions rendered with their Connection Status
  (CONN-001..003), then a confirmed **Stop session** leaving the row visible
  as ``disconnected`` with a stale notice (CUI-1002/CUI-1004);
- the secret envelope: environment variable names and dates only, never a
  value (CUI-1003);
- the confirmed revocation of an ``mcp-client`` grant (OQ-05/CUI-1006);
- the WebSocket loss freezing the view as stale without clearing it
  (CONN-002).

Test order matters: the stop test runs last because the session is gone for
good after it.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import expect as playwright_expect
from slice_harness import SliceEnvironment, make_slice_home

pytestmark = pytest.mark.e2e

REPO_ROOT = Path(__file__).resolve().parents[2]
MCP_PROVIDER = REPO_ROOT / "tests" / "fixtures" / "mcp_provider"
TOOL_REF = "mcp:mcp-provider:tool.echo@1"

SECRET_VALUE = "super-secret-e2e-value"


@pytest.fixture(scope="module")
def mcp_env(tmp_path_factory: pytest.TempPathFactory) -> Any:
    home, plugins_dir = make_slice_home(tmp_path_factory.mktemp("mcp-e2e"))
    shutil.copytree(
        MCP_PROVIDER,
        plugins_dir / "mcp-provider",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    env = SliceEnvironment(home, plugins_dir)
    env.up(with_descriptor=False)
    env.core.wait_plugin_state("mcp-provider", ("active",), timeout=60.0)
    # The consumption grant is a human decision taken after the first
    # (refused) activation; a reactivation then opens the two sessions.
    with env.core.client() as client:
        response = client.post(
            "/api/core/permissions/grants",
            json={
                "consumer": "plugin:mcp-provider",
                "capability": "mcp:consume:external@1",
                "reason": "08-03 E2E",
            },
        )
        assert response.status_code in (200, 201), response.text
        response = client.post("/api/core/plugins/mcp-provider/deactivate")
        assert response.status_code == 202, response.text
    env.core.wait_plugin_state(
        "mcp-provider", ("disabled", "paused", "stopped", "installed"), timeout=60.0
    )
    with env.core.client() as client:
        response = client.post("/api/core/plugins/mcp-provider/activate")
        assert response.status_code == 202, response.text
    env.core.wait_plugin_state("mcp-provider", ("active",), timeout=60.0)
    yield env
    env.down()


@pytest.fixture(scope="module")
def empty_env(tmp_path_factory: pytest.TempPathFactory) -> Any:
    """A bare slice: hello-world exposes and consumes no MCP at all."""
    home, plugins_dir = make_slice_home(tmp_path_factory.mktemp("mcp-empty-e2e"))
    env = SliceEnvironment(home, plugins_dir)
    env.up(with_descriptor=False)
    yield env
    env.down()


@pytest.fixture()
def page() -> Any:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        yield page
        context.close()
        browser.close()


def _open_mcp(page: Any, env: SliceEnvironment) -> None:
    page.goto(f"{env.vite.url}/")
    page.locator('[data-nav-item="/mcp"] a').click()
    page.wait_for_selector('[data-page="mcp"]', timeout=30000)


def _tab(page: Any, name: str) -> None:
    page.get_by_role("radio", name=re.compile(name)).click()


def _server_row(page: Any, name: str) -> Any:
    return page.locator('[data-tab="servers"] tbody tr', has_text=name).first


def _grant_client(env: SliceEnvironment) -> None:
    with env.core.client() as client:
        existing = client.get("/api/core/permissions/grants").json()["items"]
        if any(grant["consumer"] == "mcp-client:claude-desktop" for grant in existing):
            return
        response = client.post(
            "/api/core/permissions/grants",
            json={
                "consumer": "mcp-client:claude-desktop",
                "capability": TOOL_REF,
                "reason": "08-03 E2E",
            },
        )
        assert response.status_code in (200, 201), response.text


class TestMcpPageE2E:
    def test_navigation_and_role_separation(self, mcp_env: SliceEnvironment, page: Any) -> None:
        _open_mcp(page, mcp_env)
        exposure = page.locator('[data-tab="exposure"]')
        playwright_expect(exposure).to_contain_text("mcp:mcp-provider", timeout=20000)
        # CUI-1001: the consumed server never appears in the exposure table.
        playwright_expect(exposure).not_to_contain_text("fake-alpha")
        exposure.locator("tbody tr button").first.click()
        playwright_expect(page.locator(".ds-side-panel")).to_contain_text(
            "Echoes a message through the MCP surface."
        )
        page.locator(".ds-side-panel").get_by_role("button", name="Close panel").click()
        _tab(page, "External servers")
        servers = page.locator('[data-tab="servers"]')
        playwright_expect(_server_row(page, "fake-alpha")).to_be_visible(timeout=20000)
        playwright_expect(_server_row(page, "fake-beta")).to_be_visible()
        playwright_expect(servers).to_contain_text("Connected")

    def test_keyboard_navigation_and_live_regions(
        self, mcp_env: SliceEnvironment, page: Any
    ) -> None:
        _open_mcp(page, mcp_env)
        # V-27: the segmented tabs follow the radiogroup keyboard pattern.
        page.get_by_role("radio", name=re.compile("Exposure")).focus()
        page.keyboard.press("ArrowRight")
        playwright_expect(
            page.get_by_role("radio", name=re.compile("External servers"))
        ).to_have_attribute("aria-checked", "true")
        # V-27: a table row opens its side panel with the keyboard…
        row_button = _server_row(page, "fake-alpha").locator("button").first
        row_button.focus()
        page.keyboard.press("Enter")
        panel = page.locator(".ds-side-panel")
        playwright_expect(panel).to_be_visible()
        # …and Escape closes it (focus/Escape cascade of the design system).
        page.keyboard.press("Escape")
        playwright_expect(panel).not_to_be_visible()
        # V-29: the connection state is an announced live region.
        playwright_expect(page.locator('.ds-connection[aria-live="polite"]')).to_be_visible()

    def test_connection_states_and_stale_after_stop(
        self, mcp_env: SliceEnvironment, page: Any
    ) -> None:
        _open_mcp(page, mcp_env)
        _tab(page, "External servers")
        playwright_expect(_server_row(page, "fake-alpha")).to_contain_text(
            "Connected", timeout=20000
        )
        # Open the detail and check the secret envelope before stopping.
        _server_row(page, "fake-alpha").locator("button").first.click()
        panel = page.locator(".ds-side-panel")
        playwright_expect(panel).to_contain_text("FAKE_TOKEN")
        playwright_expect(panel).not_to_contain_text(SECRET_VALUE)
        assert SECRET_VALUE not in page.content()

        # CUI-1004: no stop without the confirmation dialog.
        panel.get_by_role("button", name="Stop session").click()
        dialog = page.locator(".ds-dialog")
        playwright_expect(dialog).to_be_visible()
        playwright_expect(dialog).to_contain_text("mcp-provider")
        dialog.get_by_role("button", name="Stop session").click()

        # CUI-1002: the row stays, now disconnected, with a stale notice.
        playwright_expect(_server_row(page, "fake-alpha")).to_contain_text(
            "Disconnected", timeout=20000
        )
        playwright_expect(page.locator('[data-tab="servers"]')).to_contain_text(
            "Stopped session kept visible"
        )
        # The other session is untouched (one session per external server).
        playwright_expect(_server_row(page, "fake-beta")).to_contain_text("Connected")

    def test_client_revocation_is_confirmed(self, mcp_env: SliceEnvironment, page: Any) -> None:
        _grant_client(mcp_env)
        _open_mcp(page, mcp_env)
        page.get_by_role("button", name="Refresh").click()
        _tab(page, "Clients")
        row = page.locator('[data-tab="clients"] tbody tr', has_text="claude-desktop").first
        playwright_expect(row).to_be_visible(timeout=20000)
        row.get_by_role("button", name="Revoke").click()
        dialog = page.locator(".ds-dialog")
        playwright_expect(dialog).to_be_visible()
        dialog.get_by_role("button", name="Revoke").click()
        playwright_expect(row).to_contain_text("Revoked", timeout=20000)
        with mcp_env.core.client() as client:
            grants = client.get("/api/core/permissions/grants").json()["items"]
        assert all(
            grant["state"] == "revoked"
            for grant in grants
            if grant["consumer"] == "mcp-client:claude-desktop"
        )

    def test_websocket_loss_freezes_the_view(self, mcp_env: SliceEnvironment, page: Any) -> None:
        # Capture the administration WebSocket so the test can close it (a real
        # link loss on the client side, deterministic unlike Chromium offline).
        page.add_init_script(
            """
            const Original = window.WebSocket;
            window.__orbitSockets = [];
            window.WebSocket = function (...args) {
              const socket = new Original(...args);
              window.__orbitSockets.push(socket);
              return socket;
            };
            window.WebSocket.prototype = Original.prototype;
            """
        )
        _open_mcp(page, mcp_env)
        _tab(page, "External servers")
        playwright_expect(_server_row(page, "fake-beta")).to_be_visible(timeout=20000)
        page.wait_for_function("window.__orbitSockets.some((socket) => socket.readyState === 1)")
        # Cut the network *before* closing so no automatic reconnect can win
        # the race and hide the stale banner again.
        page.context.set_offline(True)
        page.evaluate(
            "window.__orbitSockets.filter((socket) => socket.readyState === 1)"
            ".forEach((socket) => socket.close())"
        )
        playwright_expect(page.get_by_text("Live updates are interrupted")).to_be_visible(
            timeout=30000
        )
        # CONN-002: the data stays visible, never cleared.
        playwright_expect(_server_row(page, "fake-beta")).to_be_visible()
        page.context.set_offline(False)

    def test_empty_page_describes_both_roles(self, empty_env: SliceEnvironment, page: Any) -> None:
        _open_mcp(page, empty_env)
        page.wait_for_selector('[data-page="mcp"]', timeout=30000)
        playwright_expect(
            page.get_by_text("No MCP interface exposed and no external server consumed")
        ).to_be_visible(timeout=20000)
        playwright_expect(page.get_by_text("Exposure means")).to_be_visible()
        playwright_expect(page.get_by_role("button", name="Open Plugins")).to_be_visible()
