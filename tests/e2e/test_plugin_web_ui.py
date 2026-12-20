"""Real-browser E2E of the plugin web view (mode web) and its isolation.

The whole chain is real: a Core subprocess on a temporary home, the Vite dev
server of the UI Host proxied to it, and Playwright Chromium driving the
sandboxed iframe of the `ui-lab` reference plugin. Nothing is doubled: the
handshake, the bridge services, the asset session and the Core decisions are
the production ones.

Covered here (15-11 §5.2): iframe mount, theme and bridge data, a real action
invoked from the iframe, a Host-rendered notification and confirmation, the
configuration edited from the UI and reloaded by the plugin, `api.request`,
`events` relay, bridge navigation, deactivation → CUI-1505 + assets 404, and
the iframe isolation proofs (parent DOM/storage inaccessible, no token, forged
messages refused) with the T1..T14 coverage table in the phase report.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
import pytest
from playwright.sync_api import expect as playwright_expect
from slice_harness import UI_LAB_PLUGIN, SliceEnvironment, make_slice_home

pytestmark = pytest.mark.e2e

AXE_SOURCE = (Path(__file__).resolve().parent / "vendor" / "axe-core" / "axe.min.js").read_text(
    encoding="utf-8"
)

IFRAME = "[data-plugin-web-iframe]"


# ------------------------------------------------------------------ fixtures ---


@pytest.fixture(scope="module")
def web_env(tmp_path_factory: pytest.TempPathFactory) -> Any:
    """Core + Vite + ui-lab installed by the real watcher, config grant ready."""
    home, plugins_dir = make_slice_home(
        tmp_path_factory.mktemp("plugin-web-ui-e2e"), extra_plugins=(UI_LAB_PLUGIN,)
    )
    env = SliceEnvironment(home, plugins_dir)
    env.up(with_descriptor=True, wait_plugins=("ui-lab",))
    env.core.create_config_write_grant("ui-lab")
    yield env
    env.down()


@pytest.fixture(scope="module")
def web_page(web_env: SliceEnvironment) -> Any:
    """One Chromium page for the module: the scenario is stateful."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        yield page
        context.close()
        browser.close()


# ------------------------------------------------------------------- helpers ---


def child_frame(page: Any, timeout: float = 30.0) -> Any:
    """The plugin iframe Frame (its URL carries the asset ticket)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for frame in page.frames:
            if "/ui/web/" in frame.url:
                return frame
        page.wait_for_timeout(200)
    diagnostics = page.locator("main").inner_text()[:200].replace("\n", " | ")
    src = (
        page.locator(IFRAME).get_attribute("src", timeout=1000)
        if page.locator(IFRAME).count()
        else None
    )
    raise AssertionError(
        f"the plugin iframe never loaded (url={page.url!r}, src={src!r}, main={diagnostics!r})"
    )


def ensure_console(page: Any, env: SliceEnvironment) -> Any:
    """Open the web console unless it is already mounted (test-order independent)."""
    if "/plugins/ui-lab/console" in page.url and page.locator(IFRAME).count() > 0:
        return child_frame(page)
    return open_console(page, env)


def iframe_src(page: Any) -> str:
    src = page.locator(IFRAME).get_attribute("src")
    assert src, "the iframe has no src"
    return src


def ticket_of(src: str) -> str:
    path = urlparse(src).path
    marker = "/ui/web/"
    assert marker in path
    return path.split(marker, 1)[1].split("/", 1)[0]


def open_console(page: Any, env: SliceEnvironment) -> Any:
    page.goto(f"{env.vite.url}/plugins/ui-lab/console")
    page.wait_for_selector("[data-plugin-web-view]", timeout=30000)
    page.wait_for_selector(IFRAME, timeout=30000)
    frame = child_frame(page)
    frame_locator = page.frame_locator(IFRAME)
    playwright_expect(frame_locator.locator("#view-id")).to_have_text(
        "ui-lab.console", timeout=30000
    )
    return frame


# ---------------------------------------------------------------------- tests ---


class TestWebView:
    def test_iframe_mounts_with_the_host_frame(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        open_console(web_page, web_env)
        src = iframe_src(web_page)
        assert "/api/plugins/ui-lab/ui/web/" in src
        assert "#orbit=" in src
        assert web_env.core.token not in src
        assert len(ticket_of(src)) == 43
        iframe = web_page.locator(IFRAME)
        assert iframe.get_attribute("sandbox") == "allow-scripts"
        assert iframe.get_attribute("referrerpolicy") == "no-referrer"
        assert iframe.get_attribute("title")
        host_header = web_page.locator(".plugin-web-view-host__header")
        playwright_expect(host_header).to_contain_text("UI Lab Console")
        playwright_expect(host_header).to_contain_text("UI Lab")
        playwright_expect(host_header).to_contain_text("Plugin content")

    def test_theme_and_config_are_served_by_the_bridge(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        frame_locator = web_page.frame_locator(IFRAME)
        playwright_expect(frame_locator.locator("#theme-mode")).to_have_text("dark")
        playwright_expect(frame_locator.locator("#theme-motion")).to_have_text("standard")
        playwright_expect(frame_locator.locator("#config-greeting")).to_have_value(
            "Hello from UI Lab!"
        )
        playwright_expect(frame_locator.locator("#config-revision")).not_to_have_text("…")

    def test_action_invoked_from_the_iframe_runs_in_the_plugin(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        frame_locator = web_page.frame_locator(IFRAME)
        frame_locator.get_by_role("button", name="Run the increment action").click()
        playwright_expect(frame_locator.locator("#action-result")).to_contain_text(
            "status=ok", timeout=30000
        )
        with web_env.core.client() as client:
            descriptor = client.get("/api/plugins/ui-lab/ui/views/overview/descriptor").json()
        assert descriptor["state"]["counter"] == 1
        # The plugin's own Python subscription received the event it published
        # (the UI-side bridge only relays the Host-whitelisted families, see the
        # phase report: plugin business events are not broadcast to UI clients).
        frame_locator.get_by_role("button", name="GET /lab/v1/status").click()
        playwright_expect(frame_locator.locator("#api-result")).to_contain_text(
            '"last_event_counter": 1', timeout=15000
        )

    def test_notification_is_rendered_by_the_host(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        frame_locator = web_page.frame_locator(IFRAME)
        frame_locator.get_by_role("button", name="Send a toast").click()
        toast_region = web_page.locator('[data-testid="toast-region"]')
        playwright_expect(toast_region).to_contain_text(
            "Hello from the UI Lab iframe", timeout=15000
        )

    def test_confirmation_is_rendered_by_the_host(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        frame_locator = web_page.frame_locator(IFRAME)
        frame_locator.get_by_role("button", name="Ask for confirmation").click()
        dialog = web_page.get_by_role("dialog")
        playwright_expect(dialog).to_be_visible(timeout=15000)
        playwright_expect(dialog).to_contain_text("UI Lab")
        dialog.get_by_role("button", name="Confirm").click()
        playwright_expect(frame_locator.locator("#service-result")).to_contain_text(
            "confirmed=true", timeout=15000
        )

    def test_configuration_is_edited_from_the_ui_and_reloaded(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        frame_locator = web_page.frame_locator(IFRAME)
        frame_locator.locator("#config-greeting").fill("Edited from the web console")
        frame_locator.locator("#config-max-points").fill("4")
        frame_locator.get_by_role("button", name="Save configuration").click()
        playwright_expect(frame_locator.locator("#config-result")).to_contain_text(
            "saved", timeout=30000
        )
        config = web_env.core.plugin_config("ui-lab")
        assert config["config"]["greeting"] == "Edited from the web console"
        assert config["config"]["max_points"] == 4
        # Hot reload: the plugin republished its declarative view.
        deadline = time.monotonic() + 20
        greeting: Any = None
        with web_env.core.client() as client:
            while time.monotonic() < deadline:
                descriptor = client.get("/api/plugins/ui-lab/ui/views/overview/descriptor").json()
                greeting = descriptor["state"]["greeting"]
                if greeting == "Edited from the web console":
                    break
                time.sleep(0.2)
        assert greeting == "Edited from the web console"

    def test_api_request_reaches_the_plugin_route(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        frame_locator = web_page.frame_locator(IFRAME)
        frame_locator.get_by_role("button", name="GET /lab/v1/status").click()
        result = frame_locator.locator("#api-result")
        playwright_expect(result).to_contain_text("HTTP 200", timeout=15000)
        playwright_expect(result).to_contain_text("ui-lab")
        playwright_expect(result).to_contain_text("counter")


class TestIsolation:
    """T1, T2, T4, T5, T6, T7, T8, T10, T12: proven from inside the iframe."""

    def test_host_dom_storage_and_top_location_are_inaccessible(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        frame = ensure_console(web_page, web_env)
        result = frame.evaluate(
            """() => {
              const out = {};
              try { out.parentDocument = window.parent.document === null ? 'null' : 'readable'; }
              catch (e) { out.parentDocument = e.name; }
              try { out.parentStorage = window.parent.localStorage === null ? 'null' : 'readable'; }
              catch (e) { out.parentStorage = e.name; }
              try { out.localStorage = window.localStorage === null ? 'null' : 'readable'; }
              catch (e) { out.localStorage = e.name; }
              try { out.topHref = window.top.location.href === null ? 'null' : 'readable'; }
              catch (e) { out.topHref = e.name; }
              try { out.cookie = document.cookie === '' ? 'empty' : 'readable'; }
              catch (e) { out.cookie = e.name; }
              return out;
            }"""
        )
        assert result == {
            "parentDocument": "SecurityError",
            "parentStorage": "SecurityError",
            "localStorage": "SecurityError",
            "topHref": "SecurityError",
            "cookie": "SecurityError",
        }

    def test_no_token_in_the_iframe_url_or_dom(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        token = web_env.core.token
        frame = ensure_console(web_page, web_env)
        assert token not in frame.url
        assert token not in iframe_src(web_page)
        dom = frame.evaluate("() => document.documentElement.outerHTML")
        assert token not in dom
        assert token not in web_page.content()

    def test_the_ticket_is_asset_only_and_not_an_admin_credential(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        ticket = ticket_of(iframe_src(web_page))
        base = web_env.core.base_url
        admin = httpx.get(
            f"{base}/api/core/plugins",
            headers={"Authorization": f"Bearer {ticket}"},
            timeout=15,
        )
        assert admin.status_code == 401
        foreign = httpx.get(
            f"{base}/api/plugins/hello-world/ui/web/{ticket}/index.html", timeout=15
        )
        assert foreign.status_code == 404
        # The ticket itself is a valid asset-read capability of its own view.
        own = httpx.get(f"{base}/api/plugins/ui-lab/ui/web/{ticket}/index.html", timeout=15)
        assert own.status_code == 200

    def test_top_navigation_and_popups_are_blocked(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        before = web_page.url
        frame = ensure_console(web_page, web_env)
        frame.evaluate(
            """() => {
              try { window.top.location.href = 'https://example.com/'; } catch (e) {}
              try { window.open('https://example.com/'); } catch (e) {}
            }"""
        )
        web_page.wait_for_timeout(500)
        assert web_page.url == before

    def test_forged_messages_are_ignored(self, web_env: SliceEnvironment, web_page: Any) -> None:
        frame = ensure_console(web_page, web_env)
        frame.evaluate(
            """() => {
              window.parent.postMessage({orbit:'orbit.ui.bridge/1', id:'forged-0001',
                method:'notify.toast', params:{level:'error', message:'FORGED MESSAGE'}}, '*');
              window.parent.postMessage({orbit:'orbit.ui.bridge/1', kind:'hello',
                nonce:'AAAAAAAAAAAAAAAAAAAAAA'}, '*');
              window.parent.postMessage({orbit:'orbit.ui.bridge/1', kind:'accept',
                nonce:'forged'}, '*');
            }"""
        )
        web_page.wait_for_timeout(800)
        assert "FORGED MESSAGE" not in web_page.locator('[data-testid="toast-region"]').inner_text()
        assert web_page.locator(IFRAME).count() == 1
        mode = frame.evaluate("async () => (await window.orbit.request('theme.get', {})).mode")
        assert mode == "dark"

    def test_event_subscription_outside_the_plugin_namespace_is_refused(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        frame = ensure_console(web_page, web_env)
        code = frame.evaluate(
            """async () => {
              try { await window.orbit.request('events.subscribe',
                {pattern:'event.hello-world.*'}); return 'accepted'; }
              catch (e) { return e.code; }
            }"""
        )
        assert code == "BRIDGE_INVALID_PARAMS"

    def test_network_exfiltration_is_blocked_by_csp(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        frame = ensure_console(web_page, web_env)
        outcome = frame.evaluate(
            """async () => {
              try { await fetch('https://example.com/', {mode:'no-cors'}); return 'allowed'; }
              catch (e) { return 'blocked'; }
            }"""
        )
        assert outcome == "blocked"

    def test_the_bridge_cannot_reach_the_admin_api_or_a_foreign_view(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        frame = ensure_console(web_page, web_env)
        result = frame.evaluate(
            """async () => {
              const out = {};
              try { await window.orbit.request('navigate', {view_id:'hello-world.main'});
                out.navigate = 'accepted'; } catch (e) { out.navigate = e.code; }
              try { await window.orbit.request('api.request',
                {method:'GET', path:'/../core/plugins'}); out.api = 'accepted'; }
              catch (e) { out.api = e.code; }
              try { await window.orbit.request('api.request',
                {method:'GET', path:'/https://evil.example/x'}); out.absolute = 'accepted'; }
              catch (e) { out.absolute = e.code; }
              return out;
            }"""
        )
        assert result == {
            "navigate": "NOT_FOUND",
            "api": "BRIDGE_INVALID_PARAMS",
            "absolute": "BRIDGE_INVALID_PARAMS",
        }

    def test_the_iframe_is_contained_in_the_content_zone(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        iframe = web_page.locator(IFRAME)
        box = iframe.bounding_box()
        assert box is not None
        assert box["x"] >= 0 and box["width"] <= 1440
        style = iframe.evaluate(
            "el => { const s = getComputedStyle(el); return {position: s.position}; }"
        )
        assert style["position"] != "fixed"
        # The Host frame (title, plugin name, source badge) stays visible.
        playwright_expect(web_page.locator(".plugin-web-view-host__header")).to_be_visible()

    def test_plugin_strings_are_rendered_as_text_by_the_host(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        frame = ensure_console(web_page, web_env)
        payload = '<img src=x onerror="window.__orbitXss=1">'
        result = frame.evaluate(
            """async (payload) => {
              try { await window.orbit.request('notify.toast',
                {level:'warning', message: payload}); return 'ok'; }
              catch (e) { return e.code; }
            }""",
            payload,
        )
        assert result == "ok"
        toast = web_page.locator('[data-testid="toast-region"]')
        playwright_expect(toast).to_contain_text(payload, timeout=15000)
        assert toast.locator("img").count() == 0
        assert web_page.evaluate("() => window.__orbitXss") is None

    def test_a_message_flood_does_not_hang_the_host(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        frame = ensure_console(web_page, web_env)
        frame.evaluate(
            """() => {
              for (let i = 0; i < 1000; i += 1) {
                window.parent.postMessage({orbit:'orbit.ui.bridge/1', id:'flood-'+i,
                  method:'ui.resize', params:{height: 100000}}, '*');
              }
            }"""
        )
        web_page.wait_for_timeout(500)
        height = web_page.locator(IFRAME).evaluate("el => el.getBoundingClientRect().height")
        assert 120 <= height <= 4000
        mode = frame.evaluate("async () => (await window.orbit.request('theme.get', {})).mode")
        assert mode == "dark"


class TestAccessibility:
    """WCAG 2.2 AA: axe in the iframe and on the Host, keyboard, contrast."""

    def test_axe_finds_no_serious_violation_in_the_iframe(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        frame = ensure_console(web_page, web_env)
        frame.evaluate(AXE_SOURCE)
        violations = frame.evaluate(
            """async () => {
              const result = await axe.run(document,
                {runOnly: {type:'tag', values:['wcag2a','wcag2aa','wcag22aa']}});
              return result.violations.map(v => ({id:v.id, impact:v.impact, nodes:v.nodes.length}));
            }"""
        )
        assert [v for v in violations if v["impact"] in ("serious", "critical")] == []

    def test_axe_finds_no_serious_violation_on_the_host_web_view(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        web_page.evaluate(AXE_SOURCE)
        violations = web_page.evaluate(
            """async () => {
              const root = document.querySelector('[data-plugin-web-view]');
              const result = await axe.run(root,
                {runOnly: {type:'tag', values:['wcag2a','wcag2aa','wcag22aa']}});
              return result.violations.map(v => ({id:v.id, impact:v.impact, nodes:v.nodes.length}));
            }"""
        )
        assert [v for v in violations if v["impact"] in ("serious", "critical")] == []

    def test_text_contrast_is_at_least_aa(self, web_env: SliceEnvironment, web_page: Any) -> None:
        frame = ensure_console(web_page, web_env)
        ratio = frame.evaluate(
            """() => {
              const channels = (value) => value.match(/[\\d.]+/g).slice(0, 3).map(Number);
              const luminance = ([r, g, b]) => {
                const f = (v) => {
                  v /= 255;
                  return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
                };
                return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
              };
              const element = document.getElementById('theme-mode');
              const fg = luminance(channels(getComputedStyle(element).color));
              const bg = luminance(channels(getComputedStyle(document.body).backgroundColor));
              const [hi, lo] = fg > bg ? [fg, bg] : [bg, fg];
              return (hi + 0.05) / (lo + 0.05);
            }"""
        )
        assert ratio >= 4.5

    def test_keyboard_tab_order_inside_the_iframe(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        frame = ensure_console(web_page, web_env)
        frame.evaluate("() => document.getElementById('increment').focus()")
        web_page.keyboard.press("Tab")
        assert frame.evaluate("() => document.activeElement.id") == "notify"
        web_page.keyboard.press("Shift+Tab")
        assert frame.evaluate("() => document.activeElement.id") == "increment"

    def test_reduced_motion_is_forwarded_and_applied(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        web_page.emulate_media(reduced_motion="reduce")
        try:
            frame_locator = web_page.frame_locator(IFRAME)
            playwright_expect(frame_locator.locator("#theme-motion")).to_have_text(
                "reduced", timeout=15000
            )
            frame = ensure_console(web_page, web_env)
            assert (
                frame.evaluate("() => matchMedia('(prefers-reduced-motion: reduce)').matches")
                is True
            )
            duration = frame.evaluate(
                "() => getComputedStyle(document.getElementById('increment')).transitionDuration"
            )
            assert duration in ("0s", "0s, 0s")
        finally:
            web_page.emulate_media(reduced_motion="no-preference")


class TestBridgeNavigation:
    def test_navigation_from_the_bridge_reaches_the_declarative_view(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        frame_locator = web_page.frame_locator(IFRAME)
        frame_locator.get_by_role("button", name="Open the declarative view").click()
        web_page.wait_for_url("**/plugins/ui-lab/overview", timeout=15000)
        assert web_page.locator(IFRAME).count() == 0
        main = web_page.locator("main")
        playwright_expect(main).to_contain_text("UI Lab overview", timeout=20000)
        # The configuration edited from the web console was hot-reloaded.
        web_page.get_by_role("tab", name="Settings").click()
        playwright_expect(web_page.get_by_label("Greeting")).to_have_value(
            "Edited from the web console", timeout=15000
        )
        # Focus never stays in the removed iframe.
        assert web_page.evaluate("() => document.activeElement.tagName") != "IFRAME"

    def test_focus_returns_to_the_host_trigger_on_unmount(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        """A11Y-006: the focus goes back to the element focused at mount time."""
        web_page.goto(f"{web_env.vite.url}/plugins/ui-lab/overview")
        web_page.wait_for_selector('[data-page="plugin-view"]', timeout=30000)
        trigger = web_page.locator('nav a[href="/plugins/ui-lab/console"]').first
        trigger.focus()
        trigger.click()
        web_page.wait_for_selector(IFRAME, timeout=30000)
        frame_locator = web_page.frame_locator(IFRAME)
        playwright_expect(frame_locator.locator("#view-id")).to_have_text(
            "ui-lab.console", timeout=30000
        )
        frame_locator.get_by_role("button", name="Open the declarative view").click()
        web_page.wait_for_url("**/plugins/ui-lab/overview", timeout=15000)
        focused = web_page.evaluate(
            """() => ({tag: document.activeElement.tagName,
                       href: document.activeElement.getAttribute
                         ? document.activeElement.getAttribute('href') : null})"""
        )
        assert focused == {"tag": "A", "href": "/plugins/ui-lab/console"}


class TestDeactivation:
    """T9: deactivation unmounts the iframe and revokes the assets."""

    def test_deactivation_replaces_the_view_and_assets_return_404(
        self, web_env: SliceEnvironment, web_page: Any
    ) -> None:
        open_console(web_page, web_env)
        src = iframe_src(web_page)
        ticket = ticket_of(src)
        with web_env.core.client() as client:
            response = client.post("/api/core/plugins/ui-lab/deactivate")
        assert response.status_code == 202
        assert web_env.core.wait_plugin_state("ui-lab", ("disabled",), timeout=30.0) == "disabled"
        playwright_expect(web_page.locator(".plugin-view-banner")).to_be_visible(timeout=20000)
        assert web_page.locator(IFRAME).count() == 0
        asset = httpx.get(
            f"{web_env.core.base_url}/api/plugins/ui-lab/ui/web/{ticket}/index.html",
            timeout=15,
        )
        assert asset.status_code == 404
        # T11: the ticket never reaches the Core log.
        log = (web_env.core.home / "core-e2e.log").read_text(encoding="utf-8", errors="replace")
        assert ticket not in log
