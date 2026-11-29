"""Unit tests for the safe YAML manifest parser and its type normalisation
(prompt 02-01 §5.2, arch. 05 §7, DEC-P03).

Scenarios: safe parsing (executable tags refused), YAML 1.1 surprises
neutralised (booleans ``yes/no/on/off``, timestamps, legacy octals,
sexagesimals), unquoted version strings, non-string keys rejected, broken
YAML reported with a readable message.
"""

from __future__ import annotations

from typing import Any

import pytest

from orbit.core.manifest.parser import (
    MANIFEST_FILE_NAME,
    ManifestParseError,
    parse_manifest_text,
    read_manifest_file,
)


class TestSafeParsing:
    def test_parses_a_simple_manifest(self) -> None:
        data = parse_manifest_text("apiVersion: 1\nid: demo\n")
        assert data == {"apiVersion": 1, "id": "demo"}

    def test_unquoted_semver_stays_a_string(self) -> None:
        data = parse_manifest_text("version: 1.4.2\n")
        assert data["version"] == "1.4.2"

    def test_integer_stays_an_integer(self) -> None:
        data = parse_manifest_text("apiVersion: 1\n")
        assert data["apiVersion"] == 1
        assert isinstance(data["apiVersion"], int)

    def test_arbitrary_object_tags_are_refused(self) -> None:
        with pytest.raises(ManifestParseError, match="not valid YAML"):
            parse_manifest_text("payload: !!python/object/apply:os.system ['echo pwned']")


class TestTypeNormalisation:
    """YAML 1.1 surprises are neutralised, never silently interpreted."""

    @pytest.mark.parametrize(
        ("scalar", "expected"),
        [
            ("yes", "yes"),
            ("no", "no"),
            ("on", "on"),
            ("off", "off"),
            ("Yes", "Yes"),
            ("NO", "NO"),
        ],
    )
    def test_yaml11_booleans_stay_strings(self, scalar: str, expected: str) -> None:
        data = parse_manifest_text(f"value: {scalar}\n")
        assert data["value"] == expected

    @pytest.mark.parametrize("scalar", ["true", "True", "TRUE", "false", "False", "FALSE"])
    def test_yaml12_booleans_are_booleans(self, scalar: str) -> None:
        data = parse_manifest_text(f"value: {scalar}\n")
        assert data["value"] is (scalar.lower() == "true")

    def test_dates_stay_strings(self) -> None:
        data = parse_manifest_text("released: 2026-11-29\n")
        assert data["released"] == "2026-11-29"

    def test_datetimes_stay_strings(self) -> None:
        data = parse_manifest_text("at: 2026-11-29T10:21:00Z\n")
        assert data["at"] == "2026-11-29T10:21:00Z"

    def test_legacy_octal_is_read_as_decimal(self) -> None:
        # YAML 1.2 core-schema behaviour: 017 is the decimal 17, never the
        # octal 15 (YAML 1.1 surprise).
        data = parse_manifest_text("mode: 017\n")
        assert data["mode"] == 17

    def test_explicit_octal_notation_stays_a_string(self) -> None:
        data = parse_manifest_text("mode: 0o17\n")
        assert data["mode"] == "0o17"

    def test_hexadecimal_notation_stays_a_string(self) -> None:
        data = parse_manifest_text("mode: 0x1f\n")
        assert data["mode"] == "0x1f"

    def test_sexagesimal_stays_a_string(self) -> None:
        # YAML 1.1 read 1:30 as 90; the normalised parser keeps the string.
        data = parse_manifest_text("duration: 1:30\n")
        assert data["duration"] == "1:30"

    def test_floats_and_nulls_still_resolve(self) -> None:
        data = parse_manifest_text("ratio: 1.5\nnothing: null\nnone: ~\n")
        assert data["ratio"] == 1.5
        assert data["nothing"] is None
        assert data["none"] is None

    def test_nested_structures_are_normalised(self) -> None:
        text = 'orbit:\n  min: "1.0.0"\n  max: "2.0.0"\nlist:\n  - name: pydantic\n  - yes\n'
        data = parse_manifest_text(text)
        assert data["orbit"] == {"min": "1.0.0", "max": "2.0.0"}
        assert data["list"] == [{"name": "pydantic"}, "yes"]

    def test_non_string_mapping_keys_are_rejected(self) -> None:
        with pytest.raises(ManifestParseError, match="keys must be strings"):
            parse_manifest_text("1: one\n")


class TestErrors:
    def test_broken_yaml_gives_a_readable_error(self) -> None:
        with pytest.raises(ManifestParseError, match="Manifest is not valid YAML") as excinfo:
            parse_manifest_text("id: [unclosed\n")
        assert "unclosed" in str(excinfo.value) or "line" in str(excinfo.value).lower()

    def test_empty_document_returns_none(self) -> None:
        assert parse_manifest_text("") is None
        assert parse_manifest_text("# only a comment\n") is None

    def test_read_manifest_file_reports_a_missing_file(self, tmp_path: Any) -> None:
        with pytest.raises(ManifestParseError, match="not found"):
            read_manifest_file(tmp_path / "absent" / MANIFEST_FILE_NAME)
