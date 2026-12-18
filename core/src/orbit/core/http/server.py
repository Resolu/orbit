"""The single Core-owned HTTP server, exposed as a registry service.

GLOB-001 (VALIDATED, DEC-V07): one HTTP server, owned by the Core. The
implementation is FastAPI on Uvicorn (DEC-P01) running on the single Core
asyncio loop (DEC-P02). Uvicorn signal handling is disabled: signal control
belongs to the CLI/bootstrap layer.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import socket
from collections.abc import Generator
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI

from orbit.core.http.app import CoreSnapshotProvider, create_core_http_app
from orbit.core.services import Service

logger = logging.getLogger("orbit.core.http")

#: Timeout granted to uvicorn for its own graceful shutdown, before forcing.
_SERVER_STOP_TIMEOUT_SECONDS = 5.0


class OrbitHttpError(RuntimeError):
    """Raised when the Core HTTP server cannot start (blocking failure)."""


class _CoreUvicornServer(uvicorn.Server):
    """Uvicorn server that never installs its own signal handlers.

    SIGINT/SIGTERM are handled once, at the CLI/bootstrap level, so that the
    graceful shutdown sequence drives uvicorn (instead of uvicorn racing the
    Core shutdown).
    """

    @contextlib.contextmanager
    def capture_signals(self) -> Generator[None, None, None]:
        yield


class CoreHttpServer(Service):
    """The unique HTTP server of the Core, managed as a registry component.

    The listening socket is bound by this component before uvicorn starts, so
    that an occupied port or an unreachable interface is an explicit,
    blocking startup failure (prompt 01-02 §5.9).
    """

    def __init__(
        self,
        snapshot: CoreSnapshotProvider,
        *,
        host: str,
        port: int,
        start_timeout: float = 10.0,
        admin_api: Any = None,
        ui_web_dir: Path | None = None,
    ) -> None:
        super().__init__("http-server")
        self._snapshot = snapshot
        self._host = host
        self._port = port
        self._start_timeout = start_timeout
        self._app = create_core_http_app(snapshot, admin_api=admin_api, ui_web_dir=ui_web_dir)
        self._server: _CoreUvicornServer | None = None
        self._serve_task: asyncio.Task[None] | None = None
        self._socket: socket.socket | None = None

    @property
    def app(self) -> FastAPI:
        """The FastAPI application served by this component."""
        return self._app

    async def start(self) -> None:
        """Bind the listening socket and run uvicorn until started.

        Raises:
            OrbitHttpError: If the socket cannot be bound or uvicorn fails to
                accept connections within the start timeout.
        """
        bound_socket = self._bind_socket()
        config = uvicorn.Config(
            self._app,
            host=self._host,
            port=self._port,
            log_config=None,
            access_log=False,
            lifespan="off",
        )
        self._server = _CoreUvicornServer(config)
        self._socket = bound_socket
        self._serve_task = asyncio.create_task(
            self._server.serve(sockets=[bound_socket]),
            name="orbit-http-server",
        )
        try:
            await asyncio.wait_for(self._wait_until_started(), timeout=self._start_timeout)
        except asyncio.CancelledError:
            await self._abort_startup()
            raise
        except BaseException as exc:  # uvicorn may raise SystemExit on startup failure
            await self._abort_startup()
            msg = f"The Core HTTP server failed to start on {self._host}:{self._port}"
            raise OrbitHttpError(msg) from exc
        logger.info("Core HTTP server listening on %s:%d", self._host, self._port)

    async def stop(self) -> None:
        """Ask uvicorn to exit gracefully, then force if it does not comply."""
        server, serve_task = self._server, self._serve_task
        if server is None or serve_task is None:
            return
        server.should_exit = True
        await self._await_serve(serve_task, timeout=_SERVER_STOP_TIMEOUT_SECONDS)
        if not serve_task.done():
            logger.warning("HTTP server did not exit gracefully; forcing exit")
            server.force_exit = True
            await self._await_serve(serve_task, timeout=_SERVER_STOP_TIMEOUT_SECONDS)
            if not serve_task.done():
                serve_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await serve_task
        self._reap_serve_task()
        self._server = None
        self._serve_task = None
        logger.info("Core HTTP server stopped")

    async def _wait_until_started(self) -> None:
        if self._server is None or self._serve_task is None:
            msg = "HTTP server start called without a configured uvicorn server"
            raise OrbitHttpError(msg)
        while not self._server.started:
            if self._serve_task.done():
                await self._serve_task  # re-raise the uvicorn failure
                msg = "Uvicorn exited during startup without a reported error"
                raise OrbitHttpError(msg)
            await asyncio.sleep(0.02)

    async def _abort_startup(self) -> None:
        if self._serve_task is not None and not self._serve_task.done():
            self._serve_task.cancel()
        if self._serve_task is not None:
            with contextlib.suppress(BaseException):
                await self._serve_task
        self._close_socket()
        self._server = None
        self._serve_task = None

    async def _await_serve(self, serve_task: asyncio.Task[None], *, timeout: float) -> None:
        done, _pending = await asyncio.wait({serve_task}, timeout=timeout)
        if serve_task in done:
            self._reap_serve_task()

    def _reap_serve_task(self) -> None:
        task = self._serve_task
        if task is None or task.cancelled() or not task.done():
            return
        exc = task.exception()
        if exc is not None:
            logger.error("HTTP server task ended with an error: %s", exc)

    def _close_socket(self) -> None:
        if self._socket is not None:
            with contextlib.suppress(OSError):
                self._socket.close()
            self._socket = None

    def _bind_socket(self) -> socket.socket:
        server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            server_socket.bind((self._host, self._port))
            server_socket.listen(128)
            server_socket.setblocking(False)
        except OSError as exc:
            server_socket.close()
            msg = f"Cannot bind the Core HTTP server on {self._host}:{self._port}: {exc}"
            raise OrbitHttpError(msg) from exc
        return server_socket
