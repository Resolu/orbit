"""The ``(definition, handler)`` pair of one native tool (prompt 06-02).

A tiny standalone value object so the per-category modules can declare
their tools without importing the catalog (which imports them back).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from orbit.sdk.tools import ToolDefinition

__all__ = ["NativeTool", "NativeToolHandler"]

#: Handler of one native tool — same single-argument shape as every
#: capability handler of the Core (arch. 14 §2 v1, divergence G1 of the
#: documentation corrections).
NativeToolHandler = Callable[[Mapping[str, Any]], Any]


@dataclass(frozen=True, slots=True)
class NativeTool:
    """One native tool of the virtual provider ``core`` (arch. 14 §6)."""

    definition: ToolDefinition
    handler: NativeToolHandler
