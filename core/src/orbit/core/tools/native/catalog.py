"""The native tool catalog of the virtual provider ``core``
(prompt 06-02, arch. 14 §6, DEC-V27).

Exactly the OQ-09 / DEC-V27 tranching — **ni plus, ni moins**:

- **dates** (``time.now``, ``time.convert``) — safe;
- **structured data** (``json.parse``/``serialize``/``query``,
  ``csv.parse``/``serialize``, ``xml.parse``/``serialize``) — safe;
- **system info** (``system.info``, restricted fields) — safe;
- **outgoing HTTP** (``http.fetch``, bounded contract) — effectful,
  audited;
- **files** (``file.read``/``write``/``rename``/``list``, sandboxed) —
  effectful, audited;
- **compression** (``archive.create``/``extract``, sandboxed) —
  effectful, audited.

Command execution is **absent on purpose** (DEC-V27: not in v1; the day it
is introduced it must be a ``dangerous`` tool, audited, off by default).
Anything outside this list (e-mail, web search, LLM calls...) is a scope
change (OQ-09), never an implementation detail.

Every tool carries a major version in its canonical reference
(``tool:core:<name>@1``): the v1 perimeter below is a **compatibility
engagement** (arch. 18 §2.2) — adding a tool or a field is MINOR,
removing/renaming one is MAJOR.
"""

from __future__ import annotations

from pathlib import Path

from orbit.core.tools.native.archive_tools import build_archive_tools
from orbit.core.tools.native.data_tools import build_data_tools
from orbit.core.tools.native.datetime_tools import build_datetime_tools
from orbit.core.tools.native.file_tools import build_file_tools
from orbit.core.tools.native.http_tools import build_http_tools
from orbit.core.tools.native.sandbox import FileSandbox
from orbit.core.tools.native.spec import NativeTool
from orbit.core.tools.native.system_tools import build_system_tools

__all__ = [
    "CORE_PROVIDER_ID",
    "NATIVE_TOOL_NAMES",
    "build_native_catalog",
    "build_native_sandbox",
]


#: The virtual provider identifier (arch. 12 §1: the Core itself).
CORE_PROVIDER_ID = "core"

#: The exact v1 native tool inventory (compatibility engagement, arch. 18
#: §2.2 — order: dates, data, system, HTTP, files, archives).
NATIVE_TOOL_NAMES: tuple[str, ...] = (
    "time.now",
    "time.convert",
    "json.parse",
    "json.serialize",
    "json.query",
    "csv.parse",
    "csv.serialize",
    "xml.parse",
    "xml.serialize",
    "system.info",
    "http.fetch",
    "file.read",
    "file.write",
    "file.rename",
    "file.list",
    "archive.create",
    "archive.extract",
)


def build_native_sandbox(
    *, data_root: Path, allowed_extra_dirs: tuple[str, ...] | list[str] = ()
) -> FileSandbox:
    """Build the file sandbox from the Core configuration (arch. 17 §4).

    Args:
        data_root: The Orbit ``data/`` directory (DEC-V17).
        allowed_extra_dirs: The ``[tools] allowed_extra_dirs`` absolute
            paths of ``config/orbit.toml`` (validated absolute by the
            configuration schema).
    """
    return FileSandbox(
        primary_root=data_root,
        extra_roots=[Path(directory) for directory in allowed_extra_dirs],
    )


def build_native_catalog(sandbox: FileSandbox) -> list[NativeTool]:
    """Assemble the full v1 catalog (one ``NativeTool`` per name above)."""
    catalog: list[NativeTool] = []
    catalog.extend(build_datetime_tools())
    catalog.extend(build_data_tools())
    catalog.extend(build_system_tools())
    catalog.extend(build_http_tools())
    catalog.extend(build_file_tools(sandbox))
    catalog.extend(build_archive_tools(sandbox))
    names = tuple(tool.definition.name for tool in catalog)
    if names != NATIVE_TOOL_NAMES:
        msg = (
            "The native tool catalog drifted from the declared v1 inventory "
            f"(arch. 18 §2.2): built {names}, declared {NATIVE_TOOL_NAMES}"
        )
        raise RuntimeError(msg)
    return catalog
