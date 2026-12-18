"""Unit tests for the five manifest validation controls (prompt 02-01,
arch. 05 §6).

Scenarios per control (prompt §8): nominal manifests (minimal §5.1, complete
§2, subprocess §5.2), syntax (broken YAML, unknown field, apiVersion 2,
apiVersion missing, manifest absent/empty), identity (id format, id length,
duplicate id — first registered wins), compatibility (orbit.min above the
Core, orbit.max exclusive boundary, sdk.min above the SDK, absent orbit.max),
structure (entry module absent, referenced schemas absent), coherence
(capability schema absent, malformed CapabilityRef, undeclared icon,
undeclared notification target), the MANIFEST-005 trap module (no import of
plugin code) and the InstalledInvalidCause structure.
"""

from __future__ import annotations

import sys
from collections.abc import Mapping
from pathlib import Path

import pytest

from orbit.core.manifest.model import PluginManifest, SemVer
from orbit.core.manifest.validation import (
    ManifestValidation,
    ValidationControl,
    load_manifest_schema,
    validate_manifest,
    validate_plugin_directory,
)

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "examples" / "manifests"

#: Core/SDK versions the example manifests are written against (they target
#: an Orbit 1.x, see arch. 05 §2/§5).
CORE_1_X = SemVer.parse("1.2.0")
SDK_1_X = SemVer.parse("1.2.0")

MINIMAL_TEXT = (EXAMPLES_DIR / "minimal" / "orbit.plugin.yaml").read_text(encoding="utf-8")
FULL_TEXT = (EXAMPLES_DIR / "full" / "orbit.plugin.yaml").read_text(encoding="utf-8")
SUBPROCESS_TEXT = (EXAMPLES_DIR / "subprocess" / "orbit.plugin.yaml").read_text(encoding="utf-8")

EMPTY_PLUGIN_MODULE = "def create_plugin():\n    return None\n"


def make_plugin_dir(
    plugin_dir: Path,
    text: str = MINIMAL_TEXT,
    files: Mapping[str, str] | None = None,
) -> Path:
    """Create a plugin directory (with a manifest and optional extra files)."""
    plugin_dir.mkdir(parents=True)
    (plugin_dir / "orbit.plugin.yaml").write_text(text, encoding="utf-8")
    for relative, content in (files or {}).items():
        path = plugin_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return plugin_dir


def make_full_plugin_dir(tmp_path: Path, name: str = "github-connector") -> Path:
    """A complete plugin directory matching the annotated example (arch. 05 §2)."""
    schema_stub = '{"type": "object"}'
    return make_plugin_dir(
        tmp_path / name,
        text=FULL_TEXT,
        files={
            "plugin.py": EMPTY_PLUGIN_MODULE,
            "schemas/capabilities/github.list-prs.schema.json": schema_stub,
            "schemas/capabilities/pr-feed.v2.schema.json": schema_stub,
            "schemas/config.schema.json": schema_stub,
        },
    )


def make_subprocess_plugin_dir(tmp_path: Path, name: str = "heavy-ml") -> Path:
    return make_plugin_dir(
        tmp_path / name,
        text=SUBPROCESS_TEXT,
        files={
            "plugin.py": EMPTY_PLUGIN_MODULE,
            "schemas/capabilities/ml-classify.schema.json": '{"type": "object"}',
        },
    )


def validate(plugin_dir: Path, **kwargs: object) -> ManifestValidation:
    """Validate with Core/SDK 1.x versions (defaults of the example manifests)."""
    kwargs.setdefault("core_version", CORE_1_X)
    kwargs.setdefault("sdk_version", SDK_1_X)
    return validate_manifest(plugin_dir, **kwargs)  # type: ignore[arg-type]


# --- Nominal -----------------------------------------------------------------


class TestNominal:
    def test_minimal_manifest_validates(self, tmp_path: Path) -> None:  # arch. 05 §5.1
        plugin_dir = make_plugin_dir(tmp_path / "hello-world", files={"plugin.py": ""})
        result = validate(plugin_dir)
        assert result.ok
        assert result.issues == ()
        assert isinstance(result.manifest, PluginManifest)
        assert result.manifest.id == "hello-world"
        assert result.manifest.version == SemVer.parse("0.1.0")
        assert result.manifest.runtime.mode == "in-process"

    def test_complete_manifest_validates(self, tmp_path: Path) -> None:  # arch. 05 §2
        plugin_dir = make_full_plugin_dir(tmp_path)
        result = validate(plugin_dir)
        assert result.ok, result.issues
        manifest = result.manifest
        assert manifest is not None
        assert manifest.id == "github-connector"
        assert [capability.kind for capability in manifest.capabilities] == [
            "api",
            "tool",
            "mcp",
            "generic",
        ]
        assert manifest.ui is not None
        assert manifest.ui.navigation[0].permission == "plugin.github-connector.view"
        assert manifest.recommended_permissions == (
            "tool:core.http-request",
            "tool:core.file-read",
            "event:publish:github-connector.*",
            "mcp:consume:external",
        )

    def test_subprocess_manifest_validates(self, tmp_path: Path) -> None:  # arch. 05 §5.2
        plugin_dir = make_subprocess_plugin_dir(tmp_path)
        result = validate(plugin_dir)
        assert result.ok, result.issues
        assert result.manifest is not None
        assert result.manifest.runtime.mode == "subprocess"
        assert result.manifest.runtime.cpu_heavy is False

    def test_entry_module_as_a_package_is_resolved(self, tmp_path: Path) -> None:
        plugin_dir = make_plugin_dir(
            tmp_path / "packaged", files={"plugin/__init__.py": EMPTY_PLUGIN_MODULE}
        )
        result = validate(plugin_dir)
        assert result.ok, result.issues


# --- Control 1 — syntax ------------------------------------------------------


class TestSyntaxControl:
    def test_missing_manifest_file(self, tmp_path: Path) -> None:
        result = validate(tmp_path / "empty-dir")
        assert not result.ok
        assert result.manifest is None
        issue = result.issues[0]
        assert issue.control is ValidationControl.SYNTAX
        assert "not found" in issue.message

    def test_empty_manifest_file(self, tmp_path: Path) -> None:
        plugin_dir = make_plugin_dir(tmp_path / "vacuum", text="")
        result = validate(plugin_dir)
        assert not result.ok
        assert result.issues[0].control is ValidationControl.SYNTAX
        assert "empty" in result.issues[0].message

    def test_broken_yaml(self, tmp_path: Path) -> None:
        text = (EXAMPLES_DIR / "invalid" / "broken-yaml" / "orbit.plugin.yaml").read_text()
        plugin_dir = make_plugin_dir(tmp_path / "broken", text=text)
        result = validate(plugin_dir)
        assert not result.ok
        issue = result.issues[0]
        assert issue.control is ValidationControl.SYNTAX
        assert "not valid YAML" in issue.message

    def test_unknown_field_is_rejected(self, tmp_path: Path) -> None:
        text = (EXAMPLES_DIR / "invalid" / "unknown-field" / "orbit.plugin.yaml").read_text()
        plugin_dir = make_plugin_dir(tmp_path / "unknown", text=text)
        result = validate(plugin_dir)
        assert not result.ok
        issue = result.issues[0]
        assert issue.control is ValidationControl.SYNTAX
        assert issue.field == "$.branding"
        assert "Additional properties are not allowed" in issue.message

    def test_api_version_newer_than_supported_is_explicitly_rejected(
        self, tmp_path: Path
    ) -> None:  # arch. 05 §8
        text = (EXAMPLES_DIR / "invalid" / "api-version-2" / "orbit.plugin.yaml").read_text()
        plugin_dir = make_plugin_dir(tmp_path / "future", text=text)
        result = validate(plugin_dir)
        assert not result.ok
        issue = result.issues[0]
        assert issue.control is ValidationControl.SYNTAX
        assert issue.field == "apiVersion"
        assert "newer than the highest version supported" in issue.message
        assert "2" in issue.message and "1" in issue.message

    def test_missing_api_version_is_rejected(self, tmp_path: Path) -> None:
        text = "\n".join(line for line in MINIMAL_TEXT.splitlines() if "apiVersion" not in line)
        plugin_dir = make_plugin_dir(tmp_path / "no-version", text=text + "\n")
        result = validate(plugin_dir)
        assert not result.ok
        issue = result.issues[0]
        assert issue.field == "apiVersion"
        assert "must be an integer" in issue.message

    def test_api_version_as_string_is_rejected(self, tmp_path: Path) -> None:
        text = MINIMAL_TEXT.replace("apiVersion: 1", 'apiVersion: "1"')
        plugin_dir = make_plugin_dir(tmp_path / "string-version", text=text)
        result = validate(plugin_dir)
        assert not result.ok
        assert result.issues[0].field == "apiVersion"

    def test_id_longer_than_63_characters_is_rejected(self, tmp_path: Path) -> None:
        long_id = "a" * 64
        plugin_dir = make_plugin_dir(
            tmp_path / "long-id", text=MINIMAL_TEXT.replace("hello-world", long_id)
        )
        result = validate(plugin_dir)
        assert not result.ok
        assert result.issues[0].field == "$.id"


# --- Control 2 — identity ----------------------------------------------------


class TestIdentityControl:
    def test_id_against_known_ids_conflicts(self, tmp_path: Path) -> None:
        plugin_dir = make_plugin_dir(tmp_path / "hello-world")
        result = validate(plugin_dir, known_plugin_ids={"hello-world"})
        assert not result.ok
        issue = result.issues[0]
        assert issue.control is ValidationControl.IDENTITY
        assert issue.field == "id"
        assert "identifiant en conflit" in issue.message

    def test_two_directories_with_the_same_id(self, tmp_path: Path) -> None:
        # MANIFEST-002 / arch. 08 §8: the first registered plugin wins, the
        # second is rejected with the "identifiant en conflit" cause.
        plugins_dir = tmp_path / "plugins"
        plugins_dir.mkdir()
        make_plugin_dir(plugins_dir / "01-first", files={"plugin.py": ""})
        make_plugin_dir(
            plugins_dir / "02-second",
            text=(
                EXAMPLES_DIR / "invalid" / "duplicate-hello-world" / "orbit.plugin.yaml"
            ).read_text(),
        )
        results = validate_plugin_directory(plugins_dir, core_version=CORE_1_X, sdk_version=SDK_1_X)
        assert results["01-first"].ok
        second = results["02-second"]
        assert not second.ok
        issue = second.issues[0]
        assert issue.control is ValidationControl.IDENTITY
        assert "identifiant en conflit" in issue.message

    def test_directories_without_manifest_are_ignored(self, tmp_path: Path) -> None:
        plugins_dir = tmp_path / "plugins"
        plugins_dir.mkdir()
        (plugins_dir / "not-a-plugin").mkdir()
        make_plugin_dir(plugins_dir / "hello-world", files={"plugin.py": ""})
        results = validate_plugin_directory(plugins_dir, core_version=CORE_1_X, sdk_version=SDK_1_X)
        assert list(results) == ["hello-world"]
        assert results["hello-world"].ok

    def test_absent_plugins_directory_yields_no_result(self, tmp_path: Path) -> None:
        assert validate_plugin_directory(tmp_path / "absent") == {}


# --- Control 3 — compatibility -----------------------------------------------


class TestCompatibilityControl:
    def test_orbit_min_above_core_version_is_rejected(self, tmp_path: Path) -> None:
        plugin_dir = make_plugin_dir(tmp_path / "too-new")
        result = validate_manifest(plugin_dir, core_version=SemVer.parse("0.9.0"))
        assert not result.ok
        issue = result.issues[0]
        assert issue.control is ValidationControl.COMPATIBILITY
        assert issue.field == "orbit.min"
        assert "requires Orbit >= 1.0.0" in issue.message

    def test_orbit_max_is_exclusive(self, tmp_path: Path) -> None:
        # MANIFEST-003: [orbit.min, orbit.max) — the bound itself is refused.
        plugin_dir = make_full_plugin_dir(tmp_path)
        at_bound = validate_manifest(
            plugin_dir, core_version=SemVer.parse("2.0.0"), sdk_version=SDK_1_X
        )
        assert not at_bound.ok
        issue = at_bound.issues[0]
        assert issue.control is ValidationControl.COMPATIBILITY
        assert issue.field == "orbit.max"
        assert "exclusive" in issue.message

        just_below = validate_manifest(
            plugin_dir, core_version=SemVer.parse("1.9.9"), sdk_version=SDK_1_X
        )
        assert just_below.ok

    def test_absent_orbit_max_stays_compatible(self, tmp_path: Path) -> None:
        plugin_dir = make_plugin_dir(tmp_path / "hello-world", files={"plugin.py": ""})
        result = validate_manifest(
            plugin_dir, core_version=SemVer.parse("9.9.9"), sdk_version=SDK_1_X
        )
        assert result.ok, result.issues

    def test_sdk_min_above_core_sdk_is_rejected(self, tmp_path: Path) -> None:
        plugin_dir = make_full_plugin_dir(tmp_path)  # sdk.min 1.2.0
        result = validate_manifest(
            plugin_dir, core_version=CORE_1_X, sdk_version=SemVer.parse("1.0.0")
        )
        assert not result.ok
        issue = result.issues[0]
        assert issue.control is ValidationControl.COMPATIBILITY
        assert issue.field == "sdk.min"
        assert "requires Orbit SDK >= 1.2.0" in issue.message


# --- Control 4 — structure ---------------------------------------------------


class TestStructureControl:
    def test_missing_entry_module(self, tmp_path: Path) -> None:
        plugin_dir = make_plugin_dir(tmp_path / "no-module", files={})
        result = validate(plugin_dir)
        assert not result.ok
        issue = result.issues[0]
        assert issue.control is ValidationControl.STRUCTURE
        assert issue.field == "entry.module"
        assert "not found" in issue.message

    def test_missing_requirements_file(self, tmp_path: Path) -> None:
        text = MINIMAL_TEXT.replace(
            "entry:\n  module: plugin\n  factory: create_plugin\n",
            "entry:\n  module: plugin\n  factory: create_plugin\n"
            "runtime:\n  mode: subprocess\n  dependencies: requirements.txt\n",
        )
        plugin_dir = make_plugin_dir(
            tmp_path / "no-requirements", text=text, files={"plugin.py": ""}
        )
        result = validate(plugin_dir)
        assert not result.ok
        issue = result.issues[0]
        assert issue.control is ValidationControl.STRUCTURE
        assert issue.field == "runtime.dependencies"

    def test_missing_config_schema_file(self, tmp_path: Path) -> None:
        text = MINIMAL_TEXT + "config:\n  schema: schemas/config.schema.json\n"
        plugin_dir = make_plugin_dir(
            tmp_path / "no-config-schema", text=text, files={"plugin.py": ""}
        )
        result = validate(plugin_dir)
        assert not result.ok
        issue = result.issues[0]
        assert issue.control is ValidationControl.STRUCTURE
        assert issue.field == "config.schema"
        assert "not found" in issue.message

    def test_config_schema_escaping_the_plugin_dir_is_rejected(self, tmp_path: Path) -> None:
        text = MINIMAL_TEXT + "config:\n  schema: ../outside.schema.json\n"
        plugin_dir = make_plugin_dir(tmp_path / "escape-schema", text=text)
        result = validate(plugin_dir)
        assert not result.ok
        assert result.issues[0].control is ValidationControl.SYNTAX
        assert result.issues[0].field == "$.config.schema"

    def test_entry_module_pointing_outside_is_rejected(self, tmp_path: Path) -> None:
        text = MINIMAL_TEXT.replace("  module: plugin\n", "  module: sub.plugin\n")
        nested = make_plugin_dir(tmp_path / "nested-module", text=text)
        result = validate(nested)
        assert not result.ok
        assert result.issues[0].control is ValidationControl.STRUCTURE


# --- Control 5 — coherence ---------------------------------------------------


class TestCoherenceControl:
    def test_capability_input_schema_file_missing(self, tmp_path: Path) -> None:
        plugin_dir = make_subprocess_plugin_dir(tmp_path)
        text = SUBPROCESS_TEXT.replace(
            "    inputSchema: schemas/capabilities/ml-classify.schema.json",
            "    inputSchema: schemas/capabilities/absent.schema.json",
        )
        (plugin_dir / "orbit.plugin.yaml").write_text(text, encoding="utf-8")
        result = validate(plugin_dir)
        assert not result.ok
        issue = result.issues[0]
        assert issue.control is ValidationControl.COHERENCE
        assert issue.field == "capabilities[0].inputSchema"
        assert "does not exist" in issue.message

    def test_capability_contract_file_missing(self, tmp_path: Path) -> None:
        text = MINIMAL_TEXT + (
            "capabilities:\n"
            "  - kind: generic\n    name: feed\n    contract: schemas/feed.v2.schema.json\n"
        )
        plugin_dir = make_plugin_dir(tmp_path / "no-contract", text=text, files={"plugin.py": ""})
        result = validate(plugin_dir)
        assert not result.ok
        issue = result.issues[0]
        assert issue.control is ValidationControl.COHERENCE
        assert issue.field == "capabilities[0].contract"

    @pytest.mark.parametrize(
        "ref",
        [
            "core.http-request",  # no kind
            "tool",  # provider/name missing
            "tool:core.http-request@1.2",  # major must be an integer
            "tool:core http",  # forbidden character
        ],
    )
    def test_malformed_capability_ref_is_rejected(self, tmp_path: Path, ref: str) -> None:
        text = MINIMAL_TEXT.replace(
            "entry:\n", f"permissions:\n  recommended:\n    - {ref}\nentry:\n"
        )
        plugin_dir = make_plugin_dir(tmp_path / "bad-ref", text=text)
        result = validate(plugin_dir)
        assert not result.ok
        # Refused as early as the schema validation (control 1); the
        # coherence control re-checks the format as a second safety net.
        assert result.issues[0].control is ValidationControl.SYNTAX
        assert "permissions.recommended" in (result.issues[0].field or "")

    def test_undeclared_icon_is_rejected(self, tmp_path: Path) -> None:
        text = FULL_TEXT.replace("icon: git-pull-request", "icon: rainbow-unicorn")
        plugin_dir = make_plugin_dir(
            tmp_path / "bad-icon",
            text=text,
            files={
                "plugin.py": EMPTY_PLUGIN_MODULE,
                "schemas/capabilities/github.list-prs.schema.json": "{}",
                "schemas/capabilities/pr-feed.v2.schema.json": "{}",
                "schemas/config.schema.json": "{}",
            },
        )
        result = validate(plugin_dir)
        assert not result.ok
        issue = result.issues[0]
        assert issue.control is ValidationControl.COHERENCE
        assert issue.field == "ui.navigation[0].icon"
        assert "not declared" in issue.message

    def test_notification_target_not_declared_is_rejected(self, tmp_path: Path) -> None:
        text = FULL_TEXT.replace(
            'targets: ["/plugins/github-connector/pulls"]',
            'targets: ["/plugins/other-plugin/view"]',
        )
        plugin_dir = make_plugin_dir(
            tmp_path / "bad-target",
            text=text,
            files={
                "plugin.py": EMPTY_PLUGIN_MODULE,
                "schemas/capabilities/github.list-prs.schema.json": "{}",
                "schemas/capabilities/pr-feed.v2.schema.json": "{}",
                "schemas/config.schema.json": "{}",
            },
        )
        result = validate(plugin_dir)
        assert not result.ok
        issue = result.issues[0]
        assert issue.control is ValidationControl.COHERENCE
        assert "not a route declared" in issue.message


# --- MANIFEST-005: no plugin code is executed during validation --------------


class TestNoCodeExecution:
    def test_entry_module_is_never_imported(self, tmp_path: Path) -> None:
        sentinel = tmp_path / ".imported-sentinel"
        trap = (
            "from pathlib import Path\n"
            f"Path({str(sentinel)!r}).write_text('imported')\n"
            "raise RuntimeError('plugin code must never run during validation')\n"
        )
        plugin_dir = make_plugin_dir(tmp_path / "trapped", files={"plugin.py": trap})
        result = validate(plugin_dir)
        assert result.ok, result.issues
        assert not sentinel.exists(), "the entry module was executed during validation"
        assert "plugin" not in sys.modules


# --- Result and cause structures --------------------------------------------


class TestResults:
    def test_validation_result_reports_the_first_failing_control_only(self, tmp_path: Path) -> None:
        # A manifest with a syntax error: later controls do not run.
        plugin_dir = make_plugin_dir(tmp_path / "broken", text="{invalid")
        result = validate(plugin_dir)
        controls = {issue.control for issue in result.issues}
        assert controls == {ValidationControl.SYNTAX}

    def test_installed_invalid_cause_is_persistable(self, tmp_path: Path) -> None:
        plugin_dir = make_full_plugin_dir(tmp_path)
        result = validate_manifest(
            plugin_dir, core_version=SemVer.parse("3.0.0"), sdk_version=SDK_1_X
        )
        cause = result.installed_invalid_cause()
        assert cause is not None
        assert cause.control == "compatibility"
        assert cause.field == "orbit.max"
        assert cause.message
        assert cause.detected_at.endswith("+00:00")  # ISO 8601 UTC (TIME-001)
        dumped = cause.model_dump(mode="json")
        assert dumped["control"] == "compatibility"

    def test_valid_manifest_has_no_cause(self, tmp_path: Path) -> None:
        plugin_dir = make_plugin_dir(tmp_path / "hello-world", files={"plugin.py": ""})
        result = validate(plugin_dir)
        assert result.installed_invalid_cause() is None

    def test_issue_serialises_to_json(self, tmp_path: Path) -> None:
        plugin_dir = make_plugin_dir(tmp_path / "broken", text="{invalid")
        result = validate(plugin_dir)
        data = result.issues[0].to_dict()
        assert data["control"] == "syntax"
        assert isinstance(data["message"], str)

    def test_embedded_schema_is_loadable(self) -> None:
        schema = load_manifest_schema(1)
        assert schema["$id"].endswith("orbit-plugin-manifest.schema.json")
        assert schema["additionalProperties"] is False
        assert schema["properties"]["apiVersion"]["const"] == 1
        with pytest.raises(ValueError, match="No JSON Schema"):
            load_manifest_schema(2)


# --- Example fixtures (examples/manifests) stay reusable ---------------------


class TestExampleFixtures:
    @pytest.mark.parametrize(
        ("example", "control"),
        [
            ("broken-yaml", ValidationControl.SYNTAX),
            ("unknown-field", ValidationControl.SYNTAX),
            ("api-version-2", ValidationControl.SYNTAX),
            ("bad-id", ValidationControl.SYNTAX),
            ("orbit-max-reached", ValidationControl.COMPATIBILITY),
            ("missing-entry", ValidationControl.STRUCTURE),
        ],
    )
    def test_invalid_examples_fail_on_the_expected_control(
        self, tmp_path: Path, example: str, control: ValidationControl
    ) -> None:
        text = (EXAMPLES_DIR / "invalid" / example / "orbit.plugin.yaml").read_text(
            encoding="utf-8"
        )
        result = validate(make_plugin_dir(tmp_path / example, text=text))
        assert not result.ok
        assert result.issues[0].control is control

    def test_duplicate_example_conflicts_against_an_accepted_hello_world(
        self, tmp_path: Path
    ) -> None:
        text = (EXAMPLES_DIR / "invalid" / "duplicate-hello-world" / "orbit.plugin.yaml").read_text(
            encoding="utf-8"
        )
        result = validate(
            make_plugin_dir(tmp_path / "impostor", text=text), known_plugin_ids={"hello-world"}
        )
        assert not result.ok
        assert result.issues[0].control is ValidationControl.IDENTITY
