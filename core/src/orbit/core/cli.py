"""Command-line entry point of the Orbit Core (prompts 01-02 and 02-06).

``orbit start`` delegates to the bootstrap (:class:`orbit.core.app.OrbitApp`)
and ``orbit stop`` signals the running Core (SIGTERM via a pid file). The
``orbit plugins`` group (prompt 02-06) is the **minimal validation CLI** of
the PluginManager facade (arch. 03 §8): it is the facade's first client and
never bypasses it — no administration logic here, only reporting and exit
codes. It is deliberately not the definitive administration surface: the
Core UI and the ``/api/core/plugins/*`` endpoints arrive in phase 04
(prompt 04-04).

v1 execution model (single process, STOR-002, no admin HTTP API yet): each
``orbit plugins`` command boots the Core in-process through the standard
bootstrap of prompt 01-02 (same startup/shutdown sequence, same
configuration, same installation pipeline), waits for the initial plugin
inventory, runs the operation through the ``PluginManager`` and shuts the
Core down. A Core already running on the configured port makes the
in-process startup fail explicitly (GLOB-001): the command reports it and
exits non-zero.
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
from typing import Any

from orbit.core.app import OrbitApp, OrbitStartupError
from orbit.core.defaults import DEFAULT_PLUGINS_STOP_TIMEOUT_SECONDS
from orbit.core.paths import OrbitPathError, OrbitPaths, resolve_orbit_paths
from orbit.core.plugins.registry.registry import PluginNotFoundError

logger = logging.getLogger("orbit.core.cli")

#: Name of the pid file written in the Orbit home by ``orbit start``.
PID_FILE_NAME = "orbit.pid"

#: Extra time granted to ``orbit stop`` beyond the Core stop timeout.
_STOP_GRACE_SECONDS = 5.0

#: Bounded wait for the initial plugin inventory of a booted Core (the
#: inventory runs in the background — GLOB-004 — and the anti-rebond
#: stability window delays the first registrations; arch. 08 §2.1).
_INVENTORY_WAIT_SECONDS = 30.0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point; returns the process exit code."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "start":
        return _cmd_start()
    if args.command == "stop":
        return _cmd_stop()
    if args.command == "plugins":
        return _cmd_plugins(args)
    parser.error(f"unknown command {args.command!r}")  # pragma: no cover - argparse guard
    return 2  # pragma: no cover - unreachable


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="orbit",
        description=(
            "Control the Orbit Core. `plugins` is the minimal validation CLI "
            "of the PluginManager (the administration UI/API arrive in phase 04)."
        ),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("start", help="Start the Orbit core in the foreground.")
    subparsers.add_parser("stop", help="Stop a running Orbit core (SIGTERM).")
    plugins_parser = subparsers.add_parser(
        "plugins",
        help="Plugin administration (validation CLI; delegates to the PluginManager).",
    )
    plugins_subparsers = plugins_parser.add_subparsers(dest="plugins_command", required=True)
    plugins_subparsers.add_parser("list", help="List the registered plugins and their states.")
    activate_parser = plugins_subparsers.add_parser(
        "activate", help="Activate a plugin (PluginManager.activate)."
    )
    activate_parser.add_argument("plugin_id", help="Identifier of the plugin (manifest id).")
    deactivate_parser = plugins_subparsers.add_parser(
        "deactivate", help="Deactivate a plugin (PluginManager.deactivate)."
    )
    deactivate_parser.add_argument("plugin_id", help="Identifier of the plugin (manifest id).")
    diagnostics_parser = plugins_subparsers.add_parser(
        "diagnostics", help="Show the diagnostic snapshot of a plugin."
    )
    diagnostics_parser.add_argument("plugin_id", help="Identifier of the plugin (manifest id).")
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
        code = asyncio.run(_run_core(app))
    except OrbitStartupError as exc:
        logger.error("%s", exc)
        return 1
    except KeyboardInterrupt:  # e.g. second Ctrl-C before handlers were installed
        logger.warning("Interrupted before the shutdown handlers were installed")
        return 1
    finally:
        with contextlib.suppress(OSError):
            pid_file.unlink(missing_ok=True)
    if code == _RESTART_EXIT_CODE:
        _reexec_process()
    return code


#: Internal exit code asking ``_cmd_start`` to replace the process image
#: (prompt 04-11: the settings page restart action). Never returned to a shell.
_RESTART_EXIT_CODE: int = 75


async def _run_core(app: OrbitApp) -> int:
    loop = asyncio.get_running_loop()
    stop_event = asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        _install_signal_handler(loop, sig, stop_event)
    await app.start()
    logger.info("Orbit core is running; send SIGINT/SIGTERM (or `orbit stop`) to shut down")
    stop_task = asyncio.ensure_future(stop_event.wait())
    restart_task = asyncio.ensure_future(app.restart_requested.wait())
    try:
        await asyncio.wait({stop_task, restart_task}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        stop_task.cancel()
        restart_task.cancel()
        await asyncio.gather(stop_task, restart_task, return_exceptions=True)
    restarting = app.restart_requested.is_set()
    logger.info(
        "%s; stopping the Orbit core...",
        "Restart requested" if restarting else "Shutdown requested",
    )
    await app.stop()
    if restarting:
        logger.info("Orbit core stopped; restarting the process")
        return _RESTART_EXIT_CODE
    logger.info("Orbit core stopped")
    return 0


def _reexec_process() -> None:
    """Replace the current process image (prompt 04-11 restart).

    The graceful shutdown already released the HTTP port and the pid file is
    rewritten by the new image (``_cmd_start``). Works both for
    ``python -m orbit.core.cli`` and for the installed ``orbit`` console
    script; no external supervisor is required.
    """
    argv0 = sys.argv[0]
    if argv0.endswith("cli.py"):
        argv = [sys.executable, "-m", "orbit.core.cli", *sys.argv[1:]]
    else:
        argv = [sys.executable, *sys.argv]
    logger.info("Restarting Orbit: exec %s", " ".join(argv[1:]))
    os.execv(sys.executable, argv)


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


# --- orbit plugins (prompt 02-06: validation CLI of the PluginManager) -------


def _cmd_plugins(args: argparse.Namespace) -> int:
    """Boot the Core in-process and run one ``orbit plugins`` command through
    the PluginManager facade (the CLI is the facade's first client: it never
    bypasses it)."""
    logging.basicConfig(
        level=logging.WARNING,
        format="%(asctime)sZ %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )
    try:
        paths = resolve_orbit_paths()
        paths.ensure_directories()
    except OrbitPathError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    app = OrbitApp(paths)
    try:
        return asyncio.run(_run_plugins_command(app, args))
    except OrbitStartupError as exc:
        print(f"Error: the Orbit core could not start: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:  # pragma: no cover - interactive use
        print("Interrupted.", file=sys.stderr)
        return 1


async def _run_plugins_command(app: OrbitApp, args: argparse.Namespace) -> int:
    """Run one plugins command against a booted Core, then shut it down.

    Kept app-bound (instead of hiding the boot inside each handler) so the
    E2E tests can drive the exact same command path on an already-started
    Core.
    """
    await app.start()
    try:
        # The initial inventory runs in the background (GLOB-004): wait for
        # it (bounded) so `list` reflects the plugins present at start.
        await app.installation_watcher.wait_for_inventory(timeout=_INVENTORY_WAIT_SECONDS)
        manager = app.plugin_manager
        if args.plugins_command == "list":
            return _print_plugin_list(manager.list_plugins())
        if args.plugins_command == "activate":
            result = await manager.activate(args.plugin_id)
            return _print_result(result)
        if args.plugins_command == "deactivate":
            result = await manager.deactivate(args.plugin_id)
            return _print_result(result)
        if args.plugins_command == "diagnostics":
            return _print_diagnostics(manager, args.plugin_id)
        print(f"Error: unknown plugins command {args.plugins_command!r}", file=sys.stderr)
        return 2  # pragma: no cover - argparse guard
    finally:
        await app.stop()


def _print_plugin_list(summaries: Sequence[Any]) -> int:
    """Text listing of the registered plugins (readable, minimal)."""
    if not summaries:
        print("No plugin registered.")
        return 0
    print(f"{'ID':<24} {'STATE':<20} {'VERSION':<10} NAME")
    for summary in summaries:
        print(
            f"{summary.plugin_id:<24} {summary.state.value:<20} "
            f"{summary.version or '-':<10} {summary.name or '-'}"
        )
        if summary.cause:
            print(f"{'':<24} cause: {summary.cause}")
    return 0


def _print_result(result: Any) -> int:
    """Report a PluginManager Result; the exit code follows ``ok``."""
    print(f"{result.plugin_id}: {result.message}")
    if not result.ok:
        print(f"outcome: {result.code.value}", file=sys.stderr)
        return 1
    return 0


def _print_diagnostics(manager: Any, plugin_id: str) -> int:
    """Print the diagnostic snapshot of one plugin; exit 1 when unknown."""
    try:
        snapshot = manager.diagnostics(plugin_id)
    except PluginNotFoundError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(f"plugin: {snapshot.plugin_id}")
    print(f"state: {snapshot.state.value}")
    print(f"transition in progress: {'yes' if snapshot.transition_in_progress else 'no'}")
    last = snapshot.last_transition
    print(
        f"last transition: {last.state.value} at {last.at or '-'} ({'ok' if last.ok else 'failed'})"
    )
    if snapshot.error_cause is not None:
        print(f"last error cause: {snapshot.error_cause.message}")
    if snapshot.active_registrations:
        print("active registrations:")
        for key in snapshot.active_registrations:
            print(f"  - {key}")
    if snapshot.load_warnings:
        print("load warnings (import side effects):")
        for warning in snapshot.load_warnings:
            print(f"  - {warning}")
    if snapshot.partial_unload:
        print(f"partial unload: {snapshot.partial_unload_message}")
    if snapshot.recent_events:
        print("recent events:")
        for event in snapshot.recent_events:
            print(f"  - {event.timestamp} {event.type}")
    return 0


if __name__ == "__main__":  # pragma: no cover - manual invocation helper
    sys.exit(main())
