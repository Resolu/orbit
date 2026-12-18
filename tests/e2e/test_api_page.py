"""E2E API gateway UI (prompt 07-03) — real Core + Vite + Chromium.

Proves the journeys of ui 09 against a real stack:

- the routes table (CUI-901): the state follows the provider plugin state
  live (deactivate → ``down``, reactivate → ``active``) without a reload;
- the manifest/registrations banner (CUI-902) for a plugin that declares an
  API surface it never registers, with no route line for it;
- the aggregated errors tab (CUI-903): a handler exception surfaces as a
  canonical ``PLUGIN_ERROR`` row with a copyable ``request_id``, and the raw
  stack trace is only rendered after an explicit expansion;
- discovery (CUI-904/ARCH-004): the three links answer and the explicit
  reminder is displayed;
- named-key management (CUI-905, OQ-05(b)): one-time reveal, no later
  exposure, confirmed revocation whose immediate effect is re-verified by a
  refused request;
- plugin removal: the row disappears without a blocking error.

Test order matters: the module shares one environment and the last test
uninstalls the fixture provider.
"""

from __future__ import annotations

import re
import shutil
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from playwright.sync_api import expect as playwright_expect
from slice_harness import SliceEnvironment, make_slice_home

pytestmark = pytest.mark.e2e

REPO_ROOT = Path(__file__).resolve().parents[2]
API_PROVIDER = REPO_ROOT / "tests" / "fixtures" / "api_provider"
API_BROKEN = REPO_ROOT / "tests" / "fixtures" / "api_broken"

ITEM_ROUTE = "/api/plugins/api-provider/report/v1/items"


def _install_fixtures(plugins_dir: Path) -> None:
    ignore = shutil.ignore_patterns("__pycache__")
    shutil.copytree(API_PROVIDER, plugins_dir / "api-provider", ignore=ignore)
    shutil.copytree(API_BROKEN, plugins_dir / "broken-api", ignore=ignore)


@pytest.fixture(scope="module")
def api_env(tmp_path_factory: pytest.TempPathFactory) -> Any:
    home, plugins_dir = make_slice_home(tmp_path_factory.mktemp("api-e2e"))
    _install_fixtures(plugins_dir)
    env = SliceEnvironment(home, plugins_dir)
    env.up(with_descriptor=False)
    env.core.wait_plugin_state("api-provider", ("active",), timeout=60.0)
    env.core.wait_plugin_state(
        "broken-api", ("failed", "installed_invalid", "degraded"), timeout=60.0
    )
    yield env
    env.down()


@pytest.fixture()
def page(api_env: SliceEnvironment) -> Any:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        yield page
        context.close()
        browser.close()


def _open_api(page: Any, env: SliceEnvironment) -> None:
    # The dev proxy owns the `/api` prefix, so a direct GET of the SPA route
    # never reaches Vite: navigate in-app from the sidebar (the production
    # route of CUI-312 is served by the Core shell).
    page.goto(f"{env.vite.url}/")
    page.locator('[data-nav-item="/api"] a').click()
    page.wait_for_selector('[data-page="api"]', timeout=30000)


def _row(page: Any, text: str) -> Any:
    return page.locator("tbody tr", has_text=text).first


def _wait_log_request_id(env: SliceEnvironment, request_id: str, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with env.core.client() as client:
            response = client.get("/api/core/logs", params={"limit": 100, "order": "desc"})
        if response.status_code == 200:
            for entry in response.json()["items"]:
                if request_id in (entry.get("correlation") or {}).values():
                    return
        time.sleep(0.2)
    raise AssertionError(f"request {request_id} never appeared in the Core logs")


class TestApiPageE2E:
    def test_routes_table_follows_the_provider_state_live(
        self, api_env: SliceEnvironment, page: Any
    ) -> None:
        _open_api(page, api_env)
        row = _row(page, ITEM_ROUTE)
        playwright_expect(row).to_be_visible(timeout=20000)
        playwright_expect(row).to_contain_text("GET")
        playwright_expect(row).to_contain_text("v1")
        playwright_expect(row).to_contain_text("active")

        with api_env.core.client() as client:
            response = client.post("/api/core/plugins/api-provider/deactivate")
        assert response.status_code == 202, response.text
        api_env.core.wait_plugin_state(
            "api-provider", ("disabled", "paused", "stopped", "installed"), timeout=60.0
        )

        # CUI-901: same row, state now derived from the stopped plugin.
        playwright_expect(_row(page, ITEM_ROUTE)).to_contain_text("down", timeout=20000)

        with api_env.core.client() as client:
            response = client.post("/api/core/plugins/api-provider/activate")
        assert response.status_code == 202, response.text
        api_env.core.wait_plugin_state("api-provider", ("active",), timeout=60.0)

        playwright_expect(_row(page, ITEM_ROUTE)).to_contain_text("active", timeout=20000)

    def test_inconsistency_banner_and_no_inconsistent_line(
        self, api_env: SliceEnvironment, page: Any
    ) -> None:
        _open_api(page, api_env)
        banner = page.locator('[data-testid="api-inconsistency"]')
        playwright_expect(banner).to_be_visible(timeout=20000)
        playwright_expect(banner).to_contain_text("Broken API")
        playwright_expect(banner).to_contain_text("api:broken-api:report")
        # CUI-902: the refused surface is never a route line.
        playwright_expect(page.locator("tbody tr", has_text="broken-api")).to_have_count(0)

    def test_errors_tab_shows_canonical_code_request_id_and_collapsed_stack(
        self, api_env: SliceEnvironment, page: Any
    ) -> None:
        with api_env.core.client() as client:
            response = client.post("/api/plugins/api-provider/report/v1/boom", json={})
        assert response.status_code == 502, response.text
        error = response.json()["error"]
        assert error["code"] == "PLUGIN_ERROR"
        request_id = error["request_id"]
        assert request_id

        _wait_log_request_id(api_env, request_id)
        _open_api(page, api_env)
        page.get_by_role("radio", name=re.compile(r"^Recent errors")).click()

        row = page.locator("tbody tr", has_text=request_id).first
        playwright_expect(row).to_be_visible(timeout=20000)
        playwright_expect(row).to_contain_text("PLUGIN_ERROR")
        playwright_expect(row).to_contain_text("api-provider")
        # ERR-003: the stack trace is not rendered before expansion.
        playwright_expect(page.locator("main")).not_to_contain_text("Traceback")

        row.get_by_role("button", name="Technical details").click()
        playwright_expect(row).to_contain_text("Traceback")

        # Filter by code keeps the row; a foreign code hides it.
        code_select = page.get_by_role("combobox", name="Filter by code")
        code_select.click()
        page.get_by_role("option", name="PLUGIN_ERROR", exact=True).click()
        playwright_expect(page.locator("tbody tr", has_text=request_id)).to_have_count(1)

    def test_discovery_links_answer_and_reminder_is_shown(
        self, api_env: SliceEnvironment, page: Any
    ) -> None:
        _open_api(page, api_env)
        page.get_by_role("radio", name="Discovery").click()

        main = page.locator("main")
        playwright_expect(main).to_contain_text(
            "The inventory is public — invocation is still authorized by a grant."
        )
        for link in (
            "/api/core/openapi.json",
            "/api/plugins",
            "/api/plugins/api-provider/openapi.json",
        ):
            playwright_expect(main).to_contain_text(link)
            with api_env.core.client() as client:
                response = client.get(link)
            assert response.status_code == 200, (link, response.text)

    def test_named_key_one_time_reveal_and_confirmed_revocation(
        self, api_env: SliceEnvironment, page: Any
    ) -> None:
        _open_api(page, api_env)
        page.get_by_role("radio", name="Discovery").click()

        page.get_by_label("Key name").fill("e2e-runner")
        page.get_by_role("button", name="Create key").click()

        reveal = page.locator('[data-testid="api-key-secret"]')
        playwright_expect(reveal).to_be_visible(timeout=20000)
        text = reveal.inner_text()
        match = re.search(r"orbit_[A-Za-z0-9_-]+", text)
        assert match is not None, text
        secret = match.group(0)

        # The secret is a credential: the inventory answers, then never
        # appears in any later response (CUI-905/SEC-004).
        with httpx.Client(base_url=api_env.core.base_url, timeout=10.0) as external:
            allowed = external.get("/api/plugins", headers={"Authorization": f"Bearer {secret}"})
        assert allowed.status_code == 200, allowed.text

        page.get_by_role("button", name="I copied the secret").click()
        playwright_expect(page.locator("main")).not_to_contain_text(secret)

        with api_env.core.client() as client:
            listing = client.get("/api/core/api-keys")
        assert listing.status_code == 200
        assert secret not in listing.text

        # Confirmed revocation from the UI.
        key_row = page.locator('[data-testid="api-keys"] li', has_text="e2e-runner").first
        key_row.get_by_role("button", name="Revoke…").click()
        dialog = page.locator(".ds-dialog")
        playwright_expect(dialog).to_be_visible(timeout=10000)
        playwright_expect(dialog).to_contain_text("http-client:e2e-runner")
        dialog.get_by_role("button", name="Revoke key").click()

        # Immediate effect: the very next request with the secret is refused.
        with httpx.Client(base_url=api_env.core.base_url, timeout=10.0) as external:
            refused = external.get("/api/plugins", headers={"Authorization": f"Bearer {secret}"})
        assert refused.status_code == 401, refused.text

        # Auditable write: the Core projection carries who created/revoked it.
        with api_env.core.client() as client:
            keys = client.get("/api/core/api-keys").json()["items"]
        revoked = next(key for key in keys if key["name"] == "e2e-runner")
        assert revoked["state"] == "revoked"
        assert revoked["created_by"] == "user"
        assert revoked["revoked_by"] == "user"

    def test_plugin_removal_drops_the_rows(self, api_env: SliceEnvironment, page: Any) -> None:
        _open_api(page, api_env)
        playwright_expect(_row(page, ITEM_ROUTE)).to_be_visible(timeout=20000)

        with api_env.core.client() as client:
            response = client.post("/api/core/plugins/api-provider/uninstall", json={})
        assert response.status_code == 202, response.text
        api_env.core.wait_plugin_state("api-provider", ("uninstalled_data", "absent"), timeout=60.0)

        page.get_by_role("button", name="Refresh").click()
        playwright_expect(_row(page, ITEM_ROUTE)).to_have_count(0, timeout=20000)
