"""Static UI web build served by the Core (DEC-T04, DEC-T15, prompt 13-01).

The web UI is a Vite build: ``index.html`` plus content-hashed assets under
``assets/``. The Core is the only HTTP server (GLOB-001): it serves that
build from a dedicated directory (``<orbit-home>/web/`` by default, override
with ``ORBIT_WEB_DIR``) instead of requiring a second static server.

Security and caching rules (DEC-T15, technology/09 §4):

- every response carries a restrictive Content-Security-Policy (``self``
  only: no inline script, no remote origin, no framing);
- ``index.html`` is never cached (``no-cache`` + strong ``ETag``): a
  deployment update is a directory replacement picked up on the next
  request, without a Core restart;
- content-hashed assets (``name-<hash>.js``) are cached forever
  (``immutable``); unhashed files are revalidated;
- a request can never escape the dedicated directory: ``..`` segments,
  absolute paths and symlinks pointing outside are refused;
- unknown non-asset paths fall back to ``index.html`` for the frontend SPA
  router, while ``/api/*`` keeps the Core JSON error contract.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
from pathlib import Path
from typing import Final

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response

from orbit.core import DEFAULT_WEB_DIR_NAME, ENV_ORBIT_WEB_DIR

logger = logging.getLogger("orbit.core.http")

#: Entry document of the Vite build.
INDEX_FILE: Final = "index.html"

#: Vite output directory of the hashed bundles.
ASSETS_DIR: Final = "assets"

#: Restrictive CSP of the served UI (DEC-T15: ``self`` only).
#: ``style-src`` allows inline styles because Vue components bind dynamic
#: ``style`` attributes; scripts never allow inline or remote code.
CONTENT_SECURITY_POLICY: Final = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'"
)

#: Long cache for content-hashed assets (DEC-T15).
IMMUTABLE_CACHE: Final = "public, max-age=31536000, immutable"

#: Revalidation cache for the entry document and unhashed files.
NO_CACHE: Final = "no-cache"

#: Vite content hash suffix: ``index-B26cGkwE.js``.
_HASHED_NAME_RE: Final = re.compile(r"-[A-Za-z0-9_-]{8,}\.[A-Za-z0-9]+$")

#: Response headers shared by every static response.
_SECURITY_HEADERS: Final = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
}


def resolve_web_dir(home: Path, env: dict[str, str] | None = None) -> Path:
    """Resolve the directory served as the web UI.

    ``ORBIT_WEB_DIR`` overrides the default ``<orbit-home>/web`` (the
    documented deployment location of technology/09 §2).
    """
    environment = os.environ if env is None else env
    raw = environment.get(ENV_ORBIT_WEB_DIR)
    if raw:
        return Path(raw).expanduser()
    return home / DEFAULT_WEB_DIR_NAME


def _is_hashed_asset(name: str) -> bool:
    return _HASHED_NAME_RE.search(name) is not None


def _resolve_within(root: Path, relative: str) -> Path | None:
    """Resolve ``relative`` under ``root``, or ``None`` when it escapes.

    Rejects absolute paths, ``..`` segments and symlinks whose target lies
    outside the dedicated directory (the resolved path must stay under the
    resolved root).
    """
    normalized = relative.replace("\\", "/")
    if normalized.startswith("/"):
        return None
    candidate = (root / normalized).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


def _index_response(index: Path) -> HTMLResponse:
    body = index.read_bytes()
    etag = f'"{hashlib.sha256(body).hexdigest()}"'
    headers = {
        **_SECURITY_HEADERS,
        "Cache-Control": NO_CACHE,
        "ETag": etag,
    }
    return HTMLResponse(content=body, headers=headers)


def _file_response(target: Path) -> FileResponse:
    cache = IMMUTABLE_CACHE if _is_hashed_asset(target.name) else NO_CACHE
    return FileResponse(target, headers={**_SECURITY_HEADERS, "Cache-Control": cache})


def _not_found(message: str = "Not found.") -> PlainTextResponse:
    return PlainTextResponse(message, status_code=404, headers=dict(_SECURITY_HEADERS))


def _is_spa_route(relative: str) -> bool:
    """Whether a missing path is a frontend route (SPA fallback) or an asset.

    Missing assets (``assets/*`` or any path with a file suffix other than
    ``.html``) are real 404s; extension-less paths are client-side routes.
    """
    if relative.startswith(f"{ASSETS_DIR}/"):
        return False
    suffix = Path(relative).suffix
    return suffix in ("", ".html")


def _serve(web_dir: Path, relative: str) -> Response:
    root = web_dir.resolve()
    target = _resolve_within(root, relative) if relative else root / INDEX_FILE
    if target is not None and target.is_file():
        if target.name == INDEX_FILE:
            return _index_response(target)
        return _file_response(target)
    if _is_spa_route(relative):
        index = root / INDEX_FILE
        if index.is_file():
            return _index_response(index)
    return _not_found()


def ui_version(web_dir: Path) -> str | None:
    """Content version of the deployed UI (hash of ``index.html``), if present."""
    index = web_dir / INDEX_FILE
    try:
        return hashlib.sha256(index.read_bytes()).hexdigest()
    except OSError:
        return None


def install_ui_static(app: FastAPI, web_dir: Path) -> None:
    """Serve the static UI build at ``/`` and ``/ui/`` (DEC-T04).

    Must be called **after** the API routers so the catch-all never shadows
    ``/api/*``. The deployment directory is read on every request, so
    replacing it is enough to publish a new UI (DEC-T15).
    """
    app.state.ui_web_dir = web_dir
    app.state.ui_version = ui_version(web_dir)

    def _track_version() -> None:
        current = ui_version(web_dir)
        if current != app.state.ui_version:
            logger.info(
                "Served UI web build changed: %s -> %s (directory %s)",
                app.state.ui_version,
                current,
                web_dir,
            )
            app.state.ui_version = current

    def _handle(relative: str) -> Response:
        _track_version()
        return _serve(web_dir, relative)

    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    async def ui_root() -> Response:  # pragma: no cover - thin adapter
        return _handle("")

    @app.api_route("/ui", methods=["GET", "HEAD"], include_in_schema=False)
    @app.api_route("/ui/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def ui_prefixed(path: str = "") -> Response:  # pragma: no cover - thin adapter
        return _handle(path)

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def ui_fallback(path: str) -> Response:  # pragma: no cover - thin adapter
        # The API namespace keeps the Core JSON error contract (arch. 10 §9):
        # never answer a frontend document to an unknown API route.
        if path.startswith("api/") or path in ("docs", "redoc", "openapi.json"):
            raise HTTPException(status_code=404, detail="Not found.")
        return _handle(path)


__all__ = [
    "ASSETS_DIR",
    "CONTENT_SECURITY_POLICY",
    "IMMUTABLE_CACHE",
    "INDEX_FILE",
    "NO_CACHE",
    "install_ui_static",
    "resolve_web_dir",
    "ui_version",
]
