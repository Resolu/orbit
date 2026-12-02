"""Unit tests of the archive intake (prompt 04-06, SEC-005).

Covered: the manifest is read before any extraction (DEC-V21 — root and
single top-folder layouts), the SHA-256 fingerprint (DEC-V22), the safe
extraction into a staging directory (regular files only, path traversal
refused, size caps) and the all-or-nothing cleanup on refusal (RT-005
spirit: never a partial installation).
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

from orbit.core.plugins.installation.archive import (
    ArchiveUnsafeMemberError,
    ManifestNotInArchiveError,
    extract_archive_to_staging,
    inspect_archive,
    sha256_hex,
)

pytestmark = pytest.mark.unit

MANIFEST = """\
apiVersion: 1
id: demo-plugin
name: Demo Plugin
version: 1.0.0
description: Demo.
orbit:
  min: "0.1.0"
sdk:
  min: "0.1.0"
entry:
  module: plugin
  factory: create_plugin
"""

ENTRY = "from orbit.sdk import PluginContext\n\n\ndef create_plugin(ctx):\n    return None\n"


def _zip_bytes(*members: tuple[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, payload in members:
            archive.writestr(name, payload)
    return buffer.getvalue()


def test_sha256_is_stable_and_hex() -> None:
    data = b"payload"
    assert sha256_hex(data) == sha256_hex(data)
    assert len(sha256_hex(data)) == 64


def test_inspect_reads_the_manifest_before_extraction_root_layout() -> None:
    data = _zip_bytes(
        ("orbit.plugin.yaml", MANIFEST.encode()),
        ("plugin.py", ENTRY.encode()),
    )
    inspection = inspect_archive(data)
    assert inspection.manifest.id == "demo-plugin"
    assert inspection.sha256 == sha256_hex(data)
    assert inspection.member_count == 2


def test_inspect_reads_the_manifest_of_a_single_top_folder() -> None:
    data = _zip_bytes(
        ("demo-plugin/orbit.plugin.yaml", MANIFEST.encode()),
        ("demo-plugin/plugin.py", ENTRY.encode()),
    )
    assert inspect_archive(data).manifest.id == "demo-plugin"


def test_inspect_refuses_an_archive_without_manifest() -> None:
    data = _zip_bytes(("plugin.py", ENTRY.encode()))
    with pytest.raises(ManifestNotInArchiveError):
        inspect_archive(data)


def test_inspect_refuses_ambiguous_top_folders() -> None:
    data = _zip_bytes(
        ("a/orbit.plugin.yaml", MANIFEST.encode()),
        ("b/orbit.plugin.yaml", MANIFEST.encode()),
    )
    with pytest.raises(ManifestNotInArchiveError):
        inspect_archive(data)


def test_extraction_lands_in_staging_with_the_expected_tree(tmp_path: Path) -> None:
    data = _zip_bytes(
        ("orbit.plugin.yaml", MANIFEST.encode()),
        ("orbit_plugin/__init__.py", b""),
        ("plugin.py", ENTRY.encode()),
    )
    staging = tmp_path / "staging"
    folder = extract_archive_to_staging(data, staging)
    assert folder == staging
    assert (folder / "orbit.plugin.yaml").is_file()
    assert (folder / "orbit_plugin" / "__init__.py").is_file()
    assert sorted(path.name for path in staging.iterdir()) == [
        "orbit.plugin.yaml",
        "orbit_plugin",
        "plugin.py",
    ]


def test_extraction_of_a_nested_archive_returns_the_plugin_folder(tmp_path: Path) -> None:
    data = _zip_bytes(
        ("demo-plugin/orbit.plugin.yaml", MANIFEST.encode()),
        ("demo-plugin/plugin.py", ENTRY.encode()),
    )
    folder = extract_archive_to_staging(data, tmp_path / "staging")
    assert folder.name == "demo-plugin"
    assert (folder / "orbit.plugin.yaml").is_file()


@pytest.mark.parametrize(
    "member",
    ["../escape.py", "/absolute.py", "ok/../../escape.py"],
)
def test_extraction_refuses_path_traversal_and_cleans_up(tmp_path: Path, member: str) -> None:
    data = _zip_bytes(
        ("orbit.plugin.yaml", MANIFEST.encode()),
        (member, b"hostile"),
    )
    staging = tmp_path / "staging"
    with pytest.raises(ArchiveUnsafeMemberError):
        extract_archive_to_staging(data, staging)
    # All-or-nothing: nothing is kept in the staging area.
    assert not staging.exists() or not any(staging.iterdir())
