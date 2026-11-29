"""Hot-change detection for configuration files (prompt 01-04, arch. 15 §2.3).

**Choice of mechanism — polling (documented).** The prompt allows a lightweight
polling loop or a file watcher "depending on availability". v1 uses a pure
asyncio polling loop on the single Core loop (DEC-P02):

- no third-party dependency (``watchfiles`` stays available for the plugins
  directory watcher of phase 02, where change volume justifies it);
- fully testable without real filesystem events and portable (mtime/size
  probing works identically on POSIX and Windows).

Robustness (prompt §12): editors write files in several steps, so a naive
"mtime changed → reload" would revalidate a half-written file and produce
spurious CFG-002 errors. The watcher therefore applies an **anti-rebounce**
stability window: a change is only fired once the file signature (mtime
nanoseconds + size) has stayed identical for ``debounce_seconds``, so the
callback always sees a complete file. Deletion (or re-creation) of the file
is treated as a change too; the consumer decides what it means.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable
from pathlib import Path

logger = logging.getLogger("orbit.core.config.watch")

#: Default delay between two probes of the file signature.
DEFAULT_POLL_INTERVAL_SECONDS: float = 0.5

#: Default stability window before a change is fired (anti-rebounce).
DEFAULT_DEBOUNCE_SECONDS: float = 0.25

FileSignature = tuple[int, int] | None  # (mtime_ns, size), or None when absent


class ConfigFileWatcher:
    """Polls a file and fires a callback once a change has stabilised.

    The callback runs on the loop that started the watcher (single Core loop,
    DEC-P02); it must be fast and non-blocking — the ConfigurationManager
    performs the revalidation itself in the callback.
    """

    def __init__(
        self,
        path: Path,
        on_change: Callable[[], None],
        *,
        poll_interval_seconds: float = DEFAULT_POLL_INTERVAL_SECONDS,
        debounce_seconds: float = DEFAULT_DEBOUNCE_SECONDS,
    ) -> None:
        if poll_interval_seconds <= 0:
            msg = "poll_interval_seconds must be > 0"
            raise ValueError(msg)
        if debounce_seconds < 0:
            msg = "debounce_seconds must be >= 0"
            raise ValueError(msg)
        self._path = path
        self._on_change = on_change
        self._poll_interval = poll_interval_seconds
        self._debounce = debounce_seconds
        self._task: asyncio.Task[None] | None = None
        self._last_signature: FileSignature | None = None

    @property
    def path(self) -> Path:
        return self._path

    async def start(self) -> None:
        """Start polling from the current file state (no spurious fire)."""
        if self._task is not None:
            return
        self._last_signature = self._signature()
        self._task = asyncio.create_task(
            self._poll_loop(), name=f"orbit-config-watch-{self._path.name}"
        )
        logger.debug(
            "Watching %s (poll=%.3fs, debounce=%.3fs)",
            self._path,
            self._poll_interval,
            self._debounce,
        )

    async def stop(self) -> None:
        """Stop polling; cancel and reap the polling task."""
        task, self._task = self._task, None
        if task is None:
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def _signature(self) -> FileSignature:
        """Return the current file signature, or ``None`` if the file is absent."""
        try:
            stat = self._path.stat()
        except OSError:
            return None
        return (stat.st_mtime_ns, stat.st_size)

    async def _poll_loop(self) -> None:
        # `has_pending` is a separate flag on purpose: `None` is a legitimate
        # file signature (file absent), not the absence of a pending change.
        has_pending = False
        pending_signature: FileSignature = None
        pending_since = 0.0
        while True:
            await asyncio.sleep(self._poll_interval)
            loop_time = asyncio.get_running_loop().time()
            signature = self._signature()
            if signature != self._last_signature:
                if not has_pending or signature != pending_signature:
                    # New or still-moving change: restart the debounce window.
                    has_pending = True
                    pending_signature = signature
                    pending_since = loop_time
                self._last_signature = signature
            if (
                has_pending
                and signature == pending_signature
                and loop_time - pending_since >= self._debounce
            ):
                has_pending = False
                logger.debug("Config file change stabilised: %s", self._path)
                self._on_change()
