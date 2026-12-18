"""Static CORE-003 decoupling tests of the permission registers (prompt 05-01
§8): the registries may only depend on the storage layer, the service base and
their own package — never on the EventBus, the plugin system, the SDK host or
any other Core component. The availability adapter (``availability.py``) is
deliberately outside this rule: it is the wiring piece that subscribes to the
bus, so it is scanned separately.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

CORE_DIR = Path(__file__).resolve().parents[2] / "core" / "src" / "orbit" / "core"

REGISTRY_MODULES = (
    "refs.py",
    "errors.py",
    "capabilities.py",
    "authorization.py",
    "audit.py",
)

#: Import prefixes allowed inside the registry modules (CORE-003).
ALLOWED_ORBIT_PREFIXES = (
    "orbit.core.storage",
    "orbit.core.services",
    "orbit.core.permissions",
)


def _imported_roots(module_path: Path) -> list[str]:
    tree = ast.parse(module_path.read_text(encoding="utf-8"))
    roots: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.extend(alias.name for alias in node.names)
        elif (
            isinstance(node, ast.ImportFrom)
            and node.level == 0
            and node.module  # relative imports (level > 0) stay in-package
        ):
            roots.append(node.module)
    return roots


def _is_allowed(root: str) -> bool:
    return (
        not root.startswith("orbit.")  # standard library / third parties
        or root.startswith(ALLOWED_ORBIT_PREFIXES)
    )


@pytest.mark.parametrize("module_name", REGISTRY_MODULES)
def test_permission_registries_import_only_storage_and_services(
    module_name: str,
) -> None:
    module_path = CORE_DIR / "permissions" / module_name
    assert module_path.exists(), f"missing permission module {module_name}"
    violations = [root for root in _imported_roots(module_path) if not _is_allowed(root)]
    assert violations == [], (
        f"CORE-003 forbidden imports in permissions/{module_name}: " + ", ".join(violations)
    )


def test_availability_adapter_is_the_only_bus_dependent_module() -> None:
    """The adapter — and only the adapter — wires the registers to the bus."""
    permissions_dir = CORE_DIR / "permissions"
    bus_importers: list[str] = []
    for module_path in sorted(permissions_dir.glob("*.py")):
        if any(root.startswith("orbit.core.events") for root in _imported_roots(module_path)):
            bus_importers.append(module_path.name)
    assert bus_importers == ["availability.py"]
