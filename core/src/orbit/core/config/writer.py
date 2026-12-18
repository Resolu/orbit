"""Minimal, dependency-free writer of ``config/orbit.toml`` (prompt 04-11).

The ConfigurationManager of prompt 01-04 never writes configuration files
(CFG-003); the settings page of prompt 04-11 is the first writer. Rather than
adding a third-party TOML dependency at this stage, this module serialises the
validated :class:`~orbit.core.config.schema.OrbitConfig` back to TOML with the
small subset the schema uses (scalars, nested tables and inline arrays of
scalars). The output is deterministic and round-trips through ``tomllib``.

The write is atomic (temporary file in the same directory then ``os.replace``)
so the polling watcher of prompt 01-04 never observes a truncated file.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from orbit.core.config.errors import ConfigurationError
from orbit.core.config.schema import OrbitConfig

#: Bare TOML keys (dots are never bare here: table headers quote their parts).
_BARE_KEY_RE = re.compile(r"^[A-Za-z0-9_-]+$")


class ConfigWriteError(ConfigurationError):
    """Raised when the configuration file cannot be written."""


def config_to_toml(config: OrbitConfig) -> str:
    """Serialise a validated global configuration to TOML text."""
    data = _prune_none(config.model_dump(mode="json"))
    return dump_toml(data)


def write_config_file(path: Path, config: OrbitConfig) -> None:
    """Atomically write ``config`` to ``path`` (parent created if needed).

    Raises:
        ConfigWriteError: If the file cannot be written or replaced.
    """
    text = config_to_toml(config)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(
            dir=path.parent, prefix=".orbit-config-", suffix=".tmp"
        )
    except OSError as exc:  # pragma: no cover - defensive (permissions)
        msg = f"Cannot prepare the configuration file {path}: {exc}"
        raise ConfigWriteError(msg) from exc
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except OSError as exc:
        # Best-effort cleanup of the temporary file; the original error wins.
        with contextlib.suppress(OSError):
            os.unlink(temporary)
        msg = f"Cannot write the configuration file {path}: {exc}"
        raise ConfigWriteError(msg) from exc


def dump_toml(data: Mapping[str, Any]) -> str:
    """Render a nested mapping as TOML text (deterministic key order)."""
    lines: list[str] = []
    _write_table(lines, data, ())
    return "\n".join(lines) + "\n"


def _write_table(lines: list[str], table: Mapping[str, Any], prefix: tuple[str, ...]) -> None:
    scalars: dict[str, Any] = {}
    subtables: dict[str, Mapping[str, Any]] = {}
    for key, value in table.items():
        if value is None:
            continue
        if isinstance(value, Mapping):
            subtables[str(key)] = value
        else:
            scalars[str(key)] = value
    for key, value in scalars.items():
        lines.append(f"{_render_key(key)} = {_render_value(value)}")
    for key, subtable in subtables.items():
        if lines and lines[-1] != "":
            lines.append("")
        header = ".".join(_render_key(part) for part in (*prefix, key))
        lines.append(f"[{header}]")
        _write_table(lines, subtable, (*prefix, key))


def _render_key(key: str) -> str:
    if _BARE_KEY_RE.fullmatch(key):
        return key
    return json.dumps(key, ensure_ascii=False)


def _render_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value != value:  # NaN is not representable in TOML 1.0.0
            return "nan"
        if value in (float("inf"), float("-inf")):
            return "inf" if value > 0 else "-inf"
        return repr(value)
    if isinstance(value, str):
        # JSON string escaping is a valid TOML basic string for our values.
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_render_value(item) for item in value) + "]"
    # Fallback: render as a JSON string rather than emitting invalid TOML.
    return json.dumps(str(value), ensure_ascii=False)


def _prune_none(value: Any) -> Any:
    """Recursively drop ``None`` values (optional plugin override keys)."""
    if isinstance(value, Mapping):
        return {key: _prune_none(item) for key, item in value.items() if item is not None}
    if isinstance(value, list):
        return [_prune_none(item) for item in value]
    return value


__all__ = [
    "ConfigWriteError",
    "config_to_toml",
    "dump_toml",
    "write_config_file",
]
