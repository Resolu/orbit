"""Static checks for the Core Linux .deb packaging script (prompt 13-03).

The script may run on hosts without dpkg-deb, so this test never requires it.
It validates the script contract: stable paths, package layout, safety rules,
and --check mode.
"""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "build-core-deb.sh"


def _text() -> str:
    return SCRIPT.read_text(encoding="utf-8")


def test_build_core_deb_script_exists_and_is_executable() -> None:
    assert SCRIPT.is_file()
    mode = SCRIPT.stat().st_mode
    assert mode & stat.S_IXUSR


def test_build_core_deb_script_declares_stable_paths_and_layout() -> None:
    text = _text()
    # Stable CLI paths required by prompt/desktop resolution.
    assert "/usr/bin/orbit" in text
    assert "/opt/orbit/bin/orbit" in text
    assert "/opt/orbit" in text
    # Bundled wheels layout.
    assert "/usr/share/orbit/wheels" in text
    assert "dist/packages/orbit-core_" in text
    # Package metadata / scripts.
    assert "Package: ${pkg_name}" in text or "Package: orbit-core" in text
    assert "DEBIAN/control" in text
    assert "DEBIAN/postinst" in text
    assert "DEBIAN/prerm" in text
    assert "DEBIAN/postrm" in text


def test_build_core_deb_script_has_safe_user_data_rules() -> None:
    text = _text()
    # Must not touch user data.
    assert "Never touch ORBIT_HOME" in text or "never touch ORBIT_HOME" in text
    assert "~/.orbit" in text
    # No systemd service installation.
    assert "systemd" in text.lower()  # mentioned as not installed/managed
    # Prerm/postrm remove only package-managed files.
    assert "rm -rf /opt/orbit" in text
    assert "rm -rf /usr/share/orbit" in text
    # Must not rm ORBIT_HOME.
    assert "rm -rf \"$ORBIT_HOME\"" not in text
    assert "rm -rf ~/.orbit" not in text


def test_build_core_deb_script_supports_check_and_missing_dpkg_deb() -> None:
    text = _text()
    assert "--check" in text
    assert "dpkg-deb" in text
    # explicit missing-tool exit code/message.
    assert "exit 3" in text
    assert "required to build the Orbit Core .deb package" in text


def test_build_core_deb_script_uses_wheel_build_and_pyproject_version() -> None:
    text = _text()
    assert "scripts/build-core.sh" in text
    assert "core/pyproject.toml" in text
    assert "project']['version']" in text or 'project"]["version"]' in text


def test_build_core_deb_script_bash_syntax() -> None:
    result = subprocess.run(
        ["bash", "-n", str(SCRIPT)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_build_core_deb_check_mode_reports_cleanly() -> None:
    """--check should return 0 when dpkg-deb+python3 exist, else exit 3.

    This test accepts both outcomes because CI/dev environments may lack
    dpkg-deb; the contract is 'clean/explicit', not 'always builds'.
    """
    env = os.environ.copy()
    result = subprocess.run(
        ["bash", str(SCRIPT), "--check"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 0:
        assert "core-deb check: OK" in result.stdout
        assert "/usr/bin/orbit" in result.stdout
        assert "dist/packages/orbit-core_" in result.stdout
    else:
        # Missing prerequisite path must be explicit and use exit 3.
        assert result.returncode == 3
        combined = result.stdout + result.stderr
        assert "dpkg-deb" in combined or "python3" in combined
        assert "required to build the Orbit Core .deb package" in combined
