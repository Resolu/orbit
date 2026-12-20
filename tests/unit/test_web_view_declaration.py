"""Web view declaration in the manifest: schema, model and installation.

Prompt 15-02 (spec 15-01 §3.2/§5.8): a view declares ``renderer: web`` with an
entry page, an asset root, bridge capabilities and a bridge major version.
Additive and backward compatible: a view without a declaration stays
declarative. Invalid declarations are refused with a readable cause, never
silently ignored.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError as PydanticValidationError

from orbit.core.manifest.model import PluginManifest, SemVer
from orbit.core.manifest.validation import ValidationControl, validate_manifest
from orbit.core.ui.web import WEB_ASSETS_MAX_BYTES

pytestmark = pytest.mark.unit

CORE_1_X = SemVer.parse("1.2.0")
SDK_1_X = SemVer.parse("1.2.0")

ENTRY_HTML = '<!doctype html><script src="./__orbit__/bridge.js"></script>'


def _manifest_text(navigation: str, *, ui_version: str = "1.1.0") -> str:
    return f"""\
apiVersion: 1
id: web-demo
name: Web Demo
version: 0.1.0
description: Web view fixture.
orbit:
  min: "0.1.0"
sdk:
  min: "1.0.0"
entry:
  module: plugin
  factory: create_plugin
ui:
  version: "{ui_version}"
  navigation:
{navigation}
"""


WEB_NAV = """\
    - id: dashboard
      label: Dashboard
      route: /plugins/web-demo/dashboard
      renderer: web
      web:
        entry: index.html
        bridge: [theme, navigate]
"""

DECLARATIVE_NAV = """\
    - id: history
      label: History
      route: /plugins/web-demo/history
"""


def _write_plugin(
    tmp_path: Path,
    navigation: str,
    *,
    files: dict[str, str | bytes] | None = None,
) -> Path:
    plugin_dir = tmp_path / "web-demo"
    plugin_dir.mkdir()
    (plugin_dir / "orbit.plugin.yaml").write_text(_manifest_text(navigation), encoding="utf-8")
    (plugin_dir / "plugin.py").write_text("", encoding="utf-8")
    for relative, content in (files or {}).items():
        path = plugin_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
    return plugin_dir


def _validate(plugin_dir: Path):
    return validate_manifest(plugin_dir, core_version=CORE_1_X, sdk_version=SDK_1_X)


def _valid_web_plugin(tmp_path: Path, navigation: str = WEB_NAV) -> Path:
    return _write_plugin(tmp_path, navigation, files={"web/index.html": ENTRY_HTML})


# --- Schema ------------------------------------------------------------------


class TestSchema:
    def test_valid_web_view_is_accepted(self, tmp_path: Path) -> None:
        result = _validate(_valid_web_plugin(tmp_path))
        assert result.ok, result.issues
        assert result.manifest is not None
        item = result.manifest.ui.navigation[0]  # type: ignore[union-attr]
        assert item.renderer == "web"
        assert item.web is not None
        assert item.web.assets == "web"
        assert item.web.entry == "index.html"
        assert item.web.bridge == ("theme", "navigate")
        assert item.web.bridge_version == "1"
        assert item.web.title is None

    def test_declarative_view_is_unchanged(self, tmp_path: Path) -> None:
        plugin_dir = _write_plugin(tmp_path, DECLARATIVE_NAV)
        result = _validate(plugin_dir)
        assert result.ok, result.issues
        assert result.manifest is not None
        item = result.manifest.ui.navigation[0]  # type: ignore[union-attr]
        assert item.renderer == "declarative"
        assert item.web is None

    def test_entry_is_required_when_renderer_is_web(self, tmp_path: Path) -> None:
        navigation = """\
    - id: dashboard
      label: Dashboard
      route: /plugins/web-demo/dashboard
      renderer: web
      web:
        bridge: [notify]
"""
        result = _validate(_write_plugin(tmp_path, navigation))
        assert not result.ok
        assert result.manifest is None
        issue = result.issues[0]
        assert issue.control is ValidationControl.SYNTAX
        assert "entry" in issue.message

    def test_web_is_forbidden_on_a_declarative_view(self, tmp_path: Path) -> None:
        navigation = """\
    - id: history
      label: History
      route: /plugins/web-demo/history
      renderer: declarative
      web:
        entry: index.html
"""
        result = _validate(
            _write_plugin(tmp_path, navigation, files={"web/index.html": ENTRY_HTML})
        )
        assert not result.ok
        assert result.issues[0].control is ValidationControl.SYNTAX

    def test_web_without_renderer_is_refused(self, tmp_path: Path) -> None:
        navigation = """\
    - id: history
      label: History
      route: /plugins/web-demo/history
      web:
        entry: index.html
"""
        result = _validate(
            _write_plugin(tmp_path, navigation, files={"web/index.html": ENTRY_HTML})
        )
        assert not result.ok

    def test_unknown_renderer_is_refused(self, tmp_path: Path) -> None:
        navigation = """\
    - id: history
      label: History
      route: /plugins/web-demo/history
      renderer: canvas
"""
        result = _validate(_write_plugin(tmp_path, navigation))
        assert not result.ok
        assert result.issues[0].control is ValidationControl.SYNTAX

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("assets", "../escape"),
            ("assets", "/absolute"),
            ("assets", "web/./nested"),
            ("entry", "sub\\index.html"),
        ],
    )
    def test_unsafe_paths_are_refused(self, tmp_path: Path, field: str, value: str) -> None:
        navigation = WEB_NAV
        if field == "assets":
            navigation += f"        assets: {value}\n"
        else:
            navigation = navigation.replace("entry: index.html", f"entry: {value}")
        result = _validate(
            _write_plugin(tmp_path, navigation, files={"web/index.html": ENTRY_HTML})
        )
        assert not result.ok

    def test_unknown_bridge_capability_is_refused(self, tmp_path: Path) -> None:
        navigation = WEB_NAV.replace("[theme, navigate]", "[theme, root]")
        result = _validate(_valid_web_plugin(tmp_path, navigation))
        assert not result.ok
        assert result.issues[0].control is ValidationControl.SYNTAX

    def test_duplicate_bridge_capability_is_refused(self, tmp_path: Path) -> None:
        navigation = WEB_NAV.replace("[theme, navigate]", "[notify, notify]")
        result = _validate(_valid_web_plugin(tmp_path, navigation))
        assert not result.ok
        assert result.issues[0].control is ValidationControl.SYNTAX

    def test_config_write_requires_config_read(self, tmp_path: Path) -> None:
        navigation = WEB_NAV.replace("[theme, navigate]", "[config.write]")
        result = _validate(_valid_web_plugin(tmp_path, navigation))
        assert not result.ok
        issue = result.issues[0]
        assert issue.control is ValidationControl.COHERENCE
        assert "config.read" in issue.message

    def test_incompatible_bridge_major_is_refused(self, tmp_path: Path) -> None:
        navigation = WEB_NAV + '        bridge_version: "2"\n'
        result = _validate(_valid_web_plugin(tmp_path, navigation))
        assert not result.ok
        issue = result.issues[0]
        assert issue.control is ValidationControl.COHERENCE
        assert "bridge_version" in (issue.field or "")


# --- Installation checks ------------------------------------------------------


class TestInstallation:
    def test_missing_entry_file_is_refused(self, tmp_path: Path) -> None:
        plugin_dir = _write_plugin(tmp_path, WEB_NAV)
        result = _validate(plugin_dir)
        assert not result.ok
        issue = result.issues[0]
        assert issue.control is ValidationControl.STRUCTURE
        assert "does not exist" in issue.message

    def test_symlink_in_the_asset_tree_is_refused(self, tmp_path: Path) -> None:
        plugin_dir = _valid_web_plugin(tmp_path)
        outside = tmp_path / "outside.js"
        outside.write_text("alert(1)", encoding="utf-8")
        (plugin_dir / "web" / "linked.js").symlink_to(outside)
        result = _validate(plugin_dir)
        assert not result.ok
        issue = result.issues[0]
        assert issue.control is ValidationControl.STRUCTURE
        assert "Symbolic link" in issue.message

    def test_reserved_runtime_directory_is_refused(self, tmp_path: Path) -> None:
        plugin_dir = _valid_web_plugin(tmp_path)
        runtime = plugin_dir / "web" / "__orbit__"
        runtime.mkdir()
        (runtime / "bridge.js").write_text("", encoding="utf-8")
        result = _validate(plugin_dir)
        assert not result.ok
        assert "reserved runtime directory" in result.issues[0].message

    def test_forbidden_extension_is_refused(self, tmp_path: Path) -> None:
        plugin_dir = _valid_web_plugin(tmp_path)
        (plugin_dir / "web" / "app.wasm").write_bytes(b"\x00asm")
        result = _validate(plugin_dir)
        assert not result.ok
        issue = result.issues[0]
        assert issue.control is ValidationControl.STRUCTURE
        assert ".wasm" in issue.message

    def test_asset_quota_is_enforced(self, tmp_path: Path) -> None:
        plugin_dir = _valid_web_plugin(tmp_path)
        big = plugin_dir / "web" / "big.bin"
        with big.open("wb") as stream:
            stream.truncate(WEB_ASSETS_MAX_BYTES + 1)
        result = _validate(plugin_dir)
        assert not result.ok
        # .bin is also outside the whitelist; the quota cause is reported too.
        messages = " ".join(issue.message for issue in result.issues)
        assert "quota" in messages

    def test_entry_reference_warning_does_not_fail_installation(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        plugin_dir = _write_plugin(
            tmp_path, WEB_NAV, files={"web/index.html": "<html>no bridge</html>"}
        )
        with caplog.at_level("WARNING", logger="orbit.core.manifest.validation"):
            result = _validate(plugin_dir)
        assert result.ok, result.issues
        assert "WEB-SESSION-005" in caplog.text


# --- Model --------------------------------------------------------------------


def _model_dict(navigation: dict[str, Any]) -> dict[str, Any]:
    return {
        "apiVersion": 1,
        "id": "web-demo",
        "name": "Web Demo",
        "version": "0.1.0",
        "description": "Web view fixture.",
        "orbit": {"min": "0.1.0"},
        "sdk": {"min": "1.0.0"},
        "entry": {"module": "plugin", "factory": "create_plugin"},
        "ui": {"version": "1.1.0", "navigation": [navigation]},
    }


class TestModel:
    def test_web_declaration_defaults(self) -> None:
        manifest = PluginManifest.from_dict(
            _model_dict(
                {
                    "id": "dashboard",
                    "label": "Dashboard",
                    "route": "/plugins/web-demo/dashboard",
                    "renderer": "web",
                    "web": {"entry": "index.html"},
                }
            )
        )
        assert manifest.ui is not None
        item = manifest.ui.navigation[0]
        assert item.web is not None
        assert item.web.assets == "web"
        assert item.web.bridge == ()
        assert item.web.bridge_version == "1"

    def test_web_renderer_requires_a_web_declaration(self) -> None:
        with pytest.raises(PydanticValidationError, match="WEB-005"):
            PluginManifest.from_dict(
                _model_dict(
                    {
                        "id": "dashboard",
                        "label": "Dashboard",
                        "route": "/plugins/web-demo/dashboard",
                        "renderer": "web",
                    }
                )
            )

    def test_declarative_renderer_forbids_a_web_declaration(self) -> None:
        with pytest.raises(PydanticValidationError, match="WEB-005"):
            PluginManifest.from_dict(
                _model_dict(
                    {
                        "id": "history",
                        "label": "History",
                        "route": "/plugins/web-demo/history",
                        "web": {"entry": "index.html"},
                    }
                )
            )
