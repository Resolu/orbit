"""Unit tests for the typed manifest model (prompt 02-01 §5.3).

Scenarios: SemVer 2.0.0 parsing and precedence (prereleases, build metadata
ignored, numeric-before-alphanumeric), immutability of ``PluginManifest``,
normalised defaults, field mapping from the manifest keys.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError as PydanticValidationError

from orbit.core.manifest.model import PluginManifest, SemVer
from orbit.core.manifest.parser import parse_manifest_text

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "examples" / "manifests"

MINIMAL_DICT: dict[str, Any] = {
    "apiVersion": 1,
    "id": "hello-world",
    "name": "Hello World",
    "version": "0.1.0",
    "description": "Plugin d'exemple minimal.",
    "orbit": {"min": "1.0.0"},
    "sdk": {"min": "1.0.0"},
    "entry": {"module": "plugin", "factory": "create_plugin"},
}


class TestSemVer:
    @pytest.mark.parametrize(
        "text",
        [
            "1.0.0",
            "0.1.0",
            "2.10.33",
            "1.0.0-alpha",
            "1.0.0-alpha.1",
            "1.0.0-0.3.7",
            "1.0.0-x.7.z.92",
            "1.0.0-alpha+001",
            "1.0.0+20130313144700",
            "1.0.0-beta+exp.sha.5114f85",
        ],
    )
    def test_parses_valid_versions(self, text: str) -> None:
        assert str(SemVer.parse(text)) == text

    @pytest.mark.parametrize(
        "text",
        ["1.0", "1", "v1.0.0", "01.0.0", "1.0.0-", "1.0.0+", "1.0.0-01", "1.0.0.1", ""],
    )
    def test_rejects_invalid_versions(self, text: str) -> None:
        with pytest.raises(ValueError, match="Invalid SemVer"):
            SemVer.parse(text)

    @pytest.mark.parametrize(
        ("lower", "higher"),
        [
            ("1.0.0", "1.0.1"),
            ("1.0.0", "1.1.0"),
            ("1.0.0", "2.0.0"),
            ("1.0.0-alpha", "1.0.0"),
            ("1.0.0-alpha", "1.0.0-alpha.1"),
            ("1.0.0-alpha.1", "1.0.0-alpha.beta"),
            ("1.0.0-alpha.beta", "1.0.0-beta"),
            ("1.0.0-beta", "1.0.0-beta.2"),
            ("1.0.0-beta.2", "1.0.0-beta.11"),
            ("1.0.0-beta.11", "1.0.0-rc.1"),
            ("1.0.0-rc.1", "1.0.0"),
        ],
    )
    def test_precedence_ordering(self, lower: str, higher: str) -> None:
        assert SemVer.parse(lower) < SemVer.parse(higher)
        assert SemVer.parse(higher) > SemVer.parse(lower)

    def test_build_metadata_is_ignored_by_precedence(self) -> None:
        assert SemVer.parse("1.0.0+build.1") == SemVer.parse("1.0.0+build.2")
        assert SemVer.parse("1.0.0+build.1") <= SemVer.parse("1.0.0")
        assert not (SemVer.parse("1.0.0+build.1") < SemVer.parse("1.0.0"))

    def test_numeric_identifiers_are_lower_than_alphanumeric(self) -> None:
        assert SemVer.parse("1.0.0-1") < SemVer.parse("1.0.0-alpha")

    def test_equality_and_hash_use_precedence(self) -> None:
        assert SemVer.parse("1.0.0+exp") == SemVer.parse("1.0.0")
        assert hash(SemVer.parse("1.0.0+exp")) == hash(SemVer.parse("1.0.0"))

    def test_equality_with_other_types_is_not_implemented(self) -> None:
        assert SemVer.parse("1.0.0").__eq__("1.0.0") is NotImplemented


class TestPluginManifest:
    def test_builds_from_a_minimal_valid_dict(self) -> None:
        manifest = PluginManifest.from_dict(MINIMAL_DICT)
        assert manifest.api_version == 1
        assert manifest.id == "hello-world"
        assert manifest.version == SemVer.parse("0.1.0")
        assert isinstance(manifest.version, SemVer)
        assert manifest.orbit_min == SemVer.parse("1.0.0")
        assert manifest.orbit_max is None
        assert manifest.sdk_min == SemVer.parse("1.0.0")
        assert manifest.entry_module == "plugin"
        assert manifest.entry_factory == "create_plugin"
        # Documented defaults (arch. 05 §3).
        assert manifest.runtime.mode == "in-process"
        assert manifest.runtime.cpu_heavy is False

    def test_is_immutable(self) -> None:
        manifest = PluginManifest.from_dict(MINIMAL_DICT)
        with pytest.raises(PydanticValidationError):
            manifest.id = "other"  # type: ignore[misc]

    def test_rejects_an_invalid_version_string(self) -> None:
        data = dict(MINIMAL_DICT)
        data["version"] = "not-a-version"
        with pytest.raises(ValueError, match="Invalid SemVer"):
            PluginManifest.from_dict(data)

    def test_maps_nested_declarations(self) -> None:
        text = (
            "apiVersion: 1\n"
            "id: demo\n"
            "name: Demo\n"
            "version: 1.0.0\n"
            "description: Demo plugin.\n"
            'orbit:\n  min: "1.0.0"\n  max: "2.0.0"\n'
            'sdk:\n  min: "1.0.0"\n'
            "entry:\n  module: plugin\n  factory: create_plugin\n"
            'runtime:\n  mode: subprocess\n  cpu_heavy: true\n  python: ">=3.12"\n'
            "dependencies:\n"
            '  python: ">=3.12"\n'
            "  packages:\n"
            '    - name: pydantic\n      version: ">=2.5"\n'
            "    - name: rich\n      optional: true\n"
            "  system:\n    - name: git\n      reason: clone\n"
            "permissions:\n  recommended:\n    - tool:core.http-request\n"
            "capabilities:\n"
            '  - kind: api\n    name: pulls\n    version: "1"\n'
            "  - kind: generic\n    name: feed\n    contract: schemas/feed.json\n"
            "ui:\n"
            '  entry: "orbit://plugins/demo/"\n'
            "  navigation:\n"
            "    - id: demo.view\n      label: Demo\n      icon: bot\n"
            "      route: /plugins/demo\n      permission: plugin.demo.view\n"
            "  notifications:\n"
            '    - id: demo.event\n      targets: ["/plugins/demo"]\n'
            "config:\n  schema: schemas/config.schema.json\n  defaults:\n    interval: 30\n"
            "recommends:\n  tools:\n    - tool:core.file-read\n"
        )
        manifest = PluginManifest.from_dict(parse_manifest_text(text))
        assert manifest.runtime.mode == "subprocess"
        assert manifest.runtime.cpu_heavy is True
        assert manifest.runtime.python == ">=3.12"
        assert manifest.orbit_max == SemVer.parse("2.0.0")
        assert [package.name for package in manifest.dependencies_packages] == [
            "pydantic",
            "rich",
        ]
        assert manifest.dependencies_packages[1].optional is True
        assert manifest.dependencies_system[0].name == "git"
        assert manifest.recommended_permissions == ("tool:core.http-request",)
        assert manifest.capabilities[0].kind == "api"
        assert manifest.capabilities[1].contract == "schemas/feed.json"
        assert manifest.ui is not None
        assert manifest.ui.navigation[0].icon == "bot"
        assert manifest.ui.navigation[0].permission == "plugin.demo.view"
        assert manifest.ui.notifications[0].targets == ("/plugins/demo",)
        assert manifest.config_schema_path == "schemas/config.schema.json"
        assert manifest.config_defaults == {"interval": 30}
        assert manifest.recommended_tools == ("tool:core.file-read",)

    def test_absent_ui_section_is_none(self) -> None:
        manifest = PluginManifest.from_dict(MINIMAL_DICT)
        assert manifest.ui is None
