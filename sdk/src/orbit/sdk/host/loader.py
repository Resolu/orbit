"""Controlled import of a plugin entry point by the Host Agent (RT-004).

The manifest is YAML, but the Host Agent only needs four scalar fields at
this stage. Parsing this small, explicit subset with the standard library
avoids adding PyYAML to the plugin venv (no heavy dependency, DEC-P07). The
full manifest validation stays Core-side (arch. 05, phase 02).
"""

from __future__ import annotations

import importlib
import sys
from dataclasses import dataclass
from pathlib import Path

from orbit.ipc.messages import RpcError

__all__ = ["PluginMetadata", "import_failure", "load_manifest_metadata", "load_plugin"]


@dataclass(frozen=True, slots=True)
class PluginMetadata:
    """The manifest subset the Host Agent needs to load a plugin."""

    plugin_id: str
    plugin_version: str
    module: str
    factory: str
    mode: str | None = None


def _read_scalars(text: str) -> dict[str, str]:
    """Read ``key: value``/nested scalars of the YAML subset used by manifests."""
    values: dict[str, str] = {}
    stack: list[tuple[int, str]] = []
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].rstrip()
        if not line.strip() or line.lstrip().startswith("-"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        key, separator, value = line.strip().partition(":")
        if not separator or not key:
            continue
        while stack and indent <= stack[-1][0]:
            stack.pop()
        dotted = ".".join([*(part[1] for part in stack), key])
        if value.strip():
            values[dotted] = value.strip().strip("'\"")
        else:
            stack.append((indent, key))
    return values


def load_manifest_metadata(manifest_path: Path) -> PluginMetadata:
    """Read the load-critical fields of ``orbit.plugin.yaml``.

    Raises:
        RpcError: ``InvalidRequest`` when a required field is missing or the
            plugin is not declared as a subprocess runtime.
    """
    try:
        text = manifest_path.read_text(encoding="utf-8")
    except OSError as error:
        raise RpcError(
            "InvalidRequest", f"Cannot read the plugin manifest: {type(error).__name__}"
        ) from error
    values = _read_scalars(text)
    required = ("id", "version", "entry.module", "entry.factory")
    missing = [key for key in required if not values.get(key)]
    if missing:
        msg = f"Plugin manifest is missing required field(s): {', '.join(missing)}"
        raise RpcError("InvalidRequest", msg)
    mode = values.get("runtime.mode")
    if mode is not None and mode != "subprocess":
        msg = f"Host Agent cannot load a plugin with runtime.mode {mode!r}"
        raise RpcError("InvalidRequest", msg)
    return PluginMetadata(
        plugin_id=values["id"],
        plugin_version=values["version"],
        module=values["entry.module"],
        factory=values["entry.factory"],
        mode=mode,
    )


def import_failure(module: str, error: BaseException, plugin_dir: Path) -> RpcError:
    """Convert an import/factory failure into a structured, sanitised error.

    No traceback and no filesystem path is sent over IPC (SEC-004,
    API-ERR-002); the details keep only the exception class and its short
    cause, with the plugin directory replaced by ``<plugin-dir>``.
    """
    cause = str(error).replace(str(plugin_dir), "<plugin-dir>").replace("\n", " ")
    cause = " ".join(cause.split())[:300]
    return RpcError(
        "PluginImportFailed",
        f"Cannot load plugin entry point {module!r}: {type(error).__name__}",
        {"cause": cause},
    )


def load_plugin(plugin_dir: Path, metadata: PluginMetadata) -> object:
    """Import ``metadata.module`` from ``plugin_dir`` and call its factory.

    Raises:
        RpcError: ``PluginImportFailed`` for any import, attribute or factory
            error, so the Core receives an explicit error instead of a crash.
    """
    folder = str(plugin_dir.resolve())
    inserted = False
    if folder not in sys.path:
        sys.path.insert(0, folder)
        inserted = True
    try:
        module = importlib.import_module(metadata.module)
        factory = getattr(module, metadata.factory)
        if not callable(factory):
            msg = f"The entry point {metadata.factory!r} is not callable"
            raise RpcError("PluginImportFailed", msg)
        return factory()
    except RpcError:
        raise
    except BaseException as error:
        raise import_failure(metadata.module, error, plugin_dir) from error
    finally:
        if inserted and folder in sys.path:
            sys.path.remove(folder)
