"""Native tools of the virtual provider ``core`` (prompt 06-02, arch. 14
§6, DEC-P12/DEC-V27).

The v1 perimeter (OQ-09, decisions journal §1.2): dates, structured data,
restricted system info, bounded outgoing HTTP, sandboxed files and
compression — **no command execution in v1**.

Registration entry point: :func:`register_native_tools` — called by the
Core bootstrap **after** the registries started, through the exact same
registration path as a plugin's tools (no privileged code path; the
invocation chain is provider-agnostic, DEC-P12).
"""

from __future__ import annotations

from orbit.core.tools.native.catalog import CORE_PROVIDER_ID, NATIVE_TOOL_NAMES
from orbit.core.tools.native.provider import register_native_tools

__all__ = [
    "CORE_PROVIDER_ID",
    "NATIVE_TOOL_NAMES",
    "register_native_tools",
]
