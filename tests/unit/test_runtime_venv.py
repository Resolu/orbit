"""Unit tests of the prompt 03-05 venv step and rlimit declarations.

The dedicated venv is the installation-side half of RT-002: it is prepared by
the pipeline, replayable, and never writes outside ``<plugin>/.orbit/``. The
rlimit helpers are checked for honest platform reporting (ARCH-007) rather
than for simulated support on platforms without the POSIX primitives.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from orbit.core.manifest.model import PluginManifest
from orbit.core.manifest.validation import validate_manifest
from orbit.core.plugins.installation.venv import (
    SubprocessVenvPreparationStep,
    venv_python,
)
from orbit.core.runtime.limits import apply_preexec_limits, supported_limits
from orbit.core.runtime.model import PLATFORM_LIMIT_NOTE, RuntimeLimits
from orbit.core.runtime.protocol import IRuntimeManager

pytestmark = pytest.mark.unit

_MANIFEST = """\
apiVersion: 1
id: venv-probe
name: Venv Probe
version: 0.1.0
description: Dedicated venv unit fixture.
orbit:
  min: "0.1.0"
sdk:
  min: "1.0.0"
runtime:
  mode: subprocess
{runtime_extra}entry:
  module: plugin
  factory: create_plugin
{dependencies_extra}"""


def _manifest(
    folder: Path,
    *,
    runtime_extra: str = "",
    dependencies_extra: str = "",
    plugin_source: str | None = None,
) -> PluginManifest:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "orbit.plugin.yaml").write_text(
        _MANIFEST.format(runtime_extra=runtime_extra, dependencies_extra=dependencies_extra),
        encoding="utf-8",
    )
    if plugin_source is None:
        plugin_source = "def create_plugin(): return object()\n"
    (folder / "plugin.py").write_text(plugin_source, encoding="utf-8")
    validation = validate_manifest(folder)
    assert validation.ok, validation.issues
    assert validation.manifest is not None
    return validation.manifest


class _FailingInvoker:
    """Deterministic pip failure: no network, no package installation."""

    def __init__(
        self, reason: str = "No matching distribution found for absent-package-xyz"
    ) -> None:
        self.reason = reason
        self.calls: list[tuple[Path, tuple[str, ...]]] = []

    def install(self, python: Path, requirements: Sequence[str], timeout: float) -> str:
        self.calls.append((python, tuple(requirements)))
        msg = f"pip exited with code 1: {self.reason}"
        raise RuntimeError(msg)


def test_venv_step_is_idempotent_and_replayable(tmp_path: Path) -> None:
    folder = tmp_path / "venv-probe"
    manifest = _manifest(folder)
    step = SubprocessVenvPreparationStep()

    first = asyncio.run(step.prepare(manifest, folder))
    state_path = folder / ".orbit" / "venv-state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    second = asyncio.run(step.prepare(manifest, folder))

    assert first.ok and first.wired and not first.reused
    assert second.ok and second.wired and second.reused
    assert second.venv_path == first.venv_path
    assert state["plugin_id"] == "venv-probe" and state["mode"] == "subprocess"
    assert state["fingerprint"] == json.loads(state_path.read_text(encoding="utf-8"))["fingerprint"]
    interpreter = venv_python(folder / ".orbit" / "venv")
    assert interpreter.is_file()
    completed = subprocess.run(
        [str(interpreter), "-c", "import orbit.sdk.host; print('sdk-ok')"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0 and completed.stdout.strip() == "sdk-ok"
    # INSTALL-003: the only additions inside the plugin folder are under .orbit/.
    assert {path.name for path in folder.iterdir()} == {
        "orbit.plugin.yaml",
        "plugin.py",
        ".orbit",
    }


def test_venv_failure_is_explicit_without_running_plugin_code(tmp_path: Path) -> None:
    folder = tmp_path / "venv-broken"
    marker = tmp_path / "plugin-code-ran"
    manifest = _manifest(
        folder,
        dependencies_extra=("dependencies:\n  packages:\n    - name: absent-package-xyz\n"),
        plugin_source=(
            "from pathlib import Path\n"
            f"Path({str(marker)!r}).write_text('executed', encoding='utf-8')\n"
            "def create_plugin(): return object()\n"
        ),
    )
    invoker = _FailingInvoker()
    result = asyncio.run(SubprocessVenvPreparationStep(invoker=invoker).prepare(manifest, folder))

    assert result.wired and not result.ok
    assert "absent-package-xyz" in (result.cause or "")
    assert invoker.calls and invoker.calls[0][1] == ("absent-package-xyz",)
    assert not (folder / ".orbit" / "venv-state.json").exists()  # no false coherence marker
    assert not marker.exists()  # INSTALL-001: no plugin code executed


def test_requirements_file_cannot_escape_plugin_folder(tmp_path: Path) -> None:
    folder = tmp_path / "venv-escape" / "plugin"
    manifest = _manifest(folder)
    (tmp_path / "venv-escape" / "requirements.txt").write_text("absent-package-xyz\n")

    # The manifest schema rejects ``..`` first (MANIFEST-005); the step keeps
    # its own containment check as defence in depth for a hand-built model.
    escaping = manifest.model_copy(
        update={
            "runtime": manifest.runtime.model_copy(update={"dependencies": "../requirements.txt"})
        }
    )
    result = asyncio.run(SubprocessVenvPreparationStep().prepare(escaping, folder))

    assert result.wired and not result.ok and "escapes" in (result.cause or "")


def test_runtime_manager_public_surface_is_only_spawn_terminate_status() -> None:
    assert {name for name in dir(IRuntimeManager) if not name.startswith("_")} == {
        "spawn",
        "status",
        "terminate",
    }


def test_rlimits_are_declared_per_platform_not_simulated() -> None:
    limits = RuntimeLimits(memory_mb=128, cpu_nice=5, max_open_files=64, max_processes=16)
    applied, unavailable = apply_preexec_limits(limits)

    assert set(applied) <= {"RLIMIT_AS", "RLIMIT_NOFILE", "RLIMIT_NPROC", "nice"}
    assert set(unavailable) <= {"RLIMIT_AS", "RLIMIT_NOFILE", "RLIMIT_NPROC", "nice"}
    assert not set(applied) & set(unavailable)
    assert set(supported_limits()) <= {"RLIMIT_AS", "RLIMIT_NOFILE", "RLIMIT_NPROC"}
    assert "Windows" in PLATFORM_LIMIT_NOTE and "RLIMIT_NPROC" in PLATFORM_LIMIT_NOTE
    assert apply_preexec_limits(RuntimeLimits()) == ((), ())
