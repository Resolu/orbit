"""`[server] allowed_frame_ancestors` and the web-view CSP (15-11).

The web view is served with ``frame-ancestors`` limited to the Host origins.
In development the Host is served by Vite on another origin than the Core, so
the operator can declare it explicitly; a wildcard or a non-origin value is
refused. These tests pin the contract the E2E depends on.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from orbit.core.config.schema import ServerConfig
from orbit.core.ui.web_assets import (
    _asset_origin,
    _content_security_policy,
    _host_origins,
)

CORE_ORIGIN = "http://127.0.0.1:8420"
VITE_ORIGIN = "http://127.0.0.1:5173"


class TestServerConfig:
    def test_the_field_defaults_to_empty(self) -> None:
        assert ServerConfig().allowed_frame_ancestors == ()

    def test_origins_are_normalized_and_deduplicated(self) -> None:
        config = ServerConfig(allowed_frame_ancestors=(f"{VITE_ORIGIN}/", VITE_ORIGIN, CORE_ORIGIN))
        assert config.allowed_frame_ancestors == (VITE_ORIGIN, CORE_ORIGIN)

    @pytest.mark.parametrize(
        "bad",
        [
            "*",
            "http://127.0.0.1:5173/path",
            "http://127.0.0.1:5173?query=1",
            "ftp://127.0.0.1",
            "http://user:secret@127.0.0.1:5173",
            "not-an-origin",
            "",
        ],
    )
    def test_invalid_origins_are_refused(self, bad: str) -> None:
        with pytest.raises(ValidationError):
            ServerConfig(allowed_frame_ancestors=(bad,))


class TestFrameAncestorsPolicy:
    def test_the_core_and_desktop_origins_are_kept(self) -> None:
        assert _host_origins(CORE_ORIGIN) == (
            f"{CORE_ORIGIN} tauri://localhost http://tauri.localhost https://tauri.localhost"
        )

    def test_the_extra_origin_is_appended_once(self) -> None:
        origins = _host_origins(CORE_ORIGIN, (VITE_ORIGIN, VITE_ORIGIN))
        assert origins.split().count(VITE_ORIGIN) == 1
        assert origins.startswith(CORE_ORIGIN)

    def test_the_csp_carries_the_configured_origin(self) -> None:
        asset_base = f"{CORE_ORIGIN}/api/plugins/ui-lab/ui/web/ticket"
        origins = _host_origins(CORE_ORIGIN, (VITE_ORIGIN,))
        policy = _content_security_policy(asset_base, origins)
        assert f"frame-ancestors {origins};" in policy
        assert VITE_ORIGIN in policy
        assert "frame-ancestors *" not in policy


class TestAssetOrigin:
    """The CSP source of the assets must be the document origin."""

    def test_the_configured_request_origin_is_used(self) -> None:
        origins = _host_origins(CORE_ORIGIN, (VITE_ORIGIN,))
        assert _asset_origin(CORE_ORIGIN, origins, VITE_ORIGIN) == VITE_ORIGIN

    def test_the_core_origin_is_used_by_default(self) -> None:
        origins = _host_origins(CORE_ORIGIN, (VITE_ORIGIN,))
        assert _asset_origin(CORE_ORIGIN, origins, None) == CORE_ORIGIN
        assert _asset_origin(CORE_ORIGIN, origins, CORE_ORIGIN) == CORE_ORIGIN

    def test_an_unknown_request_origin_is_never_trusted(self) -> None:
        origins = _host_origins(CORE_ORIGIN, (VITE_ORIGIN,))
        assert _asset_origin(CORE_ORIGIN, origins, "http://evil.example") == CORE_ORIGIN
        assert _asset_origin(CORE_ORIGIN, origins, "*") == CORE_ORIGIN
