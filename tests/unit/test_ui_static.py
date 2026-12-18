"""Unit tests of the static UI serving by the Core (prompt 13-01 §8).

Covers DEC-T04 (the Core serves the web build) and DEC-T15 (restrictive CSP,
ETag/cache, content-hash versioning): entry document never cached, hashed
assets immutable, SPA fallback, directory replacement picked up without a
restart, and no file ever served outside the dedicated directory.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from orbit.core.http.app import create_core_http_app
from orbit.core.http.static_ui import CONTENT_SECURITY_POLICY, resolve_web_dir, ui_version

pytestmark = pytest.mark.unit


class _Snapshot:
    """Minimal CoreSnapshotProvider for the HTTP app factory."""

    def current_state(self) -> str:
        return "running"

    def component_states(self) -> dict[str, str]:
        return {}


@pytest.fixture
def web_dir(tmp_path: Path) -> Path:
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<!doctype html><div id='app'>v1</div>", encoding="utf-8")
    (web / "assets" / "index-ABCD1234.js").write_text("console.log('hashed')\n", encoding="utf-8")
    (web / "assets" / "plain.js").write_text("console.log('plain')\n", encoding="utf-8")
    (web / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    return web


@pytest.fixture
def app(web_dir: Path) -> FastAPI:
    return create_core_http_app(_Snapshot(), ui_web_dir=web_dir)


async def _get(app: FastAPI, path: str, headers: dict[str, str] | None = None) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get(path, headers=headers)


async def test_root_serves_index_with_csp_and_no_cache(app: FastAPI) -> None:
    response = await _get(app, "/")
    assert response.status_code == 200
    assert "v1" in response.text
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["content-security-policy"] == CONTENT_SECURITY_POLICY
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert "script-src 'self'" in response.headers["content-security-policy"]
    assert "unsafe-eval" not in response.headers["content-security-policy"]
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["etag"].startswith('"')


async def test_ui_prefix_serves_same_index(app: FastAPI) -> None:
    response = await _get(app, "/ui/")
    assert response.status_code == 200
    assert "v1" in response.text


async def test_hashed_asset_immutable_and_plain_asset_revalidated(app: FastAPI) -> None:
    hashed = await _get(app, "/assets/index-ABCD1234.js")
    assert hashed.status_code == 200
    assert hashed.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert hashed.headers["etag"]
    assert hashed.headers["content-security-policy"] == CONTENT_SECURITY_POLICY

    plain = await _get(app, "/assets/plain.js")
    assert plain.status_code == 200
    assert plain.headers["cache-control"] == "no-cache"


async def test_spa_fallback_but_not_for_api_or_missing_assets(app: FastAPI) -> None:
    spa = await _get(app, "/plugins/some-plugin")
    assert spa.status_code == 200
    assert "v1" in spa.text

    missing_asset = await _get(app, "/assets/missing.js")
    assert missing_asset.status_code == 404

    api = await _get(app, "/api/core/does-not-exist")
    assert api.status_code == 404
    assert api.headers["content-type"].startswith("application/json")
    assert "v1" not in api.text


async def test_directory_replacement_is_picked_up_without_restart(
    app: FastAPI, web_dir: Path
) -> None:
    first = await _get(app, "/")
    old_etag = first.headers["etag"]
    old_version = app.state.ui_version

    (web_dir / "index.html").write_text("<!doctype html><div id='app'>v2</div>", encoding="utf-8")

    second = await _get(app, "/")
    assert "v2" in second.text
    assert second.headers["etag"] != old_etag
    assert app.state.ui_version != old_version
    assert app.state.ui_version == ui_version(web_dir)


async def test_traversal_and_symlink_escape_are_refused(app: FastAPI, web_dir: Path) -> None:
    secret = web_dir.parent / "secret.txt"
    secret.write_text("TOP-SECRET", encoding="utf-8")

    for path in (
        "/%2e%2e/secret.txt",
        "/assets/%2e%2e/%2e%2e/secret.txt",
        "/..%2fsecret.txt",
    ):
        response = await _get(app, path)
        assert response.status_code == 404, path
        assert "TOP-SECRET" not in response.text

    link = web_dir / "link"
    link.symlink_to(secret)
    escaped_file = await _get(app, "/link")
    assert "TOP-SECRET" not in escaped_file.text

    directory_link = web_dir / "escape"
    directory_link.symlink_to(secret.parent, target_is_directory=True)
    escaped_dir = await _get(app, "/escape/secret.txt")
    assert escaped_dir.status_code == 404
    assert "TOP-SECRET" not in escaped_dir.text


def test_resolve_web_dir_default_and_override(tmp_path: Path) -> None:
    home = tmp_path / "orbit-home"
    assert resolve_web_dir(home, env={}) == home / "web"
    assert resolve_web_dir(home, env={"ORBIT_WEB_DIR": str(tmp_path / "custom")}) == (
        tmp_path / "custom"
    )


def test_ui_version_is_content_hash(tmp_path: Path) -> None:
    assert ui_version(tmp_path) is None
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("a", encoding="utf-8")
    first = ui_version(web)
    (web / "index.html").write_text("b", encoding="utf-8")
    assert first is not None and first != ui_version(web)
