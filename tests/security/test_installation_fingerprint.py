"""Security audit 11-02 — installation report and fingerprint audit.

OQ-04(b)/DEC-V22, SEC-005, 17 §6: the installation presents an explicit report
(packages, recommended permissions, tools) in a single decision screen, and the
fingerprint of what was installed is journalised in the append-only AuditLog.
The fingerprint is **traceability, not authenticity**: it detects a later
change; it proves nothing about the publisher.
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

from orbit.core.permissions.audit import AuditAction
from orbit.core.plugins.installation.pipeline import packages_fingerprint

pytestmark = [pytest.mark.integration, pytest.mark.security]

MANIFEST = """\
apiVersion: 1
id: demo-audit
name: Demo Audit
version: 1.2.3
description: Plugin installed by the security audit.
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


def _archive() -> bytes:
    return _zip_bytes(
        ("orbit.plugin.yaml", MANIFEST.encode()),
        ("plugin.py", ENTRY.encode()),
    )


def _write_folder(plugins_dir: Path) -> Path:
    folder = plugins_dir / "demo-audit"
    folder.mkdir(parents=True)
    (folder / "orbit.plugin.yaml").write_text(MANIFEST, encoding="utf-8")
    (folder / "plugin.py").write_text(ENTRY, encoding="utf-8")
    return folder


def _install_entries(stack) -> list:
    return stack.audit.query(object="plugin:demo-audit", action=AuditAction.PLUGIN_INSTALLED.value)


async def test_archive_installation_is_fingerprinted_in_the_audit(installation_stack_factory):
    stack = await installation_stack_factory()
    outcome = await stack.pipeline.install_archive(_archive())
    assert outcome.kind == "installed"

    entries = _install_entries(stack)
    assert len(entries) == 1
    entry = entries[0]
    assert entry.principal == "core"
    assert entry.result == "installed"
    assert entry.ts

    record = stack.registry.get("demo-audit")
    assert record is not None
    # The audited folder fingerprint is the one persisted in the registry:
    # a later content change is detectable by comparison (traceability).
    assert entry.details["folder_fingerprint"] == record.folder_fingerprint
    assert entry.details["archive_sha256"]
    assert entry.details["source"] == "archive"
    assert entry.details["packages_fingerprint"] == packages_fingerprint(())
    assert entry.details["package_count"] == 0
    assert entry.details["execution_mode"] == "in-process"
    assert "not authenticity" in entry.details["provenance"]


async def test_folder_installation_is_fingerprinted_in_the_audit(installation_stack_factory):
    stack = await installation_stack_factory()
    folder = _write_folder(stack.plugins_dir)
    outcome = await stack.pipeline.install_folder(folder)
    assert outcome.kind == "installed"

    entries = _install_entries(stack)
    assert len(entries) == 1
    entry = entries[0]
    assert entry.details["source"] == "folder"
    assert entry.details["archive_sha256"] is None
    assert (
        entry.details["folder_fingerprint"] == stack.registry.get("demo-audit").folder_fingerprint
    )


async def test_blocked_installation_writes_no_install_audit(installation_stack_factory):
    stack = await installation_stack_factory()
    data = _zip_bytes(("orbit.plugin.yaml", b"apiVersion: 1\nid: [unclosed\n"))
    outcome = await stack.pipeline.install_archive(data)
    assert outcome.kind == "rejected"
    assert _install_entries(stack) == []


def test_packages_fingerprint_is_stable_and_sensitive() -> None:
    base = (("requests", ">=2.0", False), ("numpy", None, True))
    same_other_order = (("numpy", None, True), ("requests", ">=2.0", False))
    assert packages_fingerprint(base) == packages_fingerprint(same_other_order)
    assert packages_fingerprint(base) != packages_fingerprint((("requests", ">=3.0", False),))
    assert packages_fingerprint(base) != packages_fingerprint(
        (("requests", ">=2.0", True), ("numpy", None, True))
    )
    assert len(packages_fingerprint(base)) == 64
