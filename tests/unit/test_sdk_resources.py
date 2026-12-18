"""Unit tests of ``ctx.resources`` (prompt 03-01, STRUCT-003, I18N-001):
sandboxed reads with journalised refusals, i18n catalogue (keys, plurals,
placeholders), SDK-002/003."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from orbit.sdk._host import SdkProviders
from orbit.sdk.context import PluginContext
from orbit.sdk.errors import OperationTimeout, PermissionDenied, PluginUnloadedError

from sdk_fakes import FakeResourceProvider


@pytest.fixture(name="resources_context")
def _resources_context(tmp_path: Path) -> tuple[PluginContext, FakeResourceProvider]:
    assets = tmp_path / "assets"
    (assets / "i18n").mkdir(parents=True)
    (assets / "logo.txt").write_bytes(b"logo-bytes")
    (assets / "i18n" / "en.json").write_text(
        json.dumps(
            {
                "welcome.title": "Welcome to {name}!",
                "items.count": {"one": "{count} item", "other": "{count} items"},
                "plain": "no placeholders",
            }
        ),
        encoding="utf-8",
    )
    provider = FakeResourceProvider(root=assets)
    context = PluginContext(
        plugin_id="fake-plugin",
        plugin_version="1.0.0",
        instance_id="inst-1",
        providers=SdkProviders(resources=provider),
        operation_timeout=0.2,
    )
    return context, provider


@pytest.mark.unit
class TestSandboxedReads:
    def test_read_within_assets(self, resources_context) -> None:
        context, _provider = resources_context
        assert context.resources.read_bytes("logo.txt") == b"logo-bytes"
        assert context.resources.read_text("logo.txt") == "logo-bytes"
        assert context.resources.exists("logo.txt") is True
        assert context.resources.exists("missing.txt") is False

    async def test_async_reads(self, resources_context) -> None:
        context, _provider = resources_context
        assert await context.resources.read_bytes_async("logo.txt") == b"logo-bytes"
        assert await context.resources.read_text_async("logo.txt") == "logo-bytes"

    @pytest.mark.parametrize("bad", ["../secret.txt", "/etc/passwd", "sub/../logo.txt"])
    def test_escape_refused_and_journalised(self, resources_context, bad: str) -> None:
        context, provider = resources_context
        with pytest.raises(PermissionDenied):
            context.resources.read_text(bad)
        with pytest.raises(PermissionDenied):
            context.resources.read_bytes(bad)
        assert provider.journal, "every escape attempt must be journalised (STRUCT-003)"

    def test_unknown_asset_raises_file_not_found(self, resources_context) -> None:
        context, _provider = resources_context
        with pytest.raises(FileNotFoundError):
            context.resources.read_text("missing.txt")


@pytest.mark.unit
class TestI18n:
    def test_placeholders(self, resources_context) -> None:
        context, _provider = resources_context
        assert context.resources.i18n.t("welcome.title", name="Orbit") == "Welcome to Orbit!"

    def test_plurals(self, resources_context) -> None:
        context, _provider = resources_context
        assert context.resources.i18n.t("items.count", count=1) == "1 item"
        assert context.resources.i18n.t("items.count", count=3) == "3 items"
        assert context.resources.i18n.t("items.count", count=0) == "0 items"

    def test_unknown_key_fails_loud(self, resources_context) -> None:
        context, _provider = resources_context
        with pytest.raises(KeyError):
            context.resources.i18n.t("no.such.key")

    def test_missing_placeholder_fails_loud(self, resources_context) -> None:
        context, _provider = resources_context
        with pytest.raises(ValueError, match="placeholder"):
            context.resources.i18n.t("welcome.title")

    def test_plural_key_without_count_fails_loud(self, resources_context) -> None:
        context, _provider = resources_context
        with pytest.raises(ValueError, match="pluralised"):
            context.resources.i18n.t("items.count")

    def test_missing_locale_file_fails_loud(self, resources_context) -> None:
        context, _provider = resources_context
        with pytest.raises(FileNotFoundError):
            context.resources.i18n.t("plain", locale="fr")


@pytest.mark.unit
class TestResourcesSdk002:
    async def test_reads_raise_after_destroy(self, resources_context) -> None:
        context, _provider = resources_context
        context._invalidate()
        with pytest.raises(PluginUnloadedError):
            context.resources.read_text("logo.txt")
        with pytest.raises(PluginUnloadedError):
            await context.resources.read_bytes_async("logo.txt")
        with pytest.raises(PluginUnloadedError):
            context.resources.exists("logo.txt")
        with pytest.raises(PluginUnloadedError):
            context.resources.i18n.t("plain")
