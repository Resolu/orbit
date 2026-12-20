"""Web session tickets and the confined static asset service (prompt 15-03).

A web view is a plugin-owned HTML/CSS/JS page mounted by the Host in a
sandboxed, opaque-origin iframe (spec 15-01 §4). An iframe cannot attach an
``Authorization`` header to its sub-resource requests, and the loopback token
is forbidden in its URL: the Host therefore opens a short-lived **web
session** with the loopback token and puts the resulting opaque **ticket**
in the iframe URL. This module owns that capability and the static service
that consumes it.

Guarantees implemented here (15-01 §5):

- the ticket is 32 CSPRNG bytes (base64url, 43 chars); only its SHA-256
  digest is kept in memory, compared with :func:`hmac.compare_digest`;
- a session is bound to ``(plugin_id, view_id, session_id)``: a ticket used
  under another plugin id is answered exactly like an unknown one;
- sliding TTL (15 min), renewal by the Host, absolute cap (8 h), idle
  expiration (30 min), revocation at Stop/disable/uninstall/view removal;
- per-view/plugin/Core session quotas, per-session served-byte quota and a
  token bucket on asset requests;
- the asset path resolution of §5.5 (single decode, whitelist, descriptor
  walk with ``O_NOFOLLOW``), a MIME whitelist and the security headers of
  §5.7;
- the reserved ``__orbit__`` runtime namespace is served from the Core
  package, never from the plugin folder.

The module deliberately does not authenticate anything else: a ticket never
opens the administration API, another plugin, a plugin route or a Core file
(§5.12). No principal is ever created from it.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import logging
import os
import re
import secrets
import stat
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path, PurePosixPath
from typing import Any, Final

from orbit.core.errors import ErrorCode, NotFoundError, OrbitError, RateLimitedError
from orbit.core.events.bus import EventBus
from orbit.core.manifest.model import PluginManifest
from orbit.core.manifest.parser import ManifestParseError, parse_manifest_text, read_manifest_file
from orbit.core.permissions.audit import AuditLog
from orbit.core.plugins.registry.states import PluginState
from orbit.core.services import Service
from orbit.core.ui.web import (
    BRIDGE_VERSION,
    RESERVED_RUNTIME_DIR,
    WEB_ASSET_MAX_DEPTH,
    WEB_ASSET_MAX_FILE_BYTES,
    WEB_ASSET_MAX_PATH_LENGTH,
    WEB_ASSET_MAX_URL_LENGTH,
    WEB_ASSET_RATE_BURST,
    WEB_ASSET_RATE_PER_SECOND,
    WEB_INVALID_TICKET_LIMIT,
    WEB_INVALID_TICKET_WINDOW_SECONDS,
    WEB_SESSION_IDLE_SECONDS,
    WEB_SESSION_MAX_PER_CORE,
    WEB_SESSION_MAX_PER_PLUGIN,
    WEB_SESSION_MAX_PER_VIEW,
    WEB_SESSION_MAX_SECONDS,
    WEB_SESSION_MAX_SERVED_BYTES,
    WEB_SESSION_RENEW_AFTER_SECONDS,
    WEB_SESSION_TTL_SECONDS,
)

__all__ = [
    "WEB_RUNTIME_FILES",
    "AssetNamespace",
    "WebAssetResponse",
    "WebSession",
    "WebSessionError",
    "WebSessionGrant",
    "WebSessionQuotaError",
    "WebSessionRegistry",
    "WebTicketRedactionFilter",
    "WebViewManifestDeclaration",
    "core_public_origin",
    "format_iso",
    "load_web_view_declaration",
    "load_web_view_manifest_declaration",
    "redact_web_ticket",
    "validate_asset_path",
]

logger = logging.getLogger("orbit.core.ui.web_assets")

#: Ticket grammar: 32 bytes base64url without padding (WEB-SESSION-001).
_TICKET_RE: Final = re.compile(r"^[A-Za-z0-9_-]{43}$")
_PLUGIN_ID_RE: Final = re.compile(r"^[a-z][a-z0-9.-]*$")
_SEGMENT_RE: Final = re.compile(r"^[A-Za-z0-9._~-]+$")
_ALLOWED_PATH_CHARS: Final = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._~/-"
)
_RESERVED_DEVICE_NAMES: Final = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)

#: Manifest file name (same constant as the loader/pipeline).
_MANIFEST_FILE: Final = "orbit.plugin.yaml"

#: Reserved runtime files served under ``__orbit__`` and their content type.
WEB_RUNTIME_FILES: Final[dict[str, str]] = {
    "bridge.js": "text/javascript; charset=utf-8",
    "theme.css": "text/css; charset=utf-8",
    "fonts.css": "text/css; charset=utf-8",
}

#: Extension → Content-Type (15-01 §5.6). Deduced from the extension only.
_MEDIA_TYPES: Final[dict[str, str]] = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".avif": "image/avif",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
    ".ico": "image/x-icon",
}

#: States in which assets are served (15-01 §5.10: ACTIVE and PAUSED only).
_ASSET_SERVING_STATES: Final[frozenset[str]] = frozenset(
    {PluginState.ACTIVE.value, PluginState.PAUSED.value}
)

#: Plugin states for which a session survives (same broad set as the
#: descriptor registry): leaving it revokes every session of the plugin.
_SERVING_STATES: Final[frozenset[str]] = frozenset(
    {
        PluginState.ACTIVE.value,
        PluginState.DEGRADED.value,
        PluginState.PAUSED.value,
        PluginState.STARTING.value,
        PluginState.PAUSING.value,
        PluginState.RESUMING.value,
        PluginState.STOPPING.value,
        PluginState.LOADING.value,
    }
)

#: Desktop origins allowed to frame a web view (15-01 §4.5).
_TAURI_FRAME_ANCESTORS: Final[tuple[str, ...]] = (
    "tauri://localhost",
    "http://tauri.localhost",
    "https://tauri.localhost",
)

#: Permissions-Policy of the iframe document: everything refused (§4.2).
PERMISSIONS_POLICY: Final = (
    "accelerometer=(), autoplay=(), camera=(), clipboard-read=(), "
    "clipboard-write=(), display-capture=(), encrypted-media=(), fullscreen=(), "
    "geolocation=(), gyroscope=(), hid=(), idle-detection=(), magnetometer=(), "
    "microphone=(), midi=(), payment=(), picture-in-picture=(), "
    "publickey-credentials-get=(), screen-wake-lock=(), serial=(), usb=(), "
    "web-share=(), xr-spatial-tracking=()"
)

_TICKET_IN_PATH_RE: Final = re.compile(r"(/ui/web/)[A-Za-z0-9_-]{43}(/|$)")


# --- Errors -------------------------------------------------------------------


class WebSessionError(OrbitError):
    """A web-session request failed; carries the HTTP status of the route.

    The message is safe to expose (no ticket, no absolute path). ``404`` is
    the uniform answer of every session lookup failure; ``409`` marks a
    plugin that is not ACTIVE/PAUSED.
    """

    def __init__(
        self,
        message: str,
        *,
        code: str | ErrorCode = ErrorCode.NOT_FOUND,
        plugin_id: str | None = None,
        details: Mapping[str, Any] | None = None,
        http_status: int = 404,
    ) -> None:
        super().__init__(message, code=code, plugin_id=plugin_id, details=dict(details or {}))
        self.http_status = http_status


class WebSessionQuotaError(RateLimitedError):
    """A session quota is reached: 429 with ``Retry-After`` (WEB-SESSION-004)."""

    def __init__(self, message: str, *, reason: str = "session-limit") -> None:
        super().__init__(message, details={"reason": reason})
        self.reason = reason


# --- Small value objects ------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WebViewTarget:
    """Resolved metadata of one servable web view (never asset content)."""

    view_id: str
    entry_path: str
    assets_root: Path
    permission: str | None = None
    #: Bridge capabilities the manifest declared for this view (closed set,
    #: 15-01 §6.5). Metadata only: every call is still revalidated by the
    #: Host method table and the Core service behind it.
    bridge: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class WebSessionGrant:
    """The one-shot answer of a session creation: the only place a clear
    ticket ever exists (it is returned to the Host and never stored)."""

    session_id: str
    ticket: str
    expires_at: float
    renew_after_seconds: int
    entry_path: str
    bridge_version: str = BRIDGE_VERSION
    #: Declared bridge capabilities of the view, transported to the Host so
    #: `ui.ready` can answer the effective list (15-01 §6.4). Never a grant:
    #: the Host table and the Core services decide each call.
    bridge: tuple[str, ...] = ()

    def expires_at_iso(self) -> str:
        return format_iso(self.expires_at)


@dataclass(frozen=True, slots=True)
class WebSession:
    """Immutable snapshot of one live session (never holds the clear ticket)."""

    session_id: str
    plugin_id: str
    view_id: str
    created_at: float
    expires_at: float
    absolute_expires_at: float
    last_renewed_at: float
    last_activity_at: float
    entry_path: str
    assets_root: Path
    served_bytes: int


@dataclass(slots=True)
class _Session:
    """Mutable internal record: the digest only, never the ticket."""

    session_id: str
    plugin_id: str
    view_id: str
    ticket_digest: bytes
    created_at: float
    expires_at: float
    absolute_expires_at: float
    last_renewed_at: float
    last_activity_at: float
    entry_path: str
    assets_root: Path
    served_bytes: int = 0
    rate_tokens: float = WEB_ASSET_RATE_BURST
    rate_updated_at: float = field(default=0.0)

    def snapshot(self) -> WebSession:
        return WebSession(
            session_id=self.session_id,
            plugin_id=self.plugin_id,
            view_id=self.view_id,
            created_at=self.created_at,
            expires_at=self.expires_at,
            absolute_expires_at=self.absolute_expires_at,
            last_renewed_at=self.last_renewed_at,
            last_activity_at=self.last_activity_at,
            entry_path=self.entry_path,
            assets_root=self.assets_root,
            served_bytes=self.served_bytes,
        )


@dataclass(frozen=True, slots=True)
class AssetNamespace:
    """A resolved request path: either a runtime file or a disk walk."""

    segments: tuple[str, ...]
    is_entry: bool = False
    is_directory_index: bool = False
    runtime_name: str | None = None


@dataclass(frozen=True, slots=True)
class WebAssetResponse:
    """Transport-neutral asset answer (the route turns it into a Response)."""

    status_code: int
    body: bytes
    headers: dict[str, str]


def format_iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, UTC).isoformat()


# --- Origin helpers -----------------------------------------------------------


def core_public_origin(host: str, port: int) -> str:
    """Public origin of the Core computed from the configured bind address.

    A wildcard bind (``0.0.0.0``/``::``) is not a navigable origin: the
    loopback address is used. The Host header is never trusted (15-01 §4.5).
    """
    candidate = host.strip()
    if candidate in ("", "0.0.0.0", "::", "[::]"):
        candidate = "127.0.0.1"
    if ":" in candidate and not candidate.startswith("["):
        candidate = f"[{candidate}]"
    return f"http://{candidate}:{port}"


def _host_origins(core_origin: str, extra_origins: Sequence[str] = ()) -> str:
    """Origins allowed to frame a web view (15-01 §4.5), never ``*``.

    The Core origin (Host web served by the Core), the desktop origins and the
    operator-configured extras (``[server] allowed_frame_ancestors``, needed
    when the Host is served from another origin such as the Vite dev server).
    """
    ordered: list[str] = []
    for origin in (core_origin.rstrip("/"), *_TAURI_FRAME_ANCESTORS, *extra_origins):
        candidate = origin.strip().rstrip("/")
        if candidate and candidate not in ordered:
            ordered.append(candidate)
    return " ".join(ordered)


def _asset_origin(core_origin: str, host_origins: str, request_origin: str | None) -> str:
    """Origin to use in the asset CSP source (script-src/style-src/...).

    In production the Host is served by the Core, so the document origin is the
    Core origin. When the Host is served from another **configured** origin
    (Vite dev server, public origin behind a proxy), the asset requests arrive
    through it and the CSP must name that origin instead: the browser compares
    the source with the document URL, not with the server-side configured one.

    The request origin is never trusted blindly: it is used only when it is
    already one of the allowed Host origins (``[server] allowed_frame_ancestors``
    included), otherwise the Core origin is kept.
    """
    candidate = (request_origin or "").strip().rstrip("/")
    if candidate and candidate in host_origins.split():
        return candidate
    return core_origin


# --- Ticket redaction (WEB-ASSET-006) -----------------------------------------


def redact_web_ticket(text: str) -> str:
    """Replace a ticket segment of a web asset URL by ``[redacted]``.

    The pattern is the one mandated by 15-01 §5.11:
    ``(/ui/web/)[A-Za-z0-9_-]{43}(/|$)``.
    """
    return _TICKET_IN_PATH_RE.sub(r"\1[redacted]\2", text)


class WebTicketRedactionFilter(logging.Filter):
    """Logging filter that redacts web tickets from a record before emission.

    Uvicorn's access log would otherwise journal the full iframe URL. The
    Core disables that access log, but the filter is installed anyway as a
    defence in depth and is tested directly.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
        except Exception:  # pragma: no cover - defensive, malformed record
            return True
        redacted = redact_web_ticket(rendered)
        if redacted != rendered:
            record.msg = redacted
            record.args = ()
        return True


# --- Path validation (15-01 §5.5) --------------------------------------------


def validate_asset_path(value: str) -> tuple[tuple[str, ...], bool] | None:
    """Validate one relative asset path; return its segments and slash flag.

    The path arrives already percent-decoded exactly once by the HTTP
    framework; this function therefore never decodes again (a remaining
    ``%`` proves a double encoding and is refused). Every other rule of
    WEB-ASSET-001 steps 1-4 is applied: length, control characters, ``\\``,
    ``:``, non-ASCII, character whitelist, absolute path, empty/``.``/``..``
    segments, trailing dot/space, reserved device names, depth.

    Returns:
        ``(segments, trailing_slash)`` or ``None`` when the path is refused.
        An empty path returns ``((), False)``.
    """
    if len(value) > WEB_ASSET_MAX_PATH_LENGTH:
        return None
    if value == "":
        return (), False
    if any(ord(char) > 127 for char in value):
        return None
    if "\\" in value or ":" in value or "\x00" in value:
        return None
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        return None
    if any(char not in _ALLOWED_PATH_CHARS for char in value):
        return None
    if value.startswith("/"):
        return None
    trailing_slash = value.endswith("/")
    raw_segments = value.split("/")
    if trailing_slash:
        raw_segments = raw_segments[:-1]
    if value and not trailing_slash and any(segment == "" for segment in raw_segments):
        return None
    if any(segment == "" for segment in raw_segments):
        return None
    if len(raw_segments) > WEB_ASSET_MAX_DEPTH:
        return None
    for segment in raw_segments:
        if segment in (".", ".."):
            return None
        if segment.endswith(".") or segment.endswith(" "):
            return None
        if len(segment) > 255 or _SEGMENT_RE.fullmatch(segment) is None:
            return None
        base = segment.split(".", 1)[0].upper()
        if base in _RESERVED_DEVICE_NAMES:
            return None
    return tuple(raw_segments), trailing_slash


def _plan_asset(asset_path: str, entry_path: str) -> AssetNamespace | None:
    """Map a request path to a namespace (§5.5 steps 5-7)."""
    if len(asset_path) > WEB_ASSET_MAX_PATH_LENGTH:
        return None
    entry = validate_asset_path(entry_path)
    if entry is None or not entry[0] or entry[1]:
        return None
    requested = validate_asset_path(asset_path)
    if requested is None:
        return None
    segments, trailing_slash = requested
    if not segments:
        return AssetNamespace(segments=entry[0], is_entry=True)
    if trailing_slash:
        segments = (*segments, "index.html")
        return AssetNamespace(
            segments=segments,
            is_entry=segments == entry[0],
            is_directory_index=True,
        )
    if segments[0] == RESERVED_RUNTIME_DIR:
        if len(segments) == 2 and segments[1] in WEB_RUNTIME_FILES:
            return AssetNamespace(segments=segments, runtime_name=segments[1])
        return None
    return AssetNamespace(segments=segments, is_entry=segments == entry[0])


def _open_regular_file(root: Path, segments: Sequence[str]) -> tuple[int, int] | None:
    """Walk ``segments`` under ``root`` with ``O_NOFOLLOW`` and return a
    read-only descriptor of the final regular file plus its size.

    Every component is opened relative to its parent descriptor: a symlink,
    a non-directory intermediate or a non-regular final component fails the
    walk. The caller owns the returned descriptor and must close it.
    """
    flags_directory = getattr(os, "O_DIRECTORY", 0)
    flags_nofollow = getattr(os, "O_NOFOLLOW", 0)
    descriptors: list[int] = []
    try:
        root_fd = os.open(root, os.O_RDONLY | flags_directory)
        descriptors.append(root_fd)
        parent = root_fd
        for index, segment in enumerate(segments):
            last = index == len(segments) - 1
            flags = os.O_RDONLY | flags_nofollow
            if not last:
                flags |= flags_directory
            descriptor = os.open(segment, flags, dir_fd=parent)
            descriptors.append(descriptor)
            parent = descriptor
        info = os.fstat(parent)
        if not stat.S_ISREG(info.st_mode):
            return None
        resolved = _descriptor_path(parent)
        if resolved is not None and not resolved.is_relative_to(root.resolve()):
            return None
        return os.dup(parent), info.st_size
    except OSError:
        return None
    finally:
        for descriptor in descriptors:
            with contextlib.suppress(OSError):
                os.close(descriptor)


def _descriptor_path(descriptor: int) -> Path | None:
    """Real path behind an open descriptor (Linux ``/proc``), if available.

    Used as the final containment proof of WEB-ASSET-001 step 9. Platforms
    without ``/proc`` return ``None``: the ``O_NOFOLLOW`` walk already forbids
    symlinks at every component, so this is defence in depth, not the only
    barrier.
    """
    try:
        target = os.readlink(f"/proc/self/fd/{descriptor}")
    except OSError:
        return None
    if target.endswith(" (deleted)"):
        target = target[: -len(" (deleted)")]
    return Path(target)


def _read_descriptor(descriptor: int, size: int) -> bytes:
    chunks: list[bytes] = []
    remaining = size
    while remaining > 0:
        chunk = os.read(descriptor, min(remaining, 1024 * 1024))
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _runtime_asset(name: str) -> bytes:
    resource = resources.files("orbit.core.ui").joinpath("web_runtime", name)
    return resource.read_bytes()


@dataclass(frozen=True, slots=True)
class WebViewManifestDeclaration:
    """Web declaration of one view read from its manifest (data only)."""

    assets: str
    entry: str
    bridge: tuple[str, ...] = ()
    bridge_version: str = "1"


def load_web_view_manifest_declaration(
    plugins_dir: Path, plugin_id: str, qualified_view_id: str
) -> WebViewManifestDeclaration | None:
    """Read the web declaration of a view from its manifest, or ``None``.

    Data only: the manifest is parsed and validated as a document, no plugin
    code is imported (SEC-006). Any unreadable/invalid manifest is treated as
    an absent declaration, never an exception on the request path.
    """
    if _PLUGIN_ID_RE.fullmatch(plugin_id) is None:
        return None
    manifest_path = plugins_dir / plugin_id / _MANIFEST_FILE
    try:
        text = read_manifest_file(manifest_path)
        data = parse_manifest_text(text)
        if not isinstance(data, dict):
            return None
        manifest = PluginManifest.from_dict(data)
    except (ManifestParseError, OSError, ValueError, TypeError, KeyError):
        return None
    if manifest.ui is None:
        return None
    for item in manifest.ui.navigation:
        qualified = f"{manifest.id}.{item.id}"
        if qualified == qualified_view_id and item.web is not None:
            return WebViewManifestDeclaration(
                assets=item.web.assets,
                entry=item.web.entry,
                bridge=tuple(item.web.bridge),
                bridge_version=item.web.bridge_version,
            )
    return None


def load_web_view_declaration(
    plugins_dir: Path, plugin_id: str, qualified_view_id: str
) -> tuple[str, str] | None:
    """Read ``(assets, entry)`` of a web view from its manifest, or ``None``."""
    declaration = load_web_view_manifest_declaration(plugins_dir, plugin_id, qualified_view_id)
    if declaration is None:
        return None
    return declaration.assets, declaration.entry


# --- Registry -----------------------------------------------------------------


class WebSessionRegistry(Service):
    """Thread-safe in-memory registry of web sessions and their tickets.

    As a Core component it subscribes to the plugin lifecycle (revocation
    when a plugin leaves its serving states) and to navigation removals.
    It owns no persistence: a Core restart loses every session (15-01 §5.2).
    """

    def __init__(
        self,
        plugins_dir: Path,
        event_bus: EventBus | None = None,
        *,
        view_lookup: Callable[[str | None], Sequence[Any]] | None = None,
        plugin_state: Callable[[str], str | None] | None = None,
        permission_check: Callable[[str], bool] | None = None,
        audit_log: AuditLog | None = None,
        core_origin: str = "http://127.0.0.1:8765",
        frame_ancestors: Sequence[str] = (),
        clock: Callable[[], float] = time.time,
    ) -> None:
        super().__init__(name="web-sessions", dependencies=("event_bus",) if event_bus else ())
        self._plugins_dir = plugins_dir
        self._event_bus = event_bus
        self._producer = event_bus.create_producer("web-sessions") if event_bus else None
        self._view_lookup = view_lookup
        self._plugin_state = plugin_state
        self._permission_check = permission_check
        self._audit_log = audit_log
        self._core_origin = core_origin.rstrip("/")
        self._host_origins = _host_origins(self._core_origin, frame_ancestors)
        self._clock = clock
        self._lock = threading.RLock()
        self._sessions: dict[str, _Session] = {}
        self._by_digest: dict[bytes, str] = {}
        self._invalid_attempts: dict[str, deque[float]] = {}
        self._unsubscribe_lifecycle: Callable[[], None] | None = None
        self._unsubscribe_navigation: Callable[[], None] | None = None
        self._redaction_filter = WebTicketRedactionFilter()
        self._filter_loggers: tuple[logging.Logger, ...] = ()

    # ------------------------------------------------------------ service ---

    async def start(self) -> None:
        """Subscribe to lifecycle/navigation events and install the filter."""
        self._filter_loggers = tuple(
            logging.getLogger(name) for name in ("uvicorn.access", "uvicorn.error")
        )
        for target in self._filter_loggers:
            target.addFilter(self._redaction_filter)
        bus = self._event_bus
        if bus is not None:
            self._unsubscribe_lifecycle = bus.subscribe(
                "plugin.*.state.changed",
                self._on_state_changed,
                consumer="orbit.core.ui.web_assets",
            )
            self._unsubscribe_navigation = bus.subscribe(
                "ui.navigation.changed",
                self._on_navigation_changed,
                consumer="orbit.core.ui.web_assets",
            )

    async def stop(self) -> None:
        """Unsubscribe, drop every session and remove the log filters."""
        for unsubscribe in (self._unsubscribe_lifecycle, self._unsubscribe_navigation):
            if unsubscribe is not None:
                unsubscribe()
        self._unsubscribe_lifecycle = None
        self._unsubscribe_navigation = None
        for target in self._filter_loggers:
            target.removeFilter(self._redaction_filter)
        self._filter_loggers = ()
        with self._lock:
            self._sessions.clear()
            self._by_digest.clear()
            self._invalid_attempts.clear()

    # ---------------------------------------------------------- lifecycle ---

    def _on_state_changed(self, event: Any) -> None:
        data = getattr(event, "data", {}) or {}
        new_state = data.get("new_state")
        plugin_id = data.get("plugin_id")
        if not isinstance(plugin_id, str):
            return
        if isinstance(new_state, str) and new_state in _SERVING_STATES:
            return
        self.revoke_plugin(plugin_id, reason="plugin-stopped")

    def _on_navigation_changed(self, event: Any) -> None:
        data = getattr(event, "data", {}) or {}
        if data.get("operation") != "removed":
            return
        plugin_id = data.get("plugin_id")
        view_id = data.get("view_id")
        if isinstance(plugin_id, str) and isinstance(view_id, str):
            self.revoke_view(plugin_id, view_id, reason="navigated-away")

    # ------------------------------------------------------------- create ---

    def create(self, plugin_id: str, view_id: str) -> WebSessionGrant:
        """Open a web session for one existing web view.

        Raises:
            WebSessionError: Unknown plugin/view, declarative view, missing
                asset root/entry (404) or plugin not ACTIVE/PAUSED (409).
            PermissionDeniedError: The navigation permission is refused.
            WebSessionQuotaError: A session quota is reached (429).
        """
        target = self._resolve_target(plugin_id, view_id)
        now = self._clock()
        closed: list[tuple[_Session, str]] = []
        quota_reached = False
        grant: WebSessionGrant | None = None
        with self._lock:
            closed.extend(self._purge_locked(now))
            per_view = sum(
                1
                for session in self._sessions.values()
                if session.plugin_id == plugin_id and session.view_id == target.view_id
            )
            per_plugin = sum(
                1 for session in self._sessions.values() if session.plugin_id == plugin_id
            )
            total = len(self._sessions)
            if (
                per_view >= WEB_SESSION_MAX_PER_VIEW
                or per_plugin >= WEB_SESSION_MAX_PER_PLUGIN
                or total >= WEB_SESSION_MAX_PER_CORE
            ):
                quota_reached = True
            else:
                ticket = secrets.token_urlsafe(32)
                digest = hashlib.sha256(ticket.encode("ascii")).digest()
                session_id = f"ws_{secrets.token_hex(16)}"
                session = _Session(
                    session_id=session_id,
                    plugin_id=plugin_id,
                    view_id=target.view_id,
                    ticket_digest=digest,
                    created_at=now,
                    expires_at=now + WEB_SESSION_TTL_SECONDS,
                    absolute_expires_at=now + WEB_SESSION_MAX_SECONDS,
                    last_renewed_at=now,
                    last_activity_at=now,
                    entry_path=target.entry_path,
                    assets_root=target.assets_root,
                    rate_updated_at=now,
                )
                self._sessions[session_id] = session
                self._by_digest[digest] = session_id
                grant = WebSessionGrant(
                    session_id=session_id,
                    ticket=ticket,
                    expires_at=session.expires_at,
                    renew_after_seconds=WEB_SESSION_RENEW_AFTER_SECONDS,
                    entry_path=target.entry_path,
                    bridge=target.bridge,
                )
        self._notify_closed(closed)
        if quota_reached or grant is None:
            raise WebSessionQuotaError(
                "The web session quota is reached (4 per view, 16 per plugin, "
                "64 per Core); retry after the current session closes.",
            )
        session_id = grant.session_id
        self._audit(
            "web_session.opened",
            plugin_id=plugin_id,
            result="allowed",
            details={"session_id": session_id, "view_id": target.view_id},
        )
        self._publish(
            f"plugin.{plugin_id}.ui.web_session.opened",
            {
                "session_id": session_id,
                "view_id": target.view_id,
                "expires_at": format_iso(grant.expires_at),
            },
        )
        logger.info(
            "Web session opened: plugin=%r view=%r session=%r",
            plugin_id,
            target.view_id,
            session_id,
        )
        return grant

    def _resolve_target(self, plugin_id: str, view_id: str) -> WebViewTarget:
        if self._view_lookup is None:
            raise WebSessionError("The web asset service is not wired in this deployment.")
        state = self._plugin_state(plugin_id) if self._plugin_state is not None else None
        if state is None:
            raise WebSessionError(f"No plugin {plugin_id!r} is registered.", plugin_id=plugin_id)
        if state not in _ASSET_SERVING_STATES:
            raise WebSessionError(
                f"Plugin {plugin_id!r} is not active or paused (state {state!r}).",
                code=ErrorCode.PLUGIN_INACTIVE,
                plugin_id=plugin_id,
                http_status=409,
            )
        views = self._view_lookup(plugin_id)
        registered = next(
            (view for view in views if view.view_id in (view_id, f"{plugin_id}.{view_id}")),
            None,
        )
        if registered is None:
            raise WebSessionError(f"No view {view_id!r} for plugin {plugin_id!r}.")
        if registered.renderer != "web":
            raise WebSessionError(
                f"View {registered.view_id!r} is declarative: it has no web assets."
            )
        permission = registered.permission
        if (
            permission
            and self._permission_check is not None
            and not self._permission_check(permission)
        ):
            raise WebSessionError(
                f"Permission {permission!r} is not granted to this principal.",
                code=ErrorCode.PERMISSION_DENIED,
                plugin_id=plugin_id,
                http_status=403,
            )
        declaration = load_web_view_manifest_declaration(
            self._plugins_dir, plugin_id, registered.view_id
        )
        if declaration is None:
            raise WebSessionError(
                f"No web asset declaration is readable for view {registered.view_id!r}."
            )
        assets, declared_entry = declaration.assets, declaration.entry
        plugin_root = (self._plugins_dir / plugin_id).resolve()
        assets_root = (self._plugins_dir / plugin_id / assets).resolve()
        if (
            not assets_root.is_relative_to(plugin_root)
            or not assets_root.is_dir()
            or (self._plugins_dir / plugin_id / assets).is_symlink()
        ):
            raise WebSessionError(f"The asset root of view {registered.view_id!r} is invalid.")
        entry_path = registered.web_entry or declared_entry
        planned = validate_asset_path(entry_path)
        if planned is None or not planned[0] or planned[1]:
            raise WebSessionError(f"The entry page of view {registered.view_id!r} is invalid.")
        entry_file = assets_root.joinpath(*planned[0])
        try:
            entry_stat = entry_file.lstat()
        except OSError:
            raise WebSessionError(
                f"The entry page of view {registered.view_id!r} does not exist."
            ) from None
        if not stat.S_ISREG(entry_stat.st_mode) or entry_file.is_symlink():
            raise WebSessionError(f"The entry page of view {registered.view_id!r} is invalid.")
        return WebViewTarget(
            view_id=registered.view_id,
            entry_path=entry_path,
            assets_root=assets_root,
            permission=permission,
            bridge=declaration.bridge,
        )

    # -------------------------------------------------------------- renew ---

    def renew(self, session_id: str) -> float | None:
        """Extend one session by the sliding TTL, capped by the absolute cap.

        Returns the new ``expires_at`` epoch, or ``None`` when the session is
        unknown or expired (the caller answers a uniform 404).
        """
        now = self._clock()
        closed: list[tuple[_Session, str]] = []
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return None
            reason = self._expiration_reason(session, now)
            if reason is not None:
                self._drop_locked(session, reason, closed)
                result: float | None = None
            else:
                session.expires_at = min(now + WEB_SESSION_TTL_SECONDS, session.absolute_expires_at)
                session.last_renewed_at = now
                session.last_activity_at = now
                result = session.expires_at
        self._notify_closed(closed)
        return result

    def renew_for(self, plugin_id: str, view_id: str, session_id: str) -> float | None:
        """Renew a session only when it belongs to the URL's plugin/view."""
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return None
            qualified = f"{plugin_id}.{view_id}"
            if session.plugin_id != plugin_id or session.view_id not in (view_id, qualified):
                return None
        return self.renew(session_id)

    # ------------------------------------------------------------- revoke ---

    def revoke(self, session_id: str, reason: str = "closed") -> bool:
        """Close one session; its next asset request answers 404."""
        closed: list[tuple[_Session, str]] = []
        with self._lock:
            session = self._sessions.get(session_id)
            if session is not None:
                self._drop_locked(session, reason, closed)
        self._notify_closed(closed)
        return bool(closed)

    def revoke_for(self, plugin_id: str, view_id: str, session_id: str) -> bool:
        """Revoke a session only when it belongs to the URL's plugin/view.

        Unknown or foreign ids are a no-op (the DELETE route is idempotent
        and never discloses whether a session exists).
        """
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return False
            qualified = f"{plugin_id}.{view_id}"
            if session.plugin_id != plugin_id or session.view_id not in (view_id, qualified):
                return False
        return self.revoke(session_id, reason="navigated-away")

    def revoke_plugin(self, plugin_id: str, reason: str = "plugin-stopped") -> int:
        """Close every session of one plugin (Stop/disable/restart)."""
        closed: list[tuple[_Session, str]] = []
        with self._lock:
            for session in list(self._sessions.values()):
                if session.plugin_id == plugin_id:
                    self._drop_locked(session, reason, closed)
        self._notify_closed(closed)
        return len(closed)

    def revoke_view(self, plugin_id: str, view_id: str, reason: str = "navigated-away") -> int:
        """Close every session of one view (navigation removal)."""
        closed: list[tuple[_Session, str]] = []
        with self._lock:
            for session in list(self._sessions.values()):
                if session.plugin_id == plugin_id and session.view_id == view_id:
                    self._drop_locked(session, reason, closed)
        self._notify_closed(closed)
        return len(closed)

    def purge_expired(self) -> int:
        """Drop every expired session; return the number closed."""
        closed: list[tuple[_Session, str]] = []
        with self._lock:
            closed = self._purge_locked(self._clock())
        self._notify_closed(closed)
        return len(closed)

    def session_count(self) -> int:
        with self._lock:
            return len(self._sessions)

    # ------------------------------------------------------------ resolve ---

    def resolve(self, ticket: str) -> WebSession | None:
        """Resolve one ticket to its live session, or ``None`` (§5.2).

        The digest is looked up then compared with :func:`hmac.compare_digest`;
        expiration, inactivity and the absolute cap are enforced here.
        """
        if _TICKET_RE.fullmatch(ticket) is None:
            return None
        digest = hashlib.sha256(ticket.encode("ascii")).digest()
        now = self._clock()
        closed: list[tuple[_Session, str]] = []
        snapshot: WebSession | None = None
        with self._lock:
            session_id = self._by_digest.get(digest)
            session = self._sessions.get(session_id) if session_id is not None else None
            if session is not None and hmac.compare_digest(session.ticket_digest, digest):
                reason = self._expiration_reason(session, now)
                if reason is None:
                    session.last_activity_at = now
                    snapshot = session.snapshot()
                else:
                    self._drop_locked(session, reason, closed)
        self._notify_closed(closed)
        return snapshot

    # -------------------------------------------------------- asset serving ---

    def serve(
        self,
        *,
        plugin_id: str,
        ticket: str,
        asset_path: str,
        client: str = "",
        request_origin: str | None = None,
    ) -> WebAssetResponse:
        """Serve one asset of the ticket's session (GET/HEAD body).

        Every failure is the uniform 404 of §5.9 except the rate limits
        (429 with ``Retry-After``). The ticket never appears in the answer.
        """
        now = self._clock()
        session = self.resolve(ticket)
        if session is None:
            return self._invalid_ticket_answer(client, now)
        if session.plugin_id != plugin_id:
            # A valid ticket presented under another plugin id is an unknown
            # ticket (WEB-SESSION-002): same uniform answer.
            return self._invalid_ticket_answer(client, now)
        state = self._plugin_state(plugin_id) if self._plugin_state is not None else None
        if state is not None and state not in _ASSET_SERVING_STATES:
            self.revoke(session.session_id, reason="plugin-stopped")
            return _not_found(self._host_origins)
        if not self._take_rate_token(session.session_id, now):
            return _rate_limited()
        if len(asset_path) + len(plugin_id) + len(ticket) + 32 > WEB_ASSET_MAX_URL_LENGTH:
            return _not_found(self._host_origins)
        namespace = _plan_asset(asset_path, session.entry_path)
        if namespace is None:
            return _not_found(self._host_origins)
        if namespace.runtime_name is not None:
            body = _runtime_asset(namespace.runtime_name)
            if not self._record_bytes(session.session_id, len(body)):
                return _not_found(self._host_origins)
            return self._asset_answer(
                plugin_id=plugin_id,
                ticket=ticket,
                name=namespace.runtime_name,
                body=body,
                content_type=WEB_RUNTIME_FILES[namespace.runtime_name],
                request_origin=request_origin,
            )
        opened = _open_regular_file(session.assets_root, namespace.segments)
        if opened is None:
            return _not_found(self._host_origins)
        descriptor, size = opened
        try:
            name = namespace.segments[-1]
            content_type = _MEDIA_TYPES.get(PurePosixPath(name).suffix.lower())
            if content_type is None:
                return _not_found(self._host_origins)
            if name.lower().endswith(".html") and not (
                namespace.is_entry or namespace.is_directory_index
            ):
                return _not_found(self._host_origins)
            if size > WEB_ASSET_MAX_FILE_BYTES:
                logger.warning(
                    "Web asset refused (too large): plugin=%r view=%r session=%r size=%s",
                    session.plugin_id,
                    session.view_id,
                    session.session_id,
                    size,
                )
                return _not_found(self._host_origins)
            with self._lock:
                remaining = WEB_SESSION_MAX_SERVED_BYTES - session.served_bytes
            if size > remaining:
                self.revoke(session.session_id, reason="quota")
                return _not_found(self._host_origins)
            body = _read_descriptor(descriptor, size)
        finally:
            os.close(descriptor)
        if not self._record_bytes(session.session_id, len(body)):
            return _not_found(self._host_origins)
        return self._asset_answer(
            plugin_id=plugin_id,
            ticket=ticket,
            name=name,
            body=body,
            content_type=content_type,
            request_origin=request_origin,
        )

    def _invalid_ticket_answer(self, client: str, now: float) -> WebAssetResponse:
        if not self._note_invalid_ticket(client, now):
            return _rate_limited()
        return _not_found(self._host_origins)

    def _note_invalid_ticket(self, client: str, now: float) -> bool:
        """Sliding-window limit of invalid tickets per client (§5.9)."""
        key = client or "unknown"
        with self._lock:
            attempts = self._invalid_attempts.get(key)
            if attempts is None:
                if len(self._invalid_attempts) >= 1024:
                    self._invalid_attempts.pop(next(iter(self._invalid_attempts)))
                attempts = deque()
                self._invalid_attempts[key] = attempts
            horizon = now - WEB_INVALID_TICKET_WINDOW_SECONDS
            while attempts and attempts[0] <= horizon:
                attempts.popleft()
            if len(attempts) >= WEB_INVALID_TICKET_LIMIT:
                return False
            attempts.append(now)
            return True

    def _take_rate_token(self, session_id: str, now: float) -> bool:
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return False
            elapsed = max(0.0, now - session.rate_updated_at)
            session.rate_tokens = min(
                WEB_ASSET_RATE_BURST,
                session.rate_tokens + elapsed * WEB_ASSET_RATE_PER_SECOND,
            )
            session.rate_updated_at = now
            if session.rate_tokens < 1.0:
                return False
            session.rate_tokens -= 1.0
            return True

    def _record_bytes(self, session_id: str, count: int) -> bool:
        closed: list[tuple[_Session, str]] = []
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return False
            if session.served_bytes + count > WEB_SESSION_MAX_SERVED_BYTES:
                self._drop_locked(session, "quota", closed)
                result = False
            else:
                session.served_bytes += count
                result = True
        self._notify_closed(closed)
        return result

    def _asset_answer(
        self,
        *,
        plugin_id: str,
        ticket: str,
        name: str,
        body: bytes,
        content_type: str,
        request_origin: str | None = None,
    ) -> WebAssetResponse:
        headers = _asset_headers(
            core_origin=_asset_origin(self._core_origin, self._host_origins, request_origin),
            plugin_id=plugin_id,
            ticket=ticket,
            host_origins=self._host_origins,
            content_type=content_type,
        )
        headers["Content-Length"] = str(len(body))
        logger.debug("Web asset served: name=%r bytes=%s", name, len(body))
        return WebAssetResponse(status_code=200, body=body, headers=headers)

    # ------------------------------------------------------------ internal ---

    def _expiration_reason(self, session: _Session, now: float) -> str | None:
        if now >= session.absolute_expires_at:
            return "expired"
        if now >= session.expires_at:
            return "expired"
        if now - session.last_activity_at > WEB_SESSION_IDLE_SECONDS:
            return "expired"
        return None

    def _purge_locked(self, now: float) -> list[tuple[_Session, str]]:
        closed: list[tuple[_Session, str]] = []
        for session in list(self._sessions.values()):
            reason = self._expiration_reason(session, now)
            if reason is not None:
                self._drop_locked(session, reason, closed)
        return closed

    def _drop_locked(
        self, session: _Session, reason: str, closed: list[tuple[_Session, str]]
    ) -> None:
        self._sessions.pop(session.session_id, None)
        self._by_digest.pop(session.ticket_digest, None)
        closed.append((session, reason))

    def _notify_closed(self, closed: Sequence[tuple[_Session, str]]) -> None:
        for session, reason in closed:
            logger.info(
                "Web session closed: plugin=%r view=%r session=%r reason=%r",
                session.plugin_id,
                session.view_id,
                session.session_id,
                reason,
            )
            self._publish(
                f"plugin.{session.plugin_id}.ui.web_session.closed",
                {
                    "session_id": session.session_id,
                    "view_id": session.view_id,
                    "reason": reason,
                },
            )
            self._audit(
                "web_session.closed",
                plugin_id=session.plugin_id,
                result="closed",
                details={
                    "session_id": session.session_id,
                    "view_id": session.view_id,
                    "reason": reason,
                },
            )

    def _publish(self, event_type: str, payload: Mapping[str, Any]) -> None:
        producer = self._producer
        if self._event_bus is None or producer is None:
            return
        try:
            self._event_bus.publish_threadsafe(event_type, dict(payload), producer=producer)
        except Exception as error:  # best effort: the bus never fails a request
            logger.debug("Web session event %r not published: %s", event_type, error)

    def _audit(
        self,
        action: str,
        *,
        plugin_id: str,
        result: str,
        details: Mapping[str, Any],
    ) -> None:
        if self._audit_log is None:
            return
        try:
            self._audit_log.append(
                principal="user",
                object=f"plugin:{plugin_id}:web-session",
                action=action,
                result=result,
                details={"plugin_id": plugin_id, **details},
            )
        except Exception:  # pragma: no cover - storage failure is logged, not hidden
            logger.exception("Web session audit append failed for action %r", action)


# --- Header builders ----------------------------------------------------------


def _content_security_policy(asset_base: str, host_origins: str) -> str:
    return (
        "default-src 'none'; "
        f"script-src {asset_base}; "
        f"style-src {asset_base} 'unsafe-inline'; "
        f"img-src {asset_base} data:; "
        f"font-src {asset_base}; "
        "media-src 'none'; object-src 'none'; frame-src 'none'; child-src 'none'; "
        "worker-src 'none'; manifest-src 'none'; connect-src 'none'; "
        "form-action 'none'; base-uri 'none'; "
        f"frame-ancestors {host_origins}; sandbox allow-scripts"
    )


def _asset_headers(
    *,
    core_origin: str,
    plugin_id: str,
    ticket: str,
    host_origins: str,
    content_type: str,
) -> dict[str, str]:
    asset_base = f"{core_origin}/api/plugins/{plugin_id}/ui/web/{ticket}/"
    return {
        "Content-Type": content_type,
        "Content-Security-Policy": _content_security_policy(asset_base, host_origins),
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Cache-Control": "no-store",
        # Spec 15-01 §5.7: the iframe origin is opaque, so CORS-enabled
        # sub-resources (ES modules, fonts) need this exact allowance.
        "Access-Control-Allow-Origin": "null",
        "Vary": "Origin",
        # Spec 15-01 §5.7. (The prompt says same-origin; with an opaque
        # origin that would block every asset — see the report.)
        "Cross-Origin-Resource-Policy": "cross-origin",
        "Permissions-Policy": PERMISSIONS_POLICY,
        "Content-Disposition": "inline",
    }


def _error_headers(host_origins: str) -> dict[str, str]:
    """Uniform headers of every 404: no ticket, no origin, no variation."""
    return {
        "Content-Type": "text/plain; charset=utf-8",
        "Content-Security-Policy": (
            "default-src 'none'; connect-src 'none'; form-action 'none'; "
            f"base-uri 'none'; frame-ancestors {host_origins}; sandbox allow-scripts"
        ),
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Cache-Control": "no-store",
        "Access-Control-Allow-Origin": "null",
        "Vary": "Origin",
        "Cross-Origin-Resource-Policy": "cross-origin",
        "Permissions-Policy": PERMISSIONS_POLICY,
    }


def _not_found(host_origins: str) -> WebAssetResponse:
    return WebAssetResponse(
        status_code=404, body=b"Not found.", headers=_error_headers(host_origins)
    )


def _rate_limited() -> WebAssetResponse:
    return WebAssetResponse(
        status_code=429,
        body=b"Rate limited.",
        headers={
            "Content-Type": "text/plain; charset=utf-8",
            "Cache-Control": "no-store",
            "Retry-After": "1",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        },
    )


# Re-exported for the route module's convenience.
def not_found_error(plugin_id: str) -> NotFoundError:
    """A uniform safe 404 error for the session routes."""
    return NotFoundError("Not found.", plugin_id=plugin_id)
