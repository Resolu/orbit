"""Unit coverage of the web session registry and asset service (prompt 15-03).

Tickets, hashing at rest, TTL/renewal/idle/absolute cap, revocation, quotas,
token bucket, invalid-ticket window and path validation (spec 15-01 §5).
"""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from orbit.core.ui.web import (
    WEB_ASSET_RATE_BURST,
    WEB_SESSION_MAX_PER_VIEW,
    WEB_SESSION_MAX_SERVED_BYTES,
    WEB_SESSION_TTL_SECONDS,
)
from orbit.core.ui.web_assets import (
    WebSessionQuotaError,
    WebSessionRegistry,
    core_public_origin,
    load_web_view_declaration,
    load_web_view_manifest_declaration,
    redact_web_ticket,
    validate_asset_path,
)

pytestmark = pytest.mark.unit

PLUGIN_ID = "web-demo"
VIEW_ID = "board"


class FakeClock:
    def __init__(self, now: float = 1_000_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _manifest(
    plugin_id: str = PLUGIN_ID,
    *,
    entry: str = "index.html",
    assets: str = "web",
    permission: str | None = None,
    renderer: str = "web",
    bridge: tuple[str, ...] = (),
) -> str:
    lines = [
        "apiVersion: 1",
        f"id: {plugin_id}",
        "name: Web Demo",
        "version: 1.0.0",
        "description: Web view test plugin.",
        "orbit:",
        '  min: "0.1.0"',
        "sdk:",
        '  min: "1.0.0"',
        "entry:",
        "  module: plugin",
        "  factory: create_plugin",
        "ui:",
        '  version: "1.1.0"',
        "  navigation:",
        "    - id: board",
        "      label: Board",
        "      icon: bot",
        f"      route: /plugins/{plugin_id}/board",
        f"      renderer: {renderer}",
    ]
    if permission is not None:
        lines.append(f"      permission: {permission}")
    if renderer == "web":
        lines += [
            "      web:",
            f"        entry: {entry}",
            f"        assets: {assets}",
            '        bridge_version: "1"',
        ]
        if bridge:
            lines.append(f"        bridge: [{', '.join(bridge)}]")
    return "\n".join(lines) + "\n"


def make_plugin(
    tmp_path: Path,
    *,
    plugin_id: str = PLUGIN_ID,
    files: dict[str, str] | None = None,
    **manifest_kwargs: Any,
) -> Path:
    plugins_dir = tmp_path / "plugins"
    plugin_dir = plugins_dir / plugin_id
    (plugin_dir / "web").mkdir(parents=True)
    (plugin_dir / "orbit.plugin.yaml").write_text(
        _manifest(plugin_id, **manifest_kwargs), encoding="utf-8"
    )
    content = (
        files
        if files is not None
        else {
            "index.html": "<!doctype html><p>web</p>",
            "app.js": "console.log('app');\n",
            "styles.css": "body{color:red}\n",
            "data.json": '{"ok":true}\n',
            "image.png": "not really a png",
        }
    )
    for relative, body in content.items():
        target = plugin_dir / "web" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    return plugins_dir


def make_registry(
    tmp_path: Path,
    *,
    clock: FakeClock | None = None,
    state: str | None = "active",
    renderer: str = "web",
    entry: str | None = "index.html",
    permission: str | None = None,
    permission_allowed: bool = True,
    **manifest_kwargs: Any,
) -> tuple[WebSessionRegistry, FakeClock]:
    plugins_dir = make_plugin(tmp_path, **manifest_kwargs)
    fake_clock = clock or FakeClock()
    view = SimpleNamespace(
        view_id=f"{PLUGIN_ID}.{VIEW_ID}",
        renderer=renderer,
        web_entry=entry,
        permission=permission,
    )
    registry = WebSessionRegistry(
        plugins_dir,
        view_lookup=lambda _plugin_id: (view,),
        plugin_state=lambda _plugin_id: state,
        permission_check=lambda _capability: permission_allowed,
        clock=fake_clock,
    )
    return registry, fake_clock


class TestCreateResolve:
    def test_create_returns_a_256_bit_ticket_and_a_session_id(self, tmp_path: Path) -> None:
        registry, _ = make_registry(tmp_path)
        grant = registry.create(PLUGIN_ID, VIEW_ID)
        assert len(grant.ticket) == 43
        assert set(grant.ticket) <= set(
            "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
        )
        assert grant.session_id.startswith("ws_")
        assert len(grant.session_id) == 35
        assert grant.renew_after_seconds == 300
        assert grant.entry_path == "index.html"
        assert grant.bridge_version == "1"
        assert grant.expires_at == 1_000_000.0 + WEB_SESSION_TTL_SECONDS

    def test_the_clear_ticket_is_never_stored(self, tmp_path: Path) -> None:
        registry, _ = make_registry(tmp_path)
        grant = registry.create(PLUGIN_ID, VIEW_ID)
        with registry._lock:
            sessions = list(registry._sessions.values())
            digests = list(registry._by_digest)
        assert all(grant.ticket not in repr(session) for session in sessions)
        assert digests == [hashlib.sha256(grant.ticket.encode("ascii")).digest()]

    def test_resolve_returns_the_session_and_unknown_is_none(self, tmp_path: Path) -> None:
        registry, _ = make_registry(tmp_path)
        grant = registry.create(PLUGIN_ID, VIEW_ID)
        session = registry.resolve(grant.ticket)
        assert session is not None
        assert session.session_id == grant.session_id
        assert session.plugin_id == PLUGIN_ID
        assert registry.resolve("A" * 43) is None
        assert registry.resolve("short") is None

    def test_resolve_updates_last_activity(self, tmp_path: Path) -> None:
        registry, clock = make_registry(tmp_path)
        grant = registry.create(PLUGIN_ID, VIEW_ID)
        clock.advance(60)
        session = registry.resolve(grant.ticket)
        assert session is not None
        assert session.last_activity_at == clock.now

    def test_declarative_view_is_refused(self, tmp_path: Path) -> None:
        registry, _ = make_registry(tmp_path, renderer="declarative")
        with pytest.raises(Exception, match="declarative"):
            registry.create(PLUGIN_ID, VIEW_ID)

    def test_inactive_plugin_is_a_409(self, tmp_path: Path) -> None:
        registry, _ = make_registry(tmp_path, state="disabled")
        with pytest.raises(Exception) as info:
            registry.create(PLUGIN_ID, VIEW_ID)
        assert getattr(info.value, "http_status", None) == 409

    def test_permission_denied_is_refused(self, tmp_path: Path) -> None:
        registry, _ = make_registry(
            tmp_path, permission="plugin:web-demo:report", permission_allowed=False
        )
        with pytest.raises(Exception, match="not granted"):
            registry.create(PLUGIN_ID, VIEW_ID)

    def test_permission_granted_opens_the_session(self, tmp_path: Path) -> None:
        registry, _ = make_registry(
            tmp_path, permission="plugin:web-demo:report", permission_allowed=True
        )
        assert registry.create(PLUGIN_ID, VIEW_ID).session_id


class TestExpiryRenewal:
    def test_ticket_expires_after_the_ttl(self, tmp_path: Path) -> None:
        registry, clock = make_registry(tmp_path)
        grant = registry.create(PLUGIN_ID, VIEW_ID)
        clock.advance(WEB_SESSION_TTL_SECONDS + 1)
        assert registry.resolve(grant.ticket) is None
        assert registry.session_count() == 0

    def test_renew_extends_the_ttl(self, tmp_path: Path) -> None:
        registry, clock = make_registry(tmp_path)
        grant = registry.create(PLUGIN_ID, VIEW_ID)
        clock.advance(600)
        expires = registry.renew(grant.session_id)
        assert expires == clock.now + WEB_SESSION_TTL_SECONDS

    def test_renew_is_capped_by_the_absolute_eight_hour_limit(self, tmp_path: Path) -> None:
        registry, clock = make_registry(tmp_path)
        grant = registry.create(PLUGIN_ID, VIEW_ID)
        absolute = clock.now + 8 * 3600
        expires: float | None = None
        for _ in range(100):
            clock.advance(600)
            expires = registry.renew(grant.session_id)
            if expires == absolute:
                break
        assert expires == absolute
        clock.advance(601)
        assert registry.resolve(grant.ticket) is None

    def test_inactivity_expires_a_session(self, tmp_path: Path) -> None:
        registry, clock = make_registry(tmp_path)
        grant = registry.create(PLUGIN_ID, VIEW_ID)
        with registry._lock:
            session = registry._sessions[grant.session_id]
            session.expires_at = clock.now + 10 * 3600
            session.absolute_expires_at = clock.now + 10 * 3600
            session.last_activity_at = clock.now - 1801
        assert registry.resolve(grant.ticket) is None

    def test_purge_expired_drops_the_session(self, tmp_path: Path) -> None:
        registry, clock = make_registry(tmp_path)
        registry.create(PLUGIN_ID, VIEW_ID)
        clock.advance(WEB_SESSION_TTL_SECONDS + 1)
        assert registry.purge_expired() == 1
        assert registry.session_count() == 0


class TestRevocationQuotas:
    def test_revoke_plugin_closes_every_session_of_the_plugin(self, tmp_path: Path) -> None:
        registry, _ = make_registry(tmp_path)
        first = registry.create(PLUGIN_ID, VIEW_ID)
        second = registry.create(PLUGIN_ID, VIEW_ID)
        assert registry.revoke_plugin(PLUGIN_ID) == 2
        assert registry.resolve(first.ticket) is None
        assert registry.resolve(second.ticket) is None

    def test_revoke_is_targeted(self, tmp_path: Path) -> None:
        registry, _ = make_registry(tmp_path)
        first = registry.create(PLUGIN_ID, VIEW_ID)
        second = registry.create(PLUGIN_ID, VIEW_ID)
        assert registry.revoke(first.session_id) is True
        assert registry.resolve(first.ticket) is None
        assert registry.resolve(second.ticket) is not None

    def test_per_view_quota_is_four(self, tmp_path: Path) -> None:
        registry, _ = make_registry(tmp_path)
        for _ in range(WEB_SESSION_MAX_PER_VIEW):
            registry.create(PLUGIN_ID, VIEW_ID)
        with pytest.raises(WebSessionQuotaError) as info:
            registry.create(PLUGIN_ID, VIEW_ID)
        assert info.value.reason == "session-limit"

    def test_a_closed_session_frees_the_quota(self, tmp_path: Path) -> None:
        registry, _ = make_registry(tmp_path)
        grants = [registry.create(PLUGIN_ID, VIEW_ID) for _ in range(4)]
        registry.revoke(grants[0].session_id)
        assert registry.create(PLUGIN_ID, VIEW_ID).session_id

    def test_per_plugin_quota_is_enforced(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from orbit.core.ui import web_assets

        monkeypatch.setattr(web_assets, "WEB_SESSION_MAX_PER_PLUGIN", 2)
        monkeypatch.setattr(web_assets, "WEB_SESSION_MAX_PER_VIEW", 4)
        registry, _ = make_registry(tmp_path)
        registry.create(PLUGIN_ID, VIEW_ID)
        registry.create(PLUGIN_ID, VIEW_ID)
        with pytest.raises(WebSessionQuotaError):
            registry.create(PLUGIN_ID, VIEW_ID)

    def test_core_quota_is_enforced(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        from orbit.core.ui import web_assets

        monkeypatch.setattr(web_assets, "WEB_SESSION_MAX_PER_CORE", 2)
        monkeypatch.setattr(web_assets, "WEB_SESSION_MAX_PER_PLUGIN", 16)
        monkeypatch.setattr(web_assets, "WEB_SESSION_MAX_PER_VIEW", 4)
        registry, _ = make_registry(tmp_path)
        registry.create(PLUGIN_ID, VIEW_ID)
        registry.create(PLUGIN_ID, VIEW_ID)
        with pytest.raises(WebSessionQuotaError):
            registry.create(PLUGIN_ID, VIEW_ID)

    def test_served_bytes_quota_closes_the_session(self, tmp_path: Path) -> None:
        registry, _ = make_registry(tmp_path)
        grant = registry.create(PLUGIN_ID, VIEW_ID)
        with registry._lock:
            registry._sessions[grant.session_id].served_bytes = WEB_SESSION_MAX_SERVED_BYTES - 1
        answer = registry.serve(plugin_id=PLUGIN_ID, ticket=grant.ticket, asset_path="app.js")
        assert answer.status_code == 404
        assert registry.resolve(grant.ticket) is None

    def test_served_bytes_accumulate(self, tmp_path: Path) -> None:
        registry, _ = make_registry(tmp_path)
        grant = registry.create(PLUGIN_ID, VIEW_ID)
        registry.serve(plugin_id=PLUGIN_ID, ticket=grant.ticket, asset_path="app.js")
        session = registry.resolve(grant.ticket)
        assert session is not None
        assert session.served_bytes == len("console.log('app');\n")


class TestRateLimits:
    def test_token_bucket_exhausts_then_refills(self, tmp_path: Path) -> None:
        registry, clock = make_registry(tmp_path)
        grant = registry.create(PLUGIN_ID, VIEW_ID)
        with registry._lock:
            session = registry._sessions[grant.session_id]
            session.rate_tokens = 1.0
            session.rate_updated_at = clock.now
        first = registry.serve(plugin_id=PLUGIN_ID, ticket=grant.ticket, asset_path="app.js")
        second = registry.serve(plugin_id=PLUGIN_ID, ticket=grant.ticket, asset_path="app.js")
        assert first.status_code == 200
        assert second.status_code == 429
        assert second.headers["Retry-After"] == "1"
        clock.advance(1)
        assert (
            registry.serve(
                plugin_id=PLUGIN_ID, ticket=grant.ticket, asset_path="app.js"
            ).status_code
            == 200
        )
        assert WEB_ASSET_RATE_BURST >= 400

    def test_repeated_invalid_tickets_are_rate_limited(self, tmp_path: Path) -> None:
        registry, _ = make_registry(tmp_path)
        statuses = [
            registry.serve(
                plugin_id=PLUGIN_ID, ticket="A" * 43, asset_path="index.html", client="10.0.0.1"
            ).status_code
            for _ in range(31)
        ]
        assert statuses[:30] == [404] * 30
        assert statuses[30] == 429


class TestThreadSafety:
    def test_concurrent_creations_never_exceed_the_quota(self, tmp_path: Path) -> None:
        registry, _ = make_registry(tmp_path)
        results: list[str] = []
        failures: list[BaseException] = []
        barrier = threading.Barrier(8)

        def worker() -> None:
            barrier.wait()
            try:
                results.append(registry.create(PLUGIN_ID, VIEW_ID).session_id)
            except WebSessionQuotaError as error:
                failures.append(error)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert len(results) == WEB_SESSION_MAX_PER_VIEW
        assert len(failures) == 4
        assert registry.session_count() == WEB_SESSION_MAX_PER_VIEW


class TestPathValidation:
    @pytest.mark.parametrize(
        "value",
        [
            "",
            "index.html",
            "assets/app.js",
            "a/b/c/d/e.txt",
            "name-with_CHARS.~1.json",
        ],
    )
    def test_accepted_paths(self, value: str) -> None:
        assert validate_asset_path(value) is not None

    @pytest.mark.parametrize(
        "value",
        [
            "../orbit.db",
            "a/../../b",
            "%2e%2e%2f",
            "a/%252e%252e/b",
            "/etc/passwd",
            "a//b",
            "a/./b",
            "a\\b",
            "a:b",
            "a\x00b",
            "a\tb",
            "caf\u00e9.html",
            "CON",
            "con.txt",
            "a/b.",
            "a/b ",
            "x" * 513,
            "/".join(["a"] * 17),
        ],
    )
    def test_refused_paths(self, value: str) -> None:
        assert validate_asset_path(value) is None

    def test_entry_and_trailing_slash_flags(self) -> None:
        assert validate_asset_path("a/") == (("a",), True)
        assert validate_asset_path("a") == (("a",), False)


class TestRuntimeHelpers:
    def test_core_public_origin_never_uses_a_wildcard_bind(self) -> None:
        assert core_public_origin("0.0.0.0", 8765) == "http://127.0.0.1:8765"
        assert core_public_origin("::", 8765) == "http://127.0.0.1:8765"
        assert core_public_origin("127.0.0.1", 9000) == "http://127.0.0.1:9000"
        assert core_public_origin("::1", 9000) == "http://[::1]:9000"

    def test_ticket_is_redacted_from_logs(self) -> None:
        ticket = "A" * 43
        text = f"GET /api/plugins/web-demo/ui/web/{ticket}/index.html HTTP/1.1"
        redacted = redact_web_ticket(text)
        assert ticket not in redacted
        assert "/ui/web/[redacted]/index.html" in redacted
        assert redact_web_ticket("no ticket here") == "no ticket here"

    def test_logging_filter_rewrites_the_record(self) -> None:
        import logging

        from orbit.core.ui.web_assets import WebTicketRedactionFilter

        ticket = "B" * 43
        record = logging.LogRecord(
            "uvicorn.access",
            logging.INFO,
            __file__,
            1,
            "GET /api/plugins/p/ui/web/%s/index.html",
            (ticket,),
            None,
        )
        WebTicketRedactionFilter().filter(record)
        assert ticket not in record.getMessage()

    def test_web_declaration_is_read_from_the_manifest(self, tmp_path: Path) -> None:
        plugins_dir = make_plugin(tmp_path, entry="app/index.html", assets="web")
        assert load_web_view_declaration(plugins_dir, PLUGIN_ID, f"{PLUGIN_ID}.board") == (
            "web",
            "app/index.html",
        )
        assert load_web_view_declaration(plugins_dir, "../evil", "x.y") is None
        assert load_web_view_declaration(plugins_dir, PLUGIN_ID, "web-demo.other") is None

    def test_full_web_declaration_carries_the_bridge_capabilities(self, tmp_path: Path) -> None:
        plugins_dir = make_plugin(tmp_path, bridge=("theme", "notify", "navigate"))
        declaration = load_web_view_manifest_declaration(
            plugins_dir, PLUGIN_ID, f"{PLUGIN_ID}.board"
        )
        assert declaration is not None
        assert declaration.assets == "web"
        assert declaration.entry == "index.html"
        assert declaration.bridge == ("theme", "notify", "navigate")
        assert declaration.bridge_version == "1"
        assert load_web_view_manifest_declaration(plugins_dir, PLUGIN_ID, "other.view") is None
