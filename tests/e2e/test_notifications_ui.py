"""E2E notifications UI (prompt 09-03) — real Core + Vite + Chromium.

A small ``notify-demo`` plugin is installed beside ``hello-world``: on every
activation it emits an informative ``normal`` notification, a ``low`` one, a
``critical`` action request with a valid internal target and a short-lived
request. The journeys below drive the real UI against the real admin API:

- informative cycle: bell badge, unread panel entry, /notifications page,
  click → registered target + marked read, badge updated;
- critical request: persistent toast + level-4 modal, "Decide later" keeps it
  ``pending``, answering disables the buttons and shows the final state;
- "Clear": confirmed, local consultation emptied, history intact;
- expiration: the card stays visible as ``expired`` with disabled buttons;
- disabled target: the 13 §8.1 replacement screen while the notification
  stays readable.
"""

from __future__ import annotations

import textwrap
import time
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import expect as playwright_expect
from slice_harness import SliceEnvironment, make_slice_home

pytestmark = pytest.mark.e2e

MANIFEST = """\
apiVersion: 1
id: notify-demo
name: Notify Demo
version: 0.1.0
description: Emits notifications and action requests for the E2E.
orbit:
  min: "0.1.0"
sdk:
  min: "1.0.0"
entry:
  module: plugin
  factory: create_plugin
ui:
  version: "1.0.0"
  navigation:
    - id: main
      label: Notify Demo
      icon: bot
      route: /plugins/notify-demo/main
"""

ENTRY = """\
from notify_demo_plugin.plugin import NotifyDemoPlugin


def create_plugin():
    return NotifyDemoPlugin()
"""

PACKAGE = """\
from notify_demo_plugin.plugin import NotifyDemoPlugin

__all__ = ["NotifyDemoPlugin"]
"""

PLUGIN = """\
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from orbit.sdk import PluginContext


class NotifyDemoPlugin:
    def __init__(self) -> None:
        self.view_id = None
        self.critical_id = None

    async def on_initialize(self, ctx: PluginContext) -> None:
        self.view_id = ctx.ui.register_view(
            id="main",
            label="Notify Demo",
            icon="bot",
            route="/plugins/notify-demo/main",
        )

    async def on_start(self, ctx: PluginContext) -> None:
        ctx.ui.notify.push(
            title="Build finished",
            body="The demo build completed.",
            level="success",
            priority="normal",
            context={"target": {"plugin_id": "notify-demo", "view_id": "notify-demo.main"}},
        )
        ctx.ui.notify.push(
            title="Quiet update",
            body="A low-priority notice never toasts.",
            level="info",
            priority="low",
        )
        self.critical_id = ctx.ui.notify.request(
            title="Approve deployment",
            body="The agent wants to deploy the staging build.",
            actions=[
                {"id": "approve", "label": "Approve", "style": "primary"},
                {"id": "reject", "label": "Reject", "style": "danger"},
            ],
            priority="critical",
            context={
                "command": "deploy --env staging",
                "target": {"plugin_id": "notify-demo", "view_id": "notify-demo.main"},
            },
        )
        expires = (datetime.now(timezone.utc) + timedelta(seconds=8)).isoformat()
        ctx.ui.notify.request(
            title="Temporary access",
            body="This request expires quickly.",
            actions=[{"id": "grant", "label": "Grant", "style": "primary"}],
            priority="normal",
            expires_at=expires,
        )

    async def on_stop(self, ctx: PluginContext) -> None:
        return None
"""


def _write_notify_plugin(plugins_dir: Path) -> None:
    plugin_dir = plugins_dir / "notify-demo"
    package = plugin_dir / "notify_demo_plugin"
    package.mkdir(parents=True, exist_ok=True)
    (plugin_dir / "orbit.plugin.yaml").write_text(MANIFEST, encoding="utf-8")
    (plugin_dir / "plugin.py").write_text(ENTRY, encoding="utf-8")
    (package / "__init__.py").write_text(PACKAGE, encoding="utf-8")
    (package / "plugin.py").write_text(textwrap.dedent(PLUGIN), encoding="utf-8")


@pytest.fixture(scope="module")
def notifications_env(tmp_path_factory: pytest.TempPathFactory) -> Any:
    home, plugins_dir = make_slice_home(tmp_path_factory.mktemp("notifications-e2e"))
    _write_notify_plugin(plugins_dir)
    env = SliceEnvironment(home, plugins_dir)
    env.up(with_descriptor=False)
    env.core.wait_plugin_state("notify-demo", ("active",), timeout=60.0)
    _wait_notifications(env)
    yield env
    env.down()


def _notifications(env: SliceEnvironment, **params: Any) -> list[dict[str, Any]]:
    with env.core.client() as client:
        response = client.get("/api/core/notifications", params={"limit": 200, **params})
    assert response.status_code == 200, response.text
    return list(response.json()["items"])


def _wait_notifications(env: SliceEnvironment, *, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if len(_notifications(env)) >= 4:
            return
        time.sleep(0.2)
    raise AssertionError("notify-demo never produced its notifications")


def _requests(env: SliceEnvironment) -> list[dict[str, Any]]:
    with env.core.client() as client:
        response = client.get("/api/core/notifications/requests", params={"limit": 200})
    assert response.status_code == 200, response.text
    return list(response.json()["items"])


def _request_detail(env: SliceEnvironment, request_id: str) -> dict[str, Any]:
    with env.core.client() as client:
        response = client.get(f"/api/core/notifications/requests/{request_id}")
    assert response.status_code == 200, response.text
    return dict(response.json())


def _request_by_title(
    env: SliceEnvironment, title: str, *, state: str | None = None
) -> dict[str, Any]:
    for request in _requests(env):
        detail = _request_detail(env, str(request["request_id"]))
        notification = detail.get("notification") or {}
        if notification.get("title") == title and (state is None or detail["state"] == state):
            return detail
    raise AssertionError(f"request {title!r} not found")


def _answer_all_pending(env: SliceEnvironment) -> None:
    """Drain the pending critical requests so a test starts from a known queue.

    Non-critical requests are left pending: their short expiration is the
    subject of the expiry test.
    """
    for request in _requests(env):
        if request.get("state") != "pending":
            continue
        detail = _request_detail(env, str(request["request_id"]))
        notification = detail.get("notification") or {}
        if notification.get("priority") != "critical":
            continue
        actions = notification.get("actions") or []
        action_id = actions[0]["id"] if actions else "approve"
        with env.core.client() as client:
            response = client.post(
                f"/api/core/notifications/requests/{request['request_id']}/respond",
                json={"action_id": action_id, "decision": "accepted", "answered_by": "user"},
            )
        assert response.status_code == 200, response.text


@pytest.fixture()
def page(notifications_env: SliceEnvironment) -> Any:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        yield page
        context.close()
        browser.close()


def _open_panel(page: Any) -> Any:
    page.get_by_test_id("notification-bell").click()
    panel = page.get_by_test_id("notification-panel")
    playwright_expect(panel).to_be_visible(timeout=15000)
    return panel


def _reactivate(env: SliceEnvironment) -> None:
    with env.core.client() as client:
        response = client.post("/api/core/plugins/notify-demo/deactivate")
        assert response.status_code in (200, 202), response.text
    env.core.wait_plugin_state("notify-demo", ("disabled", "stopped"), timeout=30.0)
    with env.core.client() as client:
        response = client.post("/api/core/plugins/notify-demo/activate")
        assert response.status_code in (200, 202), response.text
    env.core.wait_plugin_state("notify-demo", ("active",), timeout=30.0)


class TestNotificationsUiE2E:
    def test_informative_cycle_panel_page_and_target(
        self, notifications_env: SliceEnvironment, page: Any
    ) -> None:
        page.goto(f"{notifications_env.vite.url}/dashboard")
        page.wait_for_selector('[data-page="dashboard"]', timeout=30000)

        badge = page.get_by_test_id("notification-badge")
        playwright_expect(badge).to_be_visible(timeout=20000)

        panel = _open_panel(page)
        playwright_expect(panel).to_contain_text("Build finished", timeout=15000)
        playwright_expect(panel).to_contain_text("Quiet update")
        unread_entry = panel.locator('[data-notification-id][data-read="false"]').first
        playwright_expect(unread_entry).to_be_visible()

        # The history page lists everything, including the low priority entry.
        page.goto(f"{notifications_env.vite.url}/notifications")
        page.wait_for_selector('[data-page="notifications"]', timeout=30000)
        main = page.locator("main")
        playwright_expect(main).to_contain_text("Build finished", timeout=20000)
        playwright_expect(main).to_contain_text("Quiet update")

        # Click on the normal notification: it opens the registered target and
        # is marked read (NOTIF-002).
        before = page.get_by_test_id("notification-badge").text_content()
        entry = main.locator("[data-notification-id]").filter(has_text="Build finished").first
        entry.locator("[data-notification-item]").click()
        page.wait_for_url("**/plugins/notify-demo/main*", timeout=20000)

        page.goto(f"{notifications_env.vite.url}/notifications")
        page.wait_for_selector('[data-page="notifications"]', timeout=30000)
        read_entry = page.locator("[data-notification-id]").filter(has_text="Build finished").first
        playwright_expect(read_entry).to_have_attribute("data-read", "true")
        after = page.get_by_test_id("notification-badge").text_content()
        assert after is None or int(after) < int(before or 0)

    def test_critical_request_modal_defer_and_answer(
        self, notifications_env: SliceEnvironment, page: Any
    ) -> None:
        # Start from an empty critical queue (earlier activations accumulated).
        _answer_all_pending(notifications_env)
        page.goto(f"{notifications_env.vite.url}/dashboard")
        page.wait_for_selector('[data-page="dashboard"]', timeout=30000)

        # A live emission: the plugin is reactivated while the page is open.
        _reactivate(notifications_env)

        modal = page.get_by_test_id("critical-request-modal")
        playwright_expect(modal).to_be_visible(timeout=30000)
        # Persistent critical toast (TOAST-002) beside the modal.
        playwright_expect(page.get_by_test_id("toast-region")).to_contain_text(
            "Approve deployment", timeout=15000
        )

        modal.get_by_role("button", name="Decide later").click()
        playwright_expect(modal).to_be_hidden(timeout=10000)
        # Not silently closed: the request is still pending in the centre.
        request = _request_by_title(notifications_env, "Approve deployment", state="pending")
        assert request["state"] == "pending"

        panel = _open_panel(page)
        playwright_expect(panel).to_contain_text("Approve deployment", timeout=15000)
        # A new critical emission reopens the modal, then we answer it.
        _reactivate(notifications_env)
        playwright_expect(modal).to_be_visible(timeout=30000)
        approve = modal.get_by_role("button", name="Approve")
        approve.click()
        playwright_expect(modal).to_be_hidden(timeout=15000)
        page.goto(f"{notifications_env.vite.url}/notifications")
        page.wait_for_selector('[data-page="notifications"]', timeout=30000)
        accepted_cards = page.locator('[data-request-state="accepted"]')
        playwright_expect(accepted_cards.first).to_be_visible(timeout=15000)
        playwright_expect(accepted_cards.first).to_contain_text("Accepted")

        accepted = [
            request for request in _requests(notifications_env) if request["state"] == "accepted"
        ]
        assert len(accepted) >= 1

        # Core idempotence: a second answer on the same request changes nothing
        # (CUI-1309, 09-02 owns the transition).
        accepted_detail = next(
            (
                detail
                for detail in (
                    _request_detail(notifications_env, str(item["request_id"]))
                    for item in _requests(notifications_env)
                )
                if detail["state"] == "accepted"
                and (detail.get("notification") or {}).get("title") == "Approve deployment"
            ),
            None,
        )
        assert accepted_detail is not None
        with notifications_env.core.client() as client:
            repeat = client.post(
                f"/api/core/notifications/requests/{accepted_detail['request_id']}/respond",
                json={
                    "action_id": accepted_detail["action_id"] or "approve",
                    "decision": "accepted",
                    "answered_by": "user",
                },
            )
        assert repeat.status_code == 200, repeat.text
        assert repeat.json()["changed"] is False

    def test_clear_empties_only_the_local_consultation(
        self, notifications_env: SliceEnvironment, page: Any
    ) -> None:
        page.goto(f"{notifications_env.vite.url}/dashboard")
        page.wait_for_selector('[data-page="dashboard"]', timeout=30000)
        panel = _open_panel(page)
        playwright_expect(panel).to_contain_text("Build finished", timeout=15000)

        panel.get_by_role("button", name="Clear", exact=True).click()
        dialog = page.locator(".ds-dialog")
        playwright_expect(dialog).to_be_visible(timeout=10000)
        playwright_expect(dialog).to_contain_text("The notification history stays available")
        dialog.get_by_role("button", name="Clear the list").click()
        playwright_expect(dialog).to_be_hidden()
        playwright_expect(panel).not_to_contain_text("Build finished")

        # The persisted history is intact (aggregation may rewrite the title,
        # CUI-1307, so the text is searched in the whole entry).
        assert any(
            "Build finished" in f"{item['title']} {item.get('body', '')}"
            for item in _notifications(notifications_env)
        )

    def test_expired_request_keeps_its_card_with_disabled_buttons(
        self, notifications_env: SliceEnvironment, page: Any
    ) -> None:
        # The short-lived request expires after 8 s; reading the requests makes
        # the Core expire it (CUI-1312) before the page loads the history.
        time.sleep(9)
        _requests(notifications_env)
        page.goto(f"{notifications_env.vite.url}/notifications")
        page.wait_for_selector('[data-page="notifications"]', timeout=30000)
        card = page.locator('[data-request-state="expired"]').filter(has_text="Grant").first
        playwright_expect(card).to_be_visible(timeout=20000)
        playwright_expect(card).to_contain_text("Expired")
        playwright_expect(card.get_by_role("button", name="Grant")).to_be_disabled()

    def test_disabled_plugin_shows_the_replacement_screen(
        self, notifications_env: SliceEnvironment, page: Any
    ) -> None:
        with notifications_env.core.client() as client:
            response = client.post("/api/core/plugins/notify-demo/deactivate")
            assert response.status_code in (200, 202), response.text
        notifications_env.core.wait_plugin_state(
            "notify-demo", ("disabled", "stopped"), timeout=30.0
        )

        page.goto(f"{notifications_env.vite.url}/notifications")
        page.wait_for_selector('[data-page="notifications"]', timeout=30000)
        entry = page.locator("[data-notification-id]").filter(has_text="Build finished").first
        entry.locator("[data-notification-item]").click()

        screen = page.get_by_test_id("notification-target-screen")
        playwright_expect(screen).to_be_visible(timeout=15000)
        playwright_expect(screen).to_have_attribute("data-target-status", "disabled")
        playwright_expect(screen).to_contain_text(
            "The plugin that sent this notification is disabled"
        )
        # The replacement screen always offers a way back.
        playwright_expect(screen.get_by_role("button", name="Go to the dashboard")).to_be_visible()

        with notifications_env.core.client() as client:
            response = client.post("/api/core/plugins/notify-demo/activate")
            assert response.status_code in (200, 202), response.text
        notifications_env.core.wait_plugin_state("notify-demo", ("active",), timeout=30.0)
