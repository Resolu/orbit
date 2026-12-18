"""Safe YAML parsing and type normalisation of the plugin manifest
(prompt 02-01, arch. 05 §7, DEC-P03).

The manifest is YAML parsed in **safe mode** (no executable constructor:
arbitrary Python object tags are refused by construction) with **type
normalisation**: the implicit resolvers of PyYAML implement YAML 1.1, whose
surprises are documented in arch. 05 §7 — booleans ``yes/no/on/off``,
timestamps, legacy octals and sexagesimal numbers. The manifest is written
once and read by a machine; it must not be reinterpreted silently.

The loader therefore follows the **YAML 1.2 core schema** for the scalar
types the manifest cares about:

- booleans: only ``true``/``false`` (any case) — ``yes``/``no``/``on``/``off``
  stay plain strings, which the JSON Schema then rejects explicitly when a
  boolean is expected;
- integers: plain decimal only — ``0o17`` stays the string ``"0o17"``, and a
  legacy octal such as ``017`` is read as the decimal integer ``17`` (YAML 1.2
  behaviour), never as an octal value;
- floats: decimal notation only — no ``.inf``/``.nan`` and no sexagesimal
  forms;
- timestamps: no implicit date resolution — ``2026-11-29`` stays the string
  ``"2026-11-29"``.

After normalisation the JSON Schema revalidates every type: this is the final
guarantee (DEC-P03). Nothing is repaired silently — an unexpected type fails
validation with an explicit cause.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

__all__ = [
    "MANIFEST_FILE_NAME",
    "ManifestParseError",
    "parse_manifest_text",
    "read_manifest_file",
]

#: Conventional file name of the plugin manifest (arch. 05).
MANIFEST_FILE_NAME: str = "orbit.plugin.yaml"

# --- Scalar types the normalised loader must still resolve ------------------

_BOOL_RE = re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$")
_INT_RE = re.compile(r"^[-+]?[0-9]+$")
_FLOAT_RE = re.compile(r"^[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?$")

# Implicit resolver tags replaced by the YAML 1.2 core-schema equivalents.
_REPLACED_TAGS = frozenset(
    {
        "tag:yaml.org,2002:bool",
        "tag:yaml.org,2002:timestamp",
        "tag:yaml.org,2002:int",
        "tag:yaml.org,2002:float",
    }
)


class ManifestParseError(ValueError):
    """Raised when the manifest text cannot be read or parsed safely.

    This is an internal error of the validation pipeline: the public API
    (:func:`orbit.core.manifest.validation.validate_manifest`) converts it
    into a structured cause and never lets it cross its boundary.
    """


def _build_loader() -> type[yaml.SafeLoader]:
    """Build a safe loader whose implicit types follow the YAML 1.2 core
    schema (see module docstring).

    The implicit-resolver table is copied from :class:`yaml.SafeLoader`
    (constructors — including the refusal of arbitrary object tags — are
    untouched) and only the implicit scalar resolution of booleans, integers,
    floats and timestamps is replaced.
    """
    loader: type[yaml.SafeLoader] = type("_ManifestSafeLoader", (yaml.SafeLoader,), {})
    resolvers: dict[str | None, list[tuple[str, Any]]] = {}
    for first_char, entries in yaml.SafeLoader.yaml_implicit_resolvers.items():
        kept = [entry for entry in entries if entry[0] not in _REPLACED_TAGS]
        resolvers[first_char] = list(kept)
    loader.yaml_implicit_resolvers = resolvers
    loader.add_implicit_resolver("tag:yaml.org,2002:bool", _BOOL_RE, list("tTfF"))
    loader.add_implicit_resolver("tag:yaml.org,2002:int", _INT_RE, list("-+0123456789"))
    loader.add_implicit_resolver("tag:yaml.org,2002:float", _FLOAT_RE, list("-+0123456789."))
    # PyYAML's int/float *constructors* re-interpret legacy notations on
    # their own (leading-zero integers are read back as octals, etc.); the
    # resolver regexes above only let canonical decimal forms through, and
    # the constructors below convert them as plain base-10 numbers.
    loader.add_constructor("tag:yaml.org,2002:int", _construct_decimal_int)
    loader.add_constructor("tag:yaml.org,2002:float", _construct_decimal_float)
    return loader


def _construct_decimal_int(loader: yaml.SafeLoader, node: yaml.ScalarNode) -> int:
    """Constructor for canonical decimal integers only (see _build_loader)."""
    return int(loader.construct_scalar(node), 10)


def _construct_decimal_float(loader: yaml.SafeLoader, node: yaml.ScalarNode) -> float:
    """Constructor for canonical decimal floats only (see _build_loader)."""
    return float(loader.construct_scalar(node))


_MANIFEST_LOADER: type[yaml.SafeLoader] = _build_loader()


def _normalize_types(value: Any, *, location: str) -> Any:
    """Normalise the parsed document recursively.

    The loader already resolved the scalar types (module docstring); this
    walk enforces the remaining invariant: mapping keys are strings (a
    non-string key is an explicit parse error, never a silent conversion).
    """
    if isinstance(value, Mapping):
        normalized: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                msg = (
                    f"Manifest mapping keys must be strings; got {type(key).__name__} "
                    f"key {key!r} at {location}"
                )
                raise ManifestParseError(msg)
            child_location = f"{location}.{key}" if location else str(key)
            normalized[key] = _normalize_types(item, location=child_location)
        return normalized
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [
            _normalize_types(item, location=f"{location}[{index}]")
            for index, item in enumerate(value)
        ]
    return value


def parse_manifest_text(text: str) -> Any:
    """Parse manifest YAML in safe mode and normalise the types.

    Args:
        text: Raw content of an ``orbit.plugin.yaml`` file.

    Returns:
        The normalised document (usually a ``dict``); ``None`` for an empty
        document, which callers treat as an explicit validation failure.

    Raises:
        ManifestParseError: The YAML is syntactically invalid, uses an
            unsafe (executable) tag, or contains a non-string mapping key.
    """
    try:
        data = yaml.load(text, Loader=_MANIFEST_LOADER)
    except yaml.YAMLError as exc:
        msg = f"Manifest is not valid YAML: {exc}"
        raise ManifestParseError(msg) from exc
    return _normalize_types(data, location="")


def read_manifest_file(path: Path) -> str:
    """Read the raw text of a manifest file.

    Raises:
        ManifestParseError: The file does not exist, is a directory or
            cannot be read.
    """
    if not path.is_file():
        msg = f"Manifest file not found: {path}"
        raise ManifestParseError(msg)
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        msg = f"Manifest file cannot be read: {path}: {exc}"
        raise ManifestParseError(msg) from exc
