"""Integration tests of the archive installation (prompt 04-06).

The scenarios run on the real wired stack (storage → registry → loader →
bus → lifecycle manager → pipeline): the SEC-005 preflight report is built
without touching the registry, the RT-005 dependency conflict blocks the
installation with an explicit report and never registers anything, and a
valid archive installs through the same pipeline as a folder drop (same
states, same auto-activation policy).
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

from orbit.core.manifest.parser import ManifestParseError
from orbit.core.plugins.installation.archive import (
    ManifestNotInArchiveError,
    extract_archive_to_staging,
    inspect_archive,
)
from orbit.core.plugins.registry.states import PluginState

pytestmark = pytest.mark.integration

MANIFEST = """\
apiVersion: 1
id: demo-archive
name: Demo Archive
version: 1.0.0
description: Plugin installed from an archive.
orbit:
  min: "0.1.0"
sdk:
  min: "0.1.0"
entry:
  module: plugin
  factory: create_plugin
"""

ENTRY = """\
def create_plugin():
    class Plugin:
        async def on_initialize(self, ctx):
            pass

        async def on_start(self, ctx):
            pass

        async def on_stop(self, ctx):
            pass

    return Plugin()
"""


def _zip_bytes(*members: tuple[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, payload in members:
            archive.writestr(name, payload)
    return buffer.getvalue()


def _archive(*, packages: str = "") -> bytes:
    manifest = MANIFEST
    if packages:
        manifest += f"dependencies:\n  packages:\n{packages}"
    return _zip_bytes(
        ("orbit.plugin.yaml", manifest.encode()),
        ("plugin.py", ENTRY.encode()),
    )


class TestArchiveIntake:
    async def test_preflight_reports_without_registering(self, installation_stack_factory) -> None:
        stack = await installation_stack_factory()
        report = stack.pipeline.preflight_archive(_archive())

        assert report.plugin_id == "demo-archive"
        assert report.name == "Demo Archive"
        assert report.execution_mode == "in-process"
        assert report.manifest_valid is True
        assert report.dependencies_ok is True
        assert report.blocking is False
        assert report.sha256
        # Pure inspection: nothing was registered, nothing was extracted
        # into the plugins directory.
        assert stack.registry.get("demo-archive") is None
        assert not (stack.plugins_dir / "demo-archive").exists()

    async def test_install_through_the_folder_drop_pipeline(
        self, installation_stack_factory
    ) -> None:
        stack = await installation_stack_factory()
        outcome = await stack.pipeline.install_archive(_archive())

        assert outcome.kind == "installed"
        assert outcome.plugin_id == "demo-archive"
        record = stack.registry.get("demo-archive")
        assert record is not None
        assert record.state in (PluginState.INSTALLED, PluginState.ACTIVE)
        assert (stack.plugins_dir / "demo-archive" / "orbit.plugin.yaml").is_file()

    async def test_dependency_conflict_blocks_with_report_and_never_registers(
        self, installation_stack_factory
    ) -> None:
        stack = await installation_stack_factory()
        # A required package that does not exist: RT-005 must block with an
        # explicit report (never a partial installation).
        data = _archive(packages="    - name: orbit-demo-nonexistent-package-xyz\n")
        report = stack.pipeline.preflight_archive(data)

        assert report.blocking is True
        assert report.manifest_valid is True
        assert report.dependencies_ok is False
        assert any("orbit-demo-nonexistent-package-xyz" in c for c in report.dependency_conflicts)

        outcome = await stack.pipeline.install_archive(data)
        assert outcome.kind == "blocked"
        assert "RT-005" in outcome.message or "missing" in outcome.message
        assert stack.registry.get("demo-archive") is None
        assert not (stack.plugins_dir / "demo-archive").exists()

    async def test_invalid_manifest_blocks_before_any_registration(
        self, installation_stack_factory
    ) -> None:
        stack = await installation_stack_factory()
        data = _zip_bytes(("orbit.plugin.yaml", b"apiVersion: 1\nid: [unclosed\n"))
        with pytest.raises((ManifestNotInArchiveError, ManifestParseError)):
            stack.pipeline.preflight_archive(data)
        assert stack.registry.get("demo-archive") is None

    async def test_existing_destination_is_rejected(self, installation_stack_factory) -> None:
        stack = await installation_stack_factory()
        (stack.plugins_dir / "demo-archive").mkdir()
        (stack.plugins_dir / "demo-archive" / "orbit.plugin.yaml").write_text(
            MANIFEST, encoding="utf-8"
        )
        outcome = await stack.pipeline.install_archive(_archive())
        assert outcome.kind == "rejected"


class TestArchiveIntakeHelpers:
    def test_inspect_and_extract_round_trip(self, tmp_path: Path) -> None:
        data = _zip_bytes(
            ("orbit.plugin.yaml", MANIFEST.encode()),
            ("plugin.py", ENTRY.encode()),
        )
        inspection = inspect_archive(data)
        assert inspection.manifest.id == "demo-archive"
        folder = extract_archive_to_staging(data, tmp_path / "staging")
        assert (folder / "orbit.plugin.yaml").is_file()

    def test_missing_manifest_is_refused(self) -> None:
        with pytest.raises(ManifestNotInArchiveError):
            inspect_archive(_zip_bytes(("plugin.py", ENTRY.encode())))


class TestFacadeArchiveSurface:
    """The facade exposes the archive intake and the manifest metadata
    projection (arch. 03 §8: the API never bypasses the facade)."""

    async def test_install_preflight_and_metadata(self, installation_stack_factory) -> None:
        from orbit.core.plugins.manager.manager import PluginManager

        stack = await installation_stack_factory()
        facade = PluginManager(stack.registry, stack.manager, stack.pipeline, stack.bus)

        report = facade.install_preflight(_archive())
        assert report.plugin_id == "demo-archive"
        assert report.blocking is False

        outcome = await facade.install_archive(_archive())
        assert outcome.ok is True
        assert outcome.state in (PluginState.INSTALLED, PluginState.ACTIVE)

        metadata = facade.manifest_metadata("demo-archive")
        assert metadata is not None
        assert metadata.description == "Plugin installed from an archive."
        assert metadata.orbit_min == "0.1.0"
        assert metadata.author is None
