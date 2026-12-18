"""E2E web UI authentication (OQ-05 / DEC-V23, API-AUTH-001).

The UI is served by the Vite dev server **without** its loopback-token
injection (``VITE_CORE_TOKEN_FILE`` points to a missing file), which reproduces
the deployed situation: the browser must carry the token itself.

- without a token the authentication banner is visible and leads to
  Settings > Connection (instead of an empty UI);
- after pasting the Core token, the administration data really loads (real
  ``GET /api/core/config`` through the UI client) and the events WebSocket
  carries the same token as ``?token=``;
- the token survives a reload and clearing it brings the banner back.
"""

from __future__ import annotations

import time
from typing import Any

import pytest
from playwright.sync_api import expect as playwright_expect
from slice_harness import SliceEnvironment, make_slice_home

pytestmark = pytest.mark.e2e


@pytest.fixture(scope="module")
def auth_env(tmp_path_factory: pytest.TempPathFactory) -> Any:
    """Slice with a Vite proxy that injects no token (deployed-UI analogue)."""
    home, plugins_dir = make_slice_home(tmp_path_factory.mktemp("web-ui-auth-e2e"))
    env = SliceEnvironment(home, plugins_dir, token_file=str(home / "missing-loopback-token"))
    env.up(with_descriptor=False)
    yield env
    env.down()


@pytest.fixture()
def page(auth_env: SliceEnvironment) -> Any:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        yield page
        context.close()
        browser.close()


def _wait_for_websocket(urls: list[str], token: str, *, timeout: float = 20.0) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for url in urls:
            if "/api/core/events" in url and f"token={token}" in url:
                return url
        time.sleep(0.2)
    raise AssertionError(f"no authenticated events WebSocket observed (seen: {urls})")


class TestWebUiAuthentication:
    def test_banner_then_token_unlocks_the_core(
        self, auth_env: SliceEnvironment, page: Any
    ) -> None:
        base = auth_env.vite.url
        token = auth_env.core.token

        # 1. No token: the banner explains the 401 and points to the settings.
        page.goto(base)
        banner = page.locator('[data-testid="core-auth-banner"]')
        playwright_expect(banner).to_be_visible(timeout=30000)
        playwright_expect(banner).to_contain_text("Core authentication required")

        banner.get_by_role("button", name="Open connection settings").click()
        page.wait_for_url(f"{base}/settings/connection", timeout=10000)
        connection = page.locator('[data-section="connection"]')
        playwright_expect(connection).to_be_visible(timeout=20000)
        playwright_expect(connection).to_contain_text("Not configured")

        # 2. Paste the Core token and save it in the browser.
        connection.locator('[data-setting="auth.loopback-token"] input').fill(token)
        connection.get_by_role("button", name="Save token").click()
        playwright_expect(connection).to_contain_text("Configured", timeout=20000)

        # 3. Real administration data now loads: the General settings form is
        # filled from GET /api/core/config (the proxy injects no token).
        websockets: list[str] = []
        page.on("websocket", lambda ws: websockets.append(ws.url))
        page.goto(f"{base}/settings/general")
        page.wait_for_selector('[data-page="settings"]', timeout=30000)
        port_input = page.locator('[data-setting="server.port"] input')
        playwright_expect(port_input).to_have_value(str(auth_env.core.port), timeout=20000)
        playwright_expect(page.locator('[data-testid="core-auth-banner"]')).to_have_count(0)

        # 4. The events WebSocket carries the same token (?token=, no header in a browser).
        _wait_for_websocket(websockets, token)

        # 5. The token survives a reload.
        page.reload()
        page.wait_for_selector('[data-page="settings"]', timeout=30000)
        playwright_expect(port_input).to_have_value(str(auth_env.core.port), timeout=20000)

        # 6. Clearing it (after confirmation) brings the banner back.
        page.goto(f"{base}/settings/connection")
        connection = page.locator('[data-section="connection"]')
        playwright_expect(connection).to_contain_text("Configured", timeout=20000)
        connection.get_by_role("button", name="Clear token").click()
        dialog = page.get_by_role("dialog")
        playwright_expect(dialog).to_be_visible(timeout=10000)
        dialog.get_by_role("button", name="Clear token").click()
        playwright_expect(connection).to_contain_text("Not configured", timeout=20000)

        page.goto(base)
        playwright_expect(page.locator('[data-testid="core-auth-banner"]')).to_be_visible(
            timeout=30000
        )
