"""Shared constants of the web rendering mode (prompt 15-02, spec 15-01).

The web mode is declared per view in the manifest and mounts the plugin's
own HTML/CSS/JS in a sandboxed, opaque-origin iframe (decision of
2026-12-18, see ``prompts/reports/15-01-plugin-web-ui-spec.md``). This node
holds the Core-side values shared by the manifest validation (02-01
controls), the ``UiBridge`` and the future asset service / bridge runtime
(15-03..15-05); it serves and executes nothing yet.

The closed set of bridge capabilities lives in :mod:`orbit.sdk.ui`
(``BRIDGE_CAPABILITIES``) because the SDK is the single contract surface a
plugin may import and ARCH-002 forbids the SDK from importing the Core.
This module re-exports it so Core code has one import point; there is still
exactly one definition.
"""

from __future__ import annotations

from orbit.sdk.ui import (
    BRIDGE_CAPABILITIES,
    BRIDGE_MAJOR,
    BRIDGE_VERSION,
    WEB_ASSETS_MAX_LENGTH,
    WEB_ENTRY_MAX_LENGTH,
    WEB_TITLE_MAX_LENGTH,
)

__all__ = [
    "BRIDGE_CAPABILITIES",
    "BRIDGE_MAJOR",
    "BRIDGE_RUNTIME_SCRIPT",
    "BRIDGE_VERSION",
    "RESERVED_RUNTIME_DIR",
    "WEB_ASSETS_MAX_BYTES",
    "WEB_ASSETS_MAX_FILES",
    "WEB_ASSETS_MAX_LENGTH",
    "WEB_ASSET_EXTENSIONS",
    "WEB_ASSET_MAX_FILE_BYTES",
    "WEB_ENTRY_MAX_BYTES",
    "WEB_ENTRY_MAX_LENGTH",
    "WEB_TITLE_MAX_LENGTH",
]

#: Reserved runtime namespace served by the Core, never read from the plugin
#: directory (15-01 §5.4/§6.1). A first-level directory with this name inside
#: the asset root is refused at installation.
RESERVED_RUNTIME_DIR = "__orbit__"

#: Runtime script the entry page must load exactly once (WEB-SESSION-005).
BRIDGE_RUNTIME_SCRIPT = f"{RESERVED_RUNTIME_DIR}/bridge.js"

#: Extensions the asset service can serve (15-01 §5.6, WEB-ASSET-003). Kept
#: here so the installation-time validation of 15-02 and the serving of
#: 15-03 share one list. ``.html`` is only valid as an entry page (or a
#: directory ``index.html``), enforced by the service.
WEB_ASSET_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".html",
        ".js",
        ".mjs",
        ".css",
        ".json",
        ".txt",
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".avif",
        ".svg",
        ".woff2",
        ".ico",
    }
)

#: Quotas of 15-01 §5.8 (installation + service for the total size).
WEB_ASSETS_MAX_BYTES = 20 * 1024 * 1024
WEB_ASSETS_MAX_FILES = 2000
WEB_ASSET_MAX_FILE_BYTES = 5 * 1024 * 1024
WEB_ENTRY_MAX_BYTES = 1024 * 1024
