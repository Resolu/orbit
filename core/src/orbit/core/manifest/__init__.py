"""Manifest subsystem of the Orbit Core (prompt 02-01, arch. 05).

Public pieces:

- :class:`PluginManifest` — the typed, immutable, normalised manifest model
  (:mod:`orbit.core.manifest.model`);
- :func:`validate_manifest` / :func:`validate_plugin_directory` — the five
  validation controls producing :class:`ManifestValidation` results
  (:mod:`orbit.core.manifest.validation`);
- :func:`parse_manifest_text` — the safe YAML parser with type normalisation
  (:mod:`orbit.core.manifest.parser`);
- :func:`load_manifest_schema` — the embedded JSON Schema of the manifest
  format (``schema/orbit-plugin-manifest.schema.json``, apiVersion 1).

The validation never imports plugin code (MANIFEST-005, INSTALL-001).
"""

from __future__ import annotations

from orbit.core.manifest.model import (
    CapabilityDeclaration,
    NavigationItem,
    NotificationDeclaration,
    PackageDependency,
    PluginManifest,
    RuntimeOptions,
    SemVer,
    SystemDependency,
    UiDeclaration,
)
from orbit.core.manifest.parser import (
    MANIFEST_FILE_NAME,
    ManifestParseError,
    parse_manifest_text,
    read_manifest_file,
)
from orbit.core.manifest.validation import (
    CAPABILITY_REF_RE,
    KNOWN_STANDARD_ICONS,
    SUPPORTED_API_VERSIONS,
    InstalledInvalidCause,
    ManifestIssue,
    ManifestValidation,
    ValidationControl,
    load_manifest_schema,
    validate_manifest,
    validate_plugin_directory,
)

__all__ = [
    "CAPABILITY_REF_RE",
    "KNOWN_STANDARD_ICONS",
    "MANIFEST_FILE_NAME",
    "SUPPORTED_API_VERSIONS",
    "CapabilityDeclaration",
    "InstalledInvalidCause",
    "ManifestIssue",
    "ManifestParseError",
    "ManifestValidation",
    "NavigationItem",
    "NotificationDeclaration",
    "PackageDependency",
    "PluginManifest",
    "RuntimeOptions",
    "SemVer",
    "SystemDependency",
    "UiDeclaration",
    "ValidationControl",
    "load_manifest_schema",
    "parse_manifest_text",
    "read_manifest_file",
    "validate_manifest",
    "validate_plugin_directory",
]
