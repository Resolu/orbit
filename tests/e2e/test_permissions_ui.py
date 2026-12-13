"""E2E permissions UI (prompt 05-04) — real Core + Vite + Chromium.

Proves the cross UI/Core revocation path (CUI-802 / PERM-005): a human
revokes an active grant from the /permissions UI, then the very next Core
permission evaluation denies the capability and the audit journal contains
the revocation. No authorization engine/registry code is modified.
"""

from __future__ import annotations

from typing import Any

import pytest
from playwright.sync_api import expect as playwright_expect
from slice_harness import SliceEnvironment, make_slice_home

pytestmark = pytest.mark.e2e


def _seed_grant(env: SliceEnvironment, *, consumer: str, capability: str) -> str:
    with env.core.client() as client:
        response = client.post(
            "/api/core/permissions/grants",
            json={"consumer": consumer, "capability": capability, "reason": "E2E"},
        )
    assert response.status_code == 200, response.text
    body = response.json()
    return str(body["grant"]["grant_id"])


def _check_permission(env: SliceEnvironment, *, consumer: str, capability: str) -> dict[str, Any]:
    with env.core.client() as client:
        response = client.get(
            "/api/core/permissions/check",
            params={"consumer": consumer, "capability": capability},
        )
    assert response.status_code == 200, response.text
    return dict(response.json())


def _audit_actions(env: SliceEnvironment) -> list[dict[str, Any]]:
    with env.core.client() as client:
        response = client.get("/api/core/permissions/audit", params={"limit": 200})
    assert response.status_code == 200, response.text
    return list(response.json()["items"])


@pytest.fixture(scope="module")
def permissions_env(tmp_path_factory: pytest.TempPathFactory) -> Any:
    home, plugins_dir = make_slice_home(tmp_path_factory.mktemp("permissions-e2e"))
    env = SliceEnvironment(home, plugins_dir)
    # Descriptor not needed for /permissions.
    env.up(with_descriptor=False)
    yield env
    env.down()


@pytest.fixture()
def page(permissions_env: SliceEnvironment) -> Any:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        yield page
        context.close()
        browser.close()


class TestPermissionsUiE2E:
    def test_revoke_from_ui_denies_next_evaluation_and_is_audited(
        self, permissions_env: SliceEnvironment, page: Any
    ) -> None:
        consumer = "plugin:ci-monitor"
        capability = "generic:github-connector:pr-feed@2"
        grant_id = _seed_grant(permissions_env, consumer=consumer, capability=capability)

        before = _check_permission(permissions_env, consumer=consumer, capability=capability)
        assert before["allowed"] is True

        page.goto(f"{permissions_env.vite.url}/permissions")
        page.wait_for_selector('[data-page="permissions"]', timeout=30000)
        main = page.locator("main")
        playwright_expect(main).to_contain_text(capability, timeout=20000)
        playwright_expect(main).to_contain_text(consumer)

        # Open the detail side panel from the row's explicit, keyboard-reachable
        # action (no modification of the 04-02 design-system table needed).
        row = page.locator("tbody tr", has_text=capability).first
        playwright_expect(row).to_be_visible(timeout=10000)
        row.get_by_role("button", name="Details").click()
        # Wait for side panel content.
        panel = page.locator(".ds-side-panel")
        playwright_expect(panel).to_be_visible(timeout=10000)

        # CUI-802: revoke action opens a confirmation naming consumer+capability
        # and stating immediate effect.
        revoke_btn = panel.get_by_role("button", name="Revoke…")
        playwright_expect(revoke_btn).to_be_visible(timeout=10000)
        revoke_btn.click()
        dialog = page.locator(".ds-dialog")
        playwright_expect(dialog).to_be_visible(timeout=10000)
        playwright_expect(dialog).to_contain_text(consumer)
        playwright_expect(dialog).to_contain_text(capability)
        playwright_expect(dialog).to_contain_text("Takes effect immediately")

        dialog.get_by_role("button", name="Revoke permission").click()

        # UI reflects the revoked state (CUI-801) without a manual reload.
        playwright_expect(main).to_contain_text("Revoked", timeout=15000)

        # Core-side proof (PERM-005): the next evaluation is denied immediately.
        after = _check_permission(permissions_env, consumer=consumer, capability=capability)
        assert after["allowed"] is False

        # Audit proof (PERM-007 / CUI-805): revocation is journalised.
        actions = _audit_actions(permissions_env)
        revoke_entries = [
            entry
            for entry in actions
            if entry.get("action") == "grant.revoked"
            and (entry.get("details") or {}).get("grant_id") == grant_id
        ]
        assert revoke_entries, f"expected grant.revoked audit entry for {grant_id}, got {actions!r}"
