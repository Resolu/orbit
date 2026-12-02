"""Unit tests of the Core admin API — loopback authentication (prompt 04-04,
OQ-05/DEC-V23 minimal version, API-AUTH-001 refusal by default)."""

from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import ClassVar

import pytest

from orbit.core.api.auth import (
    LoopbackTokenError,
    LoopbackTokenStore,
    bearer_token_from_request,
)
from orbit.core.api.service import CoreAdminApi
from orbit.core.errors import ErrorCode, OrbitError

pytestmark = pytest.mark.unit


class TestLoopbackTokenStore:
    def test_token_generated_on_first_launch_and_persisted(self, tmp_path: Path) -> None:
        store = LoopbackTokenStore(tmp_path)

        token = store.resolve()

        assert token
        assert store.token_path.exists()
        assert store.token_path.read_text(encoding="utf-8").strip() == token
        # Regenerated tokens would break the persisted UI contract: the file
        # is created on first launch and reused afterwards.
        assert LoopbackTokenStore(tmp_path).resolve() == token

    def test_token_file_has_owner_only_permissions(self, tmp_path: Path) -> None:
        store = LoopbackTokenStore(tmp_path)
        store.resolve()

        if os.name == "posix":
            mode = stat.S_IMODE(store.token_path.stat().st_mode)
            assert mode == stat.S_IRUSR | stat.S_IWUSR

    def test_unwritable_token_file_is_a_blocking_error(self, tmp_path: Path) -> None:
        (tmp_path / "state").write_text("not a directory\n", encoding="utf-8")
        store = LoopbackTokenStore(tmp_path)

        with pytest.raises(LoopbackTokenError):
            store.resolve()

    def test_empty_token_file_is_refused(self, tmp_path: Path) -> None:
        token_path = tmp_path / "state" / "loopback-token"
        token_path.parent.mkdir(parents=True)
        token_path.write_text("  \n", encoding="utf-8")
        store = LoopbackTokenStore(tmp_path)

        with pytest.raises(LoopbackTokenError, match="empty"):
            store.resolve()

    def test_verify_accepts_only_the_exact_token(self, tmp_path: Path) -> None:
        store = LoopbackTokenStore(tmp_path)
        token = store.resolve()

        assert store.verify(token) is True
        assert store.verify(token + "x") is False
        assert store.verify(None) is False
        assert store.verify("") is False


class TestBearerExtraction:
    def test_bearer_header_is_parsed(self) -> None:
        class FakeRequest:
            headers: ClassVar[dict[str, str]] = {"authorization": "Bearer abc"}

        assert bearer_token_from_request(FakeRequest()) == "abc"  # type: ignore[arg-type]

    def test_non_bearer_scheme_is_ignored(self) -> None:
        class FakeRequest:
            headers: ClassVar[dict[str, str]] = {"authorization": "Basic abc"}

        assert bearer_token_from_request(FakeRequest()) is None  # type: ignore[arg-type]

    def test_missing_header_is_none(self) -> None:
        class FakeRequest:
            headers: ClassVar[dict[str, str]] = {}

        assert bearer_token_from_request(FakeRequest()) is None  # type: ignore[arg-type]


class TestAuthenticationRefusalByDefault:
    def test_authenticate_request_refuses_without_token(self, tmp_path: Path) -> None:
        admin = self._admin(tmp_path)

        class FakeRequest:
            headers: ClassVar[dict[str, str]] = {}
            url = type("URL", (), {"path": "/api/core/plugins"})()

        with pytest.raises(OrbitError) as excinfo:
            admin.authenticate_request(FakeRequest())  # type: ignore[arg-type]
        assert excinfo.value.code is ErrorCode.UNAUTHENTICATED

    def test_authenticate_request_accepts_the_token(self, tmp_path: Path) -> None:
        admin = self._admin(tmp_path)
        token = admin.loopback_token

        class FakeRequest:
            headers: ClassVar[dict[str, str]] = {"authorization": f"Bearer {token}"}
            url = type("URL", (), {"path": "/api/core/plugins"})()

        admin.authenticate_request(FakeRequest())  # type: ignore[arg-type]

    @staticmethod
    def _admin(tmp_path: Path) -> CoreAdminApi:
        from orbit.core.events.bus import EventBus
        from orbit.core.plugins.manager.manager import PluginManager  # noqa: F401

        return CoreAdminApi(
            home=tmp_path,
            plugin_manager=_stub_manager(),
            event_bus=EventBus(),
            plugins_data_dir=tmp_path / "data" / "plugins",
        )


def _stub_manager() -> object:
    """The auth path never touches the facade; a bare object is enough."""

    class _Stub:
        pass

    return _Stub()
