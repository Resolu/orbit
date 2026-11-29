"""Command-line entry point of the Orbit Core (prompt 01-02).

The CLI holds no logic: ``orbit start`` delegates to the bootstrap
(:class:`orbit.core.app.OrbitApp`) and ``orbit stop`` signals the running
Core (SIGTERM via a pid file). Plugin administration is intentionally absent
until the PluginManager lands (prompt 02-06).
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import os
import signal
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from orbit.core.app import OrbitApp, OrbitStartupError
from orbit.core.defaults import DEFAULT_PLUGINS_STOP_TIMEOUT_SECONDS
from orbit.core.paths import OrbitPathError, OrbitPaths, resolve_orbit_paths

logger = logging.getLogger("orbit.core.cli")

#: Name of the pid file written in the Orbit home by ``orbit start``.
PID_FILE_NAME = "orbit.pid"

#: Extra time granted to ``orbit stop`` beyond the Core stop timeout.
_STOP_GRACE_SECONDS = 5.0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point; returns the process exit code."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "start":
        return _cmd_start()
    if args.command == "stop":
        return _cmd_stop()
    parser.error(f"unknown command {args.command!r}")  # pragma: no cover - argparse guard
    return 2  # pragma: no cover - unreachable


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="orbit",
        description="Control the Orbit Core (no plugin administration here).",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("start", help="Start the Orbit core in the foreground.")
    subparsers.add_parser("stop", help="Stop a running Orbit core (SIGTERM).")
    return parser


def _pid_file(paths: OrbitPaths) -> Path:
    return paths.home / PID_FILE_NAME


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)sZ %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )


def _cmd_start() -> int:
    _configure_logging()
    logger.info("Orbit core starting (pid %d)", os.getpid())
    try:
        paths = resolve_orbit_paths()
        paths.ensure_directories()
    except OrbitPathError as exc:
        logger.error("%s", exc)
        return 1
    pid_file = _pid_file(paths)
    try:
        pid_file.write_text(f"{os.getpid()}\n", encoding="utf-8")
    except OSError as exc:
        logger.error("Cannot write pid file %s: %s", pid_file, exc)
        return 1
    app = OrbitApp(paths)
    try:
        return asyncio.run(_run_core(app))
    except OrbitStartupError as exc:
        logger.error("%s", exc)
        return 1
    except KeyboardInterrupt:  # e.g. second Ctrl-C before handlers were installed
        logger.warning("Interrupted before the shutdown handlers were installed")
        return 1
    finally:
        with contextlib.suppress(OSError):
            pid_file.unlink(missing_ok=True)


async def _run_core(app: OrbitApp) -> int:
    loop = asyncio.get_running_loop()
    stop_event = asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        _install_signal_handler(loop, sig, stop_event)
    await app.start()
    logger.info("Orbit core is running; send SIGINT/SIGTERM (or `orbit stop`) to shut down")
    await stop_event.wait()
    logger.info("Shutdown requested; stopping the Orbit core...")
    await app.stop()
    logger.info("Orbit core stopped")
    return 0


def _install_signal_handler(
    loop: asyncio.AbstractEventLoop,
    sig: signal.Signals,
    stop_event: asyncio.Event,
) -> None:
    try:
        loop.add_signal_handler(sig, stop_event.set)
    except NotImplementedError:  # Windows: loop signal handlers are unsupported
        signal.signal(sig, lambda *_args: loop.call_soon_threadsafe(stop_event.set))


def _cmd_stop(
    stop_wait_timeout: float = DEFAULT_PLUGINS_STOP_TIMEOUT_SECONDS + _STOP_GRACE_SECONDS,
) -> int:
    _configure_logging()
    try:
        paths = resolve_orbit_paths()
    except OrbitPathError as exc:
        logger.error("%s", exc)
        return 1
    pid_file = _pid_file(paths)
    if not pid_file.is_file():
        print(f"Orbit is not running (no pid file at {pid_file}).")
        return 1
    raw = pid_file.read_text(encoding="utf-8").strip()
    try:
        pid = int(raw)
    except ValueError:
        print(f"Invalid pid file {pid_file}: unexpected content {raw!r}.")
        return 1
    if not _process_alive(pid):
        print(f"Orbit is not running (stale pid file for pid {pid}); removing it.")
        with contextlib.suppress(OSError):
            pid_file.unlink(missing_ok=True)
        return 1
    os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + stop_wait_timeout
    while time.monotonic() < deadline:
        if not _process_alive(pid):
            print(f"Orbit (pid {pid}) stopped.")
            return 0
        time.sleep(0.1)
    print(f"Orbit (pid {pid}) did not exit within {stop_wait_timeout:.0f}s.")
    return 1


def _process_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


if __name__ == "__main__":  # pragma: no cover - manual invocation helper
    sys.exit(main())
