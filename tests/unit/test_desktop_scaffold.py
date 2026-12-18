"""Desktop client scaffold checks (prompt 13-02).

These tests run without Rust: they validate the Tauri configuration, the
capability scope, the icon set, the no-duplication rule of the shared Vue
frontend and the build scripts' failure modes.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TAURI = ROOT / "desktop" / "src-tauri"
CONFIG = TAURI / "tauri.conf.json"
CAPABILITIES = TAURI / "capabilities" / "default.json"

pytestmark = pytest.mark.unit


def _config() -> dict:
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def test_tauri_configuration_identity_and_minimum_window() -> None:
    config = _config()
    assert config["identifier"] == "com.orbit.desktop"
    assert config["productName"] == "Orbit Desktop"
    assert re.fullmatch(r"\d+\.\d+\.\d+", config["version"])
    window = config["app"]["windows"][0]
    assert window["minWidth"] == 1024
    assert window["minHeight"] == 768
    frontend = (TAURI / config["build"]["frontendDist"]).resolve()
    assert frontend == (ROOT / "desktop" / "dist").resolve()


def test_capabilities_are_minimal_and_scoped() -> None:
    capabilities = json.loads(CAPABILITIES.read_text(encoding="utf-8"))
    assert capabilities["windows"] == ["main"]
    assert capabilities["permissions"] == ["core:default"]


def test_tauri_two_is_pinned() -> None:
    cargo = (TAURI / "Cargo.toml").read_text(encoding="utf-8")
    assert re.search(r'^tauri\s*=\s*\{[^}]*version\s*=\s*"2"', cargo, re.MULTILINE)
    assert re.search(r'^tauri-plugin-opener\s*=\s*"2"', cargo, re.MULTILINE)


def test_icon_set_is_present_and_valid_png() -> None:
    png_signature = b"\x89PNG\r\n\x1a\n"
    for name in ("32x32.png", "128x128.png", "128x128@2x.png", "icon.png"):
        data = (TAURI / "icons" / name).read_bytes()
        assert data.startswith(png_signature), name
    assert (TAURI / "icons" / "icon.ico").read_bytes().startswith(b"\x00\x00\x01\x00")
    assert (TAURI / "icons" / "icon.icns").read_bytes().startswith(b"icns")


def test_frontend_is_not_duplicated_in_desktop() -> None:
    """The shared Vue/TS source lives in ui/ only (13-02 §5.3)."""
    duplicated = [
        path
        for path in (ROOT / "desktop").rglob("*")
        if path.is_file() and path.suffix in {".vue", ".ts"} and "node_modules" not in path.parts
    ]
    assert duplicated == []


def test_host_commands_are_registered_in_the_shell() -> None:
    lib = (TAURI / "src" / "lib.rs").read_text(encoding="utf-8")
    for command in (
        "core_status",
        "start_core",
        "stop_core",
        "core_connection",
        "client_info",
        "open_orbit_home",
        "open_logs",
        "open_plugins",
    ):
        assert command in lib


def test_build_scripts_are_executable_and_asset_copy_is_sourced_from_13_01() -> None:
    copy_script = ROOT / "scripts" / "copy-ui-assets.sh"
    build_script = ROOT / "scripts" / "build-desktop.py"
    assert copy_script.stat().st_mode & 0o111
    assert build_script.stat().st_mode & 0o111
    text = copy_script.read_text(encoding="utf-8")
    assert "dist/desktop/web" in text
    assert "desktop/dist" in text


def test_build_desktop_check_mode_is_honest_without_rust() -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build-desktop.py"), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "desktop scaffold: OK" in result.stdout
    if not _has_rust():
        assert "BLOCKED" in result.stderr


def _has_rust() -> bool:
    from shutil import which

    return which("cargo") is not None and which("rustc") is not None


def test_core_stays_independent_from_the_desktop_client() -> None:
    """No Core module imports the desktop shell (P4, headless guarantee)."""
    import ast

    offenders: list[tuple[str, str]] = []
    for path in (ROOT / "core" / "src").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                modules = [node.module]
            for module in modules:
                root = module.split(".")[0]
                if root in {"desktop", "orbit_desktop"} or module.startswith("orbit.desktop"):
                    offenders.append((path.name, module))
    assert offenders == []
