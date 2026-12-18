#!/usr/bin/env python3
"""Build the Orbit desktop client (Tauri 2 shell, prompt 13-02).

The desktop client is OPTIONAL: the Core is headless and never depends on it
(P4). Rust is only needed to compile this shell (BUILD.md, docs/DESKTOP.md).

Usage:
    scripts/build-desktop.py            # cargo tauri build (or cargo build)
    scripts/build-desktop.py --debug    # cargo build, debug profile
    scripts/build-desktop.py --check    # validate the scaffold, no Rust needed

`--check` validates the Tauri configuration, the capabilities, the icon set
and the presence of the web assets prepared by 13-01. It exits 0 even when no
Rust toolchain is installed (it reports the build as blocked); a real build
without Rust exits 3 with a clear message instead of pretending to succeed.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TAURI = ROOT / "desktop" / "src-tauri"
CONFIG = TAURI / "tauri.conf.json"
CAPABILITIES = TAURI / "capabilities" / "default.json"
FRONTEND_DIST = ROOT / "desktop" / "dist"
PREPARED = ROOT / "dist" / "desktop" / "web"
UI_BUILD = ROOT / "ui" / "dist"

SEMVER = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")


def _read_json(path: Path, problems: list[str]) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        problems.append(f"missing {path.relative_to(ROOT)}")
    except json.JSONDecodeError as error:
        problems.append(f"{path.relative_to(ROOT)} is not valid JSON: {error}")
    return None


def validate_scaffold() -> list[str]:
    """Static checks that need neither Rust nor a built UI."""
    problems: list[str] = []
    for relative in (
        "Cargo.toml",
        "build.rs",
        "src/main.rs",
        "src/lib.rs",
        "src/connection.rs",
        "src/core_process.rs",
        "src/diagnostics.rs",
        "src/paths.rs",
        "capabilities/default.json",
    ):
        if not (TAURI / relative).is_file():
            problems.append(f"missing desktop/src-tauri/{relative}")

    config = _read_json(CONFIG, problems)
    if config is not None:
        if config.get("identifier") != "com.orbit.desktop":
            problems.append("tauri.conf.json: identifier must be com.orbit.desktop")
        if not config.get("productName"):
            problems.append("tauri.conf.json: productName is required")
        version = str(config.get("version", ""))
        if SEMVER.match(version) is None:
            problems.append(f"tauri.conf.json: version {version!r} is not SemVer 2.0.0")
        windows = config.get("app", {}).get("windows", [])
        if not windows:
            problems.append("tauri.conf.json: at least one window is required")
        else:
            window = windows[0]
            if window.get("minWidth", 0) < 1024 or window.get("minHeight", 0) < 768:
                problems.append("tauri.conf.json: the minimum window is 1024x768")
        frontend = config.get("build", {}).get("frontendDist")
        if frontend is None:
            problems.append("tauri.conf.json: build.frontendDist is required")
        else:
            resolved = (TAURI / frontend).resolve()
            if resolved != FRONTEND_DIST.resolve():
                problems.append("tauri.conf.json: frontendDist must resolve to desktop/dist")
        for icon in config.get("bundle", {}).get("icon", []):
            if not (TAURI / icon).is_file():
                problems.append(f"tauri.conf.json: missing icon {icon}")

    capabilities = _read_json(CAPABILITIES, problems)
    if capabilities is not None:
        permissions = capabilities.get("permissions")
        if not isinstance(permissions, list) or not permissions:
            problems.append("capabilities/default.json: a permission list is required")
        if capabilities.get("windows") != ["main"]:
            problems.append("capabilities/default.json: capabilities are scoped to the main window")

    cargo_toml = TAURI / "Cargo.toml"
    if cargo_toml.is_file():
        text = cargo_toml.read_text(encoding="utf-8")
        if not re.search(r'^tauri\s*=\s*\{[^}]*version\s*=\s*"2"', text, re.MULTILINE):
            problems.append("Cargo.toml: Tauri 2 must be pinned (DEC-T03)")

    return problems


def assets_status() -> str:
    if (PREPARED / "index.html").is_file():
        return f"web assets ready: {PREPARED.relative_to(ROOT)}"
    if (UI_BUILD / "index.html").is_file():
        return "web assets not prepared yet: run scripts/prepare-desktop-assets.sh"
    return "web assets missing: run scripts/build-ui.sh first"


def ensure_assets() -> None:
    if not (PREPARED / "index.html").is_file():
        if not (UI_BUILD / "index.html").is_file():
            raise SystemExit(
                "ui/dist/index.html is missing: run scripts/build-ui.sh "
                "before building the desktop client"
            )
        subprocess.run([str(ROOT / "scripts" / "prepare-desktop-assets.sh")], check=True)
    subprocess.run([str(ROOT / "scripts" / "copy-ui-assets.sh")], check=True)


def has_tauri_cli(cargo: str) -> bool:
    result = subprocess.run(
        [cargo, "tauri", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the Orbit desktop client (Tauri 2).")
    parser.add_argument("--debug", action="store_true", help="cargo build (debug profile)")
    parser.add_argument(
        "--check",
        action="store_true",
        help="validate the scaffold and report the toolchain; no build",
    )
    args = parser.parse_args(argv)

    problems = validate_scaffold()
    if problems:
        for problem in problems:
            print(f"error: {problem}", file=sys.stderr)
        return 1
    print("desktop scaffold: OK (tauri.conf.json, capabilities, icons, Rust sources)")
    print(f"assets: {assets_status()}")

    cargo = shutil.which("cargo")
    rustc = shutil.which("rustc")
    if cargo is None or rustc is None:
        print(
            "Rust toolchain: NOT FOUND (cargo/rustc). The Tauri build is BLOCKED in this "
            "environment; install Rust (https://rustup.rs) and tauri-cli (`cargo install "
            "tauri-cli`) to build. The Core and the web UI do not need Rust.",
            file=sys.stderr,
        )
        return 0 if args.check else 3

    print(f"Rust toolchain: {rustc} / {cargo}")
    if args.check:
        print(
            "tauri-cli: available"
            if has_tauri_cli(cargo)
            else "tauri-cli: not installed (bundles require `cargo install tauri-cli`)"
        )
        return 0

    ensure_assets()
    if args.debug:
        command = [cargo, "build", "--manifest-path", str(TAURI / "Cargo.toml")]
    elif has_tauri_cli(cargo):
        command = [cargo, "tauri", "build"]
    else:
        print(
            "note: cargo tauri is not installed; building the binary only "
            "(`cargo build --release`). Install tauri-cli to produce installers.",
            file=sys.stderr,
        )
        command = [cargo, "build", "--release", "--manifest-path", str(TAURI / "Cargo.toml")]

    print("+", " ".join(command))
    return subprocess.call(command, cwd=TAURI)


if __name__ == "__main__":
    raise SystemExit(main())
