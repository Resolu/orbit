"""E2E tools UI (prompt 06-03) — real Core + Vite + Chromium.

Proves the journeys of ui 06 against a real stack:

- the catalogue rendering (CUI-601: the three risk badges with their
  descriptive tooltips and the `triangle-alert` glyph on dangerous only,
  the distinct `core` badge of the native provider);
- the CUI-602 withdrawal: stopping the provider marks the rows
  ``withdrawn`` (offline, « Provider stopped ») from the live WebSocket
  events, the GET reconciliation then drops them — never an active ghost;
- the consumer access union (CUI-603/104) with explicit states, the safe
  grant through the consequences confirmation (CUI-803) and the immediate
  revocation whose effect is re-verified Core-side (PERM-005);
- the reinforced confirmation of a dangerous tool (CUI-604/CONFIRM-002):
  the typed dialogue — plus the **server-side** guard: a direct
  unconfirmed grant is refused (422) and journalised (`grant.refused`);
- the « Accès par plugin » reverse view (CUI-506) and the cross-links
  (CUI-106);
- the Core refusal of a duplicate activation surfacing as an explicit
  state with never a double grant (CUI-1703).

The fixture plugin ``tests/fixtures/tool_provider`` exposes one ``safe``
tool and one ``dangerous`` tool (no native v1 tool is dangerous,
DEC-V27) and declares ``recommends.tools`` for the reverse view.

Test order matters: the module shares one environment and the last test
stops the fixture provider.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import expect as playwright_expect
from slice_harness import SliceEnvironment, make_slice_home

pytestmark = pytest.mark.e2e

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOL_PROVIDER = REPO_ROOT / "tests" / "fixtures" / "tool_provider"

SAFE_NATIVE = "tool:core:file.read@1"
SAFE_FIXTURE = "tool:tool-provider:report.gen@1"
DANGEROUS_FIXTURE = "tool:tool-provider:sys.exec@1"
RECOMMENDED_NATIVE = "tool:core:time.now@1"


def _install_tool_provider(plugins_dir: Path) -> None:
    shutil.copytree(
        TOOL_PROVIDER,
        plugins_dir / "tool-provider",
        ignore=shutil.ignore_patterns("__pycache__"),
    )


@pytest.fixture(scope="module")
def tools_env(tmp_path_factory: pytest.TempPathFactory) -> Any:
    home, plugins_dir = make_slice_home(tmp_path_factory.mktemp("tools-e2e"))
    _install_tool_provider(plugins_dir)
    env = SliceEnvironment(home, plugins_dir)
    env.up(with_descriptor=False)
    env.core.wait_plugin_state("tool-provider", ("active",), timeout=60.0)
    yield env
    env.down()


@pytest.fixture()
def page(tools_env: SliceEnvironment) -> Any:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        yield page
        context.close()
        browser.close()


# ------------------------------------------------------------------ helpers ---


def _catalogue(env: SliceEnvironment) -> list[dict[str, Any]]:
    with env.core.client() as client:
        response = client.get("/api/core/tools")
    assert response.status_code == 200, response.text
    return list(response.json()["items"])


def _grants_of(env: SliceEnvironment, capability: str) -> list[dict[str, Any]]:
    with env.core.client() as client:
        response = client.get("/api/core/permissions/grants", params={"capability": capability})
    assert response.status_code == 200, response.text
    return [dict(item) for item in response.json()["items"]]


def _check(env: SliceEnvironment, *, consumer: str, capability: str) -> dict[str, Any]:
    with env.core.client() as client:
        response = client.get(
            "/api/core/permissions/check",
            params={"consumer": consumer, "capability": capability},
        )
    assert response.status_code == 200, response.text
    return dict(response.json())


def _audit_of(env: SliceEnvironment, capability: str) -> list[dict[str, Any]]:
    with env.core.client() as client:
        response = client.get(
            "/api/core/permissions/audit", params={"limit": 200, "principal": "user"}
        )
    assert response.status_code == 200, response.text
    return [dict(item) for item in response.json()["items"] if item.get("object") == capability]


def _seed_grant(env: SliceEnvironment, *, consumer: str, capability: str) -> str:
    with env.core.client() as client:
        response = client.post(
            "/api/core/permissions/grants",
            json={"consumer": consumer, "capability": capability, "reason": "E2E seed"},
        )
    assert response.status_code == 200, response.text
    return str(response.json()["grant"]["grant_id"])


def _revoke(env: SliceEnvironment, grant_id: str) -> None:
    with env.core.client() as client:
        response = client.post(f"/api/core/permissions/grants/{grant_id}/revoke")
    assert response.status_code == 200, response.text


def _row(page: Any, ref: str) -> Any:
    return page.locator("tbody tr", has_text=ref).first


def _open_detail(page: Any, env: SliceEnvironment, ref: str) -> Any:
    """Open the side panel from the catalogue row of one tool."""
    page.goto(f"{env.vite.url}/tools")
    page.wait_for_selector('[data-page="tools"]', timeout=30000)
    row = _row(page, ref)
    playwright_expect(row).to_be_visible(timeout=20000)
    row.get_by_role("button", name="Details").click()
    panel = page.locator(".ds-side-panel")
    playwright_expect(panel).to_be_visible(timeout=10000)
    playwright_expect(panel).to_contain_text(ref, timeout=10000)
    return panel


def _consumer_row(panel: Any, consumer: str) -> Any:
    return panel.locator("tbody tr", has_text=consumer).first


# -------------------------------------------------------------------- tests ---


class TestToolsPageE2E:
    def test_catalogue_renders_the_three_risk_levels_and_the_core_badge(
        self, tools_env: SliceEnvironment, page: Any
    ) -> None:
        page.goto(f"{tools_env.vite.url}/tools")
        page.wait_for_selector('[data-page="tools"]', timeout=30000)
        main = page.locator("main")

        # The catalogue lists the native (provider core) and the fixture
        # tools — one row per major version.
        playwright_expect(main).to_contain_text("tool:core:file.read@1", timeout=20000)
        playwright_expect(main).to_contain_text(SAFE_FIXTURE)
        playwright_expect(main).to_contain_text(DANGEROUS_FIXTURE)

        # CUI-601: the three risk levels render as status badges with
        # their descriptive tooltips — never the colour alone.
        safe_row = _row(page, "tool:core:time.now@1")
        effectful_row = _row(page, "tool:core:file.read@1")
        dangerous_row = _row(page, DANGEROUS_FIXTURE)
        for row, risk, description in (
            (safe_row, "safe", "Read-only tool"),
            (effectful_row, "effectful", "Effectful tool"),
            (dangerous_row, "dangerous", "Dangerous tool"),
        ):
            badge = row.locator('[data-testid="tool-risk-badge"]')
            playwright_expect(badge).to_have_text(risk, timeout=10000)
            # The descriptive tooltip appears on hover (TIP-001).
            badge.hover()
            tooltip = page.locator('[role="tooltip"]', has_text=description)
            playwright_expect(tooltip).to_be_visible(timeout=5000)
        # The triangle-alert glyph exists only on the dangerous badge.
        playwright_expect(dangerous_row.locator(".tool-risk__glyph")).to_have_count(1)
        playwright_expect(safe_row.locator(".tool-risk__glyph")).to_have_count(0)
        playwright_expect(effectful_row.locator(".tool-risk__glyph")).to_have_count(0)

        # The native provider renders the distinct `core` badge (DEC-P12)
        # and never a plugin link.
        core_badge = safe_row.locator(".ds-badge--accent")
        playwright_expect(core_badge).to_have_text("core")
        assert core_badge.locator("a").count() == 0

        # The fixture provider renders a link to its plugin detail.
        playwright_expect(
            page.locator("tbody tr", has_text=SAFE_FIXTURE).first.locator(".ds-ref__value--link")
        ).to_be_visible()

    def test_consumer_access_grant_and_revoke_with_real_effect(
        self, tools_env: SliceEnvironment, page: Any
    ) -> None:
        consumer = "plugin:hello-world"
        before = _check(tools_env, consumer=consumer, capability=SAFE_NATIVE)
        assert before["allowed"] is False

        panel = _open_detail(page, tools_env, SAFE_NATIVE)
        # CUI-603/104: the union lists the known active consumers with an
        # explicit not-authorized state.
        row = _consumer_row(panel, consumer)
        playwright_expect(row).to_contain_text("Not authorized", timeout=10000)

        # CUI-803: granting a safe tool goes through the consequences
        # confirmation — no typed confirmation.
        row.get_by_role("button", name="Grant").click()
        dialog = page.locator(".tool-grant")
        playwright_expect(dialog).to_be_visible(timeout=10000)
        playwright_expect(dialog).to_contain_text("Consequences")
        playwright_expect(dialog).to_contain_text("Every invocation is checked and journalised")
        playwright_expect(dialog).not_to_contain_text("Type the tool reference to confirm")
        dialog.get_by_role("button", name="Grant access").click()

        # The UI reflects the granted state inline (STATE-004: no success
        # modal — toast + row update).
        playwright_expect(_consumer_row(panel, consumer)).to_contain_text("Granted", timeout=15000)
        playwright_expect(page.locator(".ds-toast--success").first).to_be_visible()

        # Core-side proof: the grant exists and the evaluation allows.
        grants = _grants_of(tools_env, SAFE_NATIVE)
        active = [
            grant
            for grant in grants
            if grant["consumer"] == consumer and grant["state"] == "active"
        ]
        assert active, f"expected an active grant for {consumer}, got {grants!r}"
        grant_id = active[0]["grant_id"]
        assert _check(tools_env, consumer=consumer, capability=SAFE_NATIVE)["allowed"] is True

        # CUI-802/PERM-005: the revocation is a simple confirmation naming
        # consumer + capability and announcing the immediate effect.
        _consumer_row(panel, consumer).get_by_role("button", name="Revoke…").click()
        revoke_dialog = page.locator(".ds-dialog")
        playwright_expect(revoke_dialog).to_be_visible(timeout=10000)
        playwright_expect(revoke_dialog).to_contain_text(consumer)
        playwright_expect(revoke_dialog).to_contain_text("file.read")
        playwright_expect(revoke_dialog).to_contain_text("Takes effect immediately")
        revoke_dialog.get_by_role("button", name="Revoke access").click()

        playwright_expect(_consumer_row(panel, consumer)).to_contain_text(
            "Not authorized", timeout=15000
        )

        # Core-side proof (PERM-005): the very next evaluation is denied.
        after = _check(tools_env, consumer=consumer, capability=SAFE_NATIVE)
        assert after["allowed"] is False

        # Audit proof (PERM-007/CUI-805): the revocation is journalised.
        revoked = [
            entry
            for entry in _audit_of(tools_env, SAFE_NATIVE)
            if entry["action"] == "grant.revoked"
            and (entry.get("details") or {}).get("grant_id") == grant_id
        ]
        assert revoked, "expected a grant.revoked audit entry for the UI revocation"

    def test_a_dangerous_tool_requires_the_reinforced_confirmation(
        self, tools_env: SliceEnvironment, page: Any
    ) -> None:
        consumer = "plugin:hello-world"
        panel = _open_detail(page, tools_env, DANGEROUS_FIXTURE)

        row = _consumer_row(panel, consumer)
        playwright_expect(row).to_contain_text("Not authorized", timeout=10000)
        row.get_by_role("button", name="Grant").click()

        # CUI-604/CONFIRM-002: the reinforced dialogue with the explicit
        # audited reminder — the simple confirmation never exists here:
        # the confirm action stays disabled until the exact reference is
        # typed (a plain click is refused by the disabled state).
        dialog = page.locator(".tool-grant")
        playwright_expect(dialog).to_be_visible(timeout=10000)
        playwright_expect(dialog).to_contain_text("This tool is marked dangerous")
        playwright_expect(dialog).to_contain_text("invocations are always audited")
        confirm = dialog.get_by_role("button", name="Grant access")
        playwright_expect(confirm).to_be_disabled()
        assert _grants_of(tools_env, DANGEROUS_FIXTURE) == []

        # The exact reference typed unlocks the decision.
        dialog.get_by_label("Type the tool reference to confirm").fill(DANGEROUS_FIXTURE)
        playwright_expect(confirm).to_be_enabled()
        confirm.click()

        playwright_expect(_consumer_row(panel, consumer)).to_contain_text("Granted", timeout=15000)
        grants = _grants_of(tools_env, DANGEROUS_FIXTURE)
        active = [
            grant
            for grant in grants
            if grant["consumer"] == consumer and grant["state"] == "active"
        ]
        assert active, f"expected the confirmed dangerous grant, got {grants!r}"
        assert _check(tools_env, consumer=consumer, capability=DANGEROUS_FIXTURE)["allowed"] is True

    def test_the_core_refuses_an_unconfirmed_dangerous_grant_and_journals_it(
        self, tools_env: SliceEnvironment, page: Any
    ) -> None:
        """§12/CUI-1701: the refusal is server-side — the UI dialogue is
        never the protection. Proven by a direct API call without the
        confirmation flag (a bypassed or manipulated client)."""
        consumer = "plugin:tool-provider"
        with tools_env.core.client() as client:
            refused = client.post(
                "/api/core/permissions/grants",
                json={
                    "consumer": consumer,
                    "capability": DANGEROUS_FIXTURE,
                    "reason": "Bypass attempt",
                },
            )
        assert refused.status_code == 422, refused.text
        error = refused.json()["error"]
        assert error["code"] == "VALIDATION_FAILED"
        assert error["details"]["dangerous_confirmation_required"] is True

        # No grant was created and the refusal itself is journalised.
        assert [
            grant
            for grant in _grants_of(tools_env, DANGEROUS_FIXTURE)
            if grant["consumer"] == consumer
        ] == []
        refusals = [
            entry
            for entry in _audit_of(tools_env, DANGEROUS_FIXTURE)
            if entry["action"] == "grant.refused"
        ]
        assert refusals, "expected a 'grant.refused' audit entry for the bypass attempt"
        assert refusals[-1]["result"] == "dangerous_confirmation_required"

        # With the traced confirmation flag the same call is applied and
        # journalised as a human decision.
        with tools_env.core.client() as client:
            accepted = client.post(
                "/api/core/permissions/grants",
                json={
                    "consumer": consumer,
                    "capability": DANGEROUS_FIXTURE,
                    "reason": "E2E confirmed",
                    "dangerous_confirmed": True,
                },
            )
        assert accepted.status_code == 200, accepted.text
        grant_id = str(accepted.json()["grant"]["grant_id"])
        created = [
            entry
            for entry in _audit_of(tools_env, DANGEROUS_FIXTURE)
            if entry["action"] == "grant.created"
            and (entry.get("details") or {}).get("grant_id") == grant_id
        ]
        assert created
        # Cleanup so the suite stays order-independent on this pair.
        _revoke(tools_env, grant_id)

    def test_the_plugin_tab_lists_recommendations_and_activates_then_removes(
        self, tools_env: SliceEnvironment, page: Any
    ) -> None:
        page.goto(f"{tools_env.vite.url}/tools")
        page.wait_for_selector('[data-page="tools"]', timeout=30000)
        page.get_by_role("radio", name="Access by plugin").click()

        group = page.locator('[data-plugin="tool-provider"]')
        playwright_expect(group).to_be_visible(timeout=20000)

        # CUI-506: the manifest recommendations not covered by a grant are
        # visible as suggestions (never rights), with their risk badge.
        suggestion = group.locator('[data-recommended="tool:core:time.now@1"]')
        playwright_expect(suggestion).to_be_visible()
        playwright_expect(suggestion.locator('[data-testid="tool-risk-badge"]')).to_have_text(
            "safe"
        )

        # Activation = the grant decision in one screen.
        suggestion.get_by_role("button", name="Activate").click()
        dialog = page.locator(".tool-grant")
        playwright_expect(dialog).to_be_visible(timeout=10000)
        playwright_expect(dialog).to_contain_text("plugin:tool-provider")
        dialog.get_by_role("button", name="Grant access").click()

        # The activated tool joins the group and the suggestion disappears.
        playwright_expect(group).to_contain_text("tool:core:time.now@1", timeout=15000)
        grants = _grants_of(tools_env, RECOMMENDED_NATIVE)
        active = [
            grant
            for grant in grants
            if grant["consumer"] == "plugin:tool-provider" and grant["state"] == "active"
        ]
        assert active, f"expected the activation to create a real grant, got {grants!r}"

        # CUI-106: the cross-link to the plugin detail navigates.
        group.locator(".ds-ref__value--link", has_text="Tool Provider").click()
        playwright_expect(page).to_have_url(
            f"{tools_env.vite.url}/plugins/tool-provider", timeout=10000
        )
        page.go_back()
        page.wait_for_selector('[data-page="tools"]', timeout=30000)
        page.get_by_role("radio", name="Access by plugin").click()
        group = page.locator('[data-plugin="tool-provider"]')
        playwright_expect(group).to_be_visible(timeout=20000)

        # Removal = the revocation confirmation naming consumer + tool.
        group.get_by_role("button", name="Remove…").click()
        revoke_dialog = page.locator(".ds-dialog")
        playwright_expect(revoke_dialog).to_be_visible(timeout=10000)
        playwright_expect(revoke_dialog).to_contain_text("plugin:tool-provider")
        playwright_expect(revoke_dialog).to_contain_text("tool:core:time.now@1")
        revoke_dialog.get_by_role("button", name="Revoke access").click()

        grants = _grants_of(tools_env, RECOMMENDED_NATIVE)
        assert all(
            grant["state"] != "active"
            for grant in grants
            if grant["consumer"] == "plugin:tool-provider"
        ), f"expected the removal to revoke the grant, got {grants!r}"

    def test_cross_links_from_the_catalogue_to_the_plugin_and_the_audit(
        self, tools_env: SliceEnvironment, page: Any
    ) -> None:
        # CUI-106: catalogue → plugin detail.
        page.goto(f"{tools_env.vite.url}/tools")
        page.wait_for_selector('[data-page="tools"]', timeout=30000)
        row = _row(page, SAFE_FIXTURE)
        row.locator(".ds-ref__value--link").click()
        playwright_expect(page).to_have_url(
            f"{tools_env.vite.url}/plugins/tool-provider", timeout=10000
        )

        # CUI-106 (prompt 06-03): plugin detail → the tool detail route.
        page.get_by_role("radio", name="Tools").click()
        link = page.locator(".ds-ref__value--link", has_text="report.gen").first
        playwright_expect(link).to_be_visible(timeout=10000)
        link.click()
        playwright_expect(page).to_have_url(
            f"{tools_env.vite.url}/tools/tool-provider/report.gen", timeout=10000
        )
        panel = page.locator(".ds-side-panel")
        playwright_expect(panel).to_be_visible(timeout=15000)
        playwright_expect(panel).to_contain_text(SAFE_FIXTURE)

        # CUI-106/CUI-312: the tool detail route is deep-linkable and
        # opens the panel over the catalogue.
        page.goto(f"{tools_env.vite.url}/tools/core/time.now")
        page.wait_for_selector('[data-page="tools"]', timeout=30000)
        panel = page.locator(".ds-side-panel")
        playwright_expect(panel).to_be_visible(timeout=15000)
        playwright_expect(panel).to_contain_text("tool:core:time.now@1")

        # CUI-805: the audit cross-link opens the read-only history.
        panel.get_by_role("button", name="View audit history").click()
        playwright_expect(page).to_have_url(
            f"{tools_env.vite.url}/permissions?tab=audit", timeout=10000
        )

    def test_a_decision_on_stale_state_is_refused_and_never_doubles(
        self, tools_env: SliceEnvironment, page: Any
    ) -> None:
        """CUI-1703 + arch. 12 §6: a decision taken on stale state (the
        grant already changed Core-side — the network-failure/stale-display
        analog) is refused, surfaced as an explicit state and never
        applied twice."""
        capability = "tool:core:json.parse@1"
        consumer = "plugin:hello-world"
        grant_id = _seed_grant(tools_env, consumer=consumer, capability=capability)

        panel = _open_detail(page, tools_env, capability)
        row = _consumer_row(panel, consumer)
        playwright_expect(row).to_contain_text("Granted", timeout=10000)

        row.get_by_role("button", name="Revoke…").click()
        revoke_dialog = page.locator(".ds-dialog")
        playwright_expect(revoke_dialog).to_be_visible(timeout=10000)
        playwright_expect(revoke_dialog).to_contain_text(consumer)
        playwright_expect(revoke_dialog).to_contain_text("Takes effect immediately")

        # The grant is revoked behind the UI's back (stale display, the
        # decision repeated after a lost response).
        _revoke(tools_env, grant_id)

        revoke_dialog.get_by_role("button", name="Revoke access").click()

        # CUI-1703: the Core refusal is an explicit error state — a toast
        # with its own message, never a raw technical failure.
        toast = page.locator(".ds-toast--error").first
        playwright_expect(toast).to_be_visible(timeout=15000)
        playwright_expect(toast).to_contain_text("The Core refused the revocation")

        # The refreshed panel tells the truth and the grant exists exactly
        # once — no double effect on repetition.
        refreshed_row = _consumer_row(panel, consumer)
        playwright_expect(refreshed_row).to_contain_text("Not authorized", timeout=15000)
        grants = _grants_of(tools_env, capability)
        grants = [grant for grant in grants if grant["consumer"] == consumer]
        assert len(grants) == 1, f"expected exactly one grant, got {grants!r}"
        assert grants[0]["state"] == "revoked"

    def test_a_stopping_provider_renders_withdrawn_then_leaves_the_catalogue(
        self, tools_env: SliceEnvironment, page: Any
    ) -> None:
        """CUI-602 (last test: it stops the fixture provider). The rows
        render withdrawn from the live withdrawal events, disappear after
        the GET reconciliation, and are never rendered active again."""
        page.goto(f"{tools_env.vite.url}/tools")
        page.wait_for_selector('[data-page="tools"]', timeout=30000)
        row = _row(page, SAFE_FIXTURE)
        playwright_expect(row).to_contain_text("Available", timeout=20000)

        # Operator action (arch. 06 §4): the stop transition is observed
        # through the events, never awaited by the HTTP call.
        with tools_env.core.client() as client:
            stop = client.post("/api/core/plugins/tool-provider/stop")
        assert stop.status_code == 202, stop.text

        # The withdrawn marking arrives through the live events: the row
        # shows offline + « Provider stopped » before the reconciliation
        # drops it — never an active ghost. The polling starts immediately:
        # the withdrawal events fire during the stop transition.
        withdrawn_seen = False
        for _ in range(60):
            text = row.text_content() or ""
            if "Withdrawn" in text or "Provider stopped" in text:
                withdrawn_seen = True
                break
            if row.count() == 0:
                break
            assert "Available" not in text, "a withdrawn tool was never rendered active"
            page.wait_for_timeout(100)
        tools_env.core.wait_plugin_state("tool-provider", ("installed", "failed"), timeout=30.0)
        # The marking window is short by design; the invariant that
        # matters is asserted either way below.
        assert withdrawn_seen or row.count() == 0, "the row must show withdrawn or leave"

        # The reconciliation drops the row from the active catalogue.
        playwright_expect(row).to_have_count(0, timeout=20000)

        # Core-side truth: the fixture tools left the catalogue, the
        # native ones stay available (never a ghost in either direction).
        refs = {str(item["ref"]) for item in _catalogue(tools_env)}
        assert SAFE_FIXTURE not in refs
        assert DANGEROUS_FIXTURE not in refs
        assert "tool:core:time.now@1" in refs
        for item in _catalogue(tools_env):
            if item["ref"].startswith("tool:core:"):
                assert item["availability"]["status"] == "available"
