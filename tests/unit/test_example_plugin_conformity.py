"""Static conformity of the example plugins (prompt 12-01).

- **ARCH-002**: a plugin imports ``orbit.sdk`` and nothing else from Orbit: no
  ``orbit.core.*`` and no ``orbit._*`` internal module.
- **ARCH-003**: the two plugins never reference each other: no import of the
  other plugin's package and no occurrence of its identifier in the source or
  the manifest (the exchange goes through the CapabilityRegistry only).
"""

from __future__ import annotations

import ast
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PLUGINS_ROOT = REPO_ROOT / "plugins"

PLUGIN_IDS: tuple[str, ...] = ("github-connector", "ci-monitor")
LOCAL_PACKAGES: dict[str, str] = {
    "github-connector": "github_connector_plugin",
    "ci-monitor": "ci_monitor_plugin",
}


def _python_files() -> list[Path]:
    return sorted(PLUGINS_ROOT.rglob("*.py"))


def _plugin_of(path: Path) -> str:
    relative = path.relative_to(PLUGINS_ROOT)
    return relative.parts[0]


def test_plugins_import_only_the_public_sdk() -> None:
    offenders: list[tuple[str, str]] = []
    for path in _python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            for module in modules:
                if module == "orbit" or module.startswith(("orbit.core", "orbit._")):
                    offenders.append((str(path.relative_to(REPO_ROOT)), module))
    assert not offenders, f"Internal Core imports found (ARCH-002): {offenders}"


def test_plugins_never_reference_each_other() -> None:
    offenders: list[tuple[str, str, str]] = []
    for path in _python_files():
        owner = _plugin_of(path)
        other_package = LOCAL_PACKAGES[
            next(plugin_id for plugin_id in PLUGIN_IDS if plugin_id != owner)
        ]
        text = path.read_text(encoding="utf-8")
        if other_package in text:
            offenders.append((str(path.relative_to(REPO_ROOT)), owner, other_package))
        tree = ast.parse(text, filename=str(path))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.ImportFrom)
                and node.module
                and node.module.split(".")[0] == other_package
            ):
                offenders.append((str(path.relative_to(REPO_ROOT)), owner, node.module))
    assert not offenders, f"Cross-plugin references found (ARCH-003): {offenders}"


def test_manifests_never_reference_the_other_plugin() -> None:
    offenders: list[tuple[str, str]] = []
    for plugin_id in PLUGIN_IDS:
        manifest = PLUGINS_ROOT / plugin_id / "orbit.plugin.yaml"
        text = manifest.read_text(encoding="utf-8")
        for other in PLUGIN_IDS:
            if other != plugin_id and other in text:
                offenders.append((str(manifest.relative_to(REPO_ROOT)), other))
    assert not offenders, f"Cross-plugin manifest references found (ARCH-003): {offenders}"
