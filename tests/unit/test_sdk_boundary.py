"""ARCH-002 contract checks for the independently packaged SDK."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest


@pytest.mark.unit
def test_sdk_source_has_no_core_or_top_level_private_imports() -> None:
    sdk_root = Path(__file__).parents[2] / "sdk" / "src" / "orbit" / "sdk"
    violations: list[str] = []
    for source in sorted(sdk_root.rglob("*.py")):
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        for node in ast.walk(tree):
            module = node.module if isinstance(node, ast.ImportFrom) else None
            imported = [alias.name for alias in node.names] if isinstance(node, ast.Import) else []
            candidates = ([module] if module else []) + imported
            if any(
                name == "orbit.core"
                or name.startswith("orbit.core.")
                or name.startswith("orbit._")
                for name in candidates
                if name is not None
            ):
                violations.append(f"{source}:{getattr(node, 'lineno', '?')}")
    assert violations == [], "ARCH-002 forbidden imports: " + ", ".join(violations)
