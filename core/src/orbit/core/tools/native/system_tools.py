"""Native ``system.info`` tool (prompt 06-02, arch. 14 §6, arch. 17 §4).

A deliberately **restricted** system information tool. The prompt and
arch. 17 §4 list the disclosure risks of system information (hostnames,
paths, environment variables); this tool exposes none of them:

- **no** environment variables (raw or masked — none at all);
- **no** hostname, no network interfaces, no user names;
- **no** filesystem paths (neither the Orbit home nor the working
  directory of the process);
- only: the Python version/implementation, the platform family, kernel
  release, machine architecture, CPU count and the Orbit Core/SDK
  versions.

The exact field list below is the compatibility contract (arch. 18 §2.2);
adding a field is a MINOR change, removing one is a MAJOR.
"""

from __future__ import annotations

import os
import platform
from collections.abc import Mapping
from typing import Any

from orbit.core import version as core_version
from orbit.core.tools.native.spec import NativeTool
from orbit.sdk.tools import ToolDefinition

__all__ = ["SYSTEM_INFO_FIELDS", "build_system_tools"]

#: The exact, auditable list of exposed fields (arch. 17 §4 disclosure note).
SYSTEM_INFO_FIELDS: tuple[str, ...] = (
    "python_version",
    "python_implementation",
    "platform_system",
    "platform_release",
    "platform_machine",
    "cpu_count",
    "orbit_core_version",
    "orbit_sdk_version",
)


def _system_info(args: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "python_version": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "platform_system": platform.system(),
        "platform_release": platform.release(),
        "platform_machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "orbit_core_version": core_version.ORBIT_CORE_VERSION,
        "orbit_sdk_version": core_version.ORBIT_SDK_VERSION,
    }


def build_system_tools() -> list[NativeTool]:
    """The native system-information tool of the virtual provider ``core``."""
    definition = ToolDefinition(
        name="system.info",
        version="1.0.0",
        description=(
            "Returns restricted system information: Python version and "
            "implementation, platform family, kernel release, machine "
            "architecture, CPU count, Orbit Core and SDK versions. "
            "Environment variables, hostnames and paths are never exposed. "
            "Safe: purely informational."
        ),
        input_schema={"type": "object", "properties": {}, "additionalProperties": False},
        output_schema={
            "type": "object",
            "required": list(SYSTEM_INFO_FIELDS),
            "properties": {
                "python_version": {"type": "string"},
                "python_implementation": {"type": "string"},
                "platform_system": {"type": "string"},
                "platform_release": {"type": "string"},
                "platform_machine": {"type": "string"},
                "cpu_count": {"type": ["integer", "null"]},
                "orbit_core_version": {"type": "string"},
                "orbit_sdk_version": {"type": "string"},
            },
        },
        idempotent=True,
        risk="safe",
        audited=False,
        timeout_default=10.0,
    )
    return [NativeTool(definition, _system_info)]
