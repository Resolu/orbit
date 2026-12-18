"""Generic reversible-registration mechanism (prompt 02-04 task 5, LC-006).

Every inscription performed by a plugin while it is active — a route, a tool,
a view, a capability, an event subscription — is recorded in the
**activation ledger** of that activation together with its **undo callback**.
The ledger is deliberately *generic*: a registration is only a key and an
undo callable, with no capability-specific shape (ARCH-005 — a new kind of
registry in a later phase must not require a change here). The registries of
the later phases (views 03-02, tools 06-01, routes 07-01, capabilities
05-01) will hand their registrations and their undo callables to this
mechanism through the plugin context / the LifecycleManager.

Ownership rules (arch. 06 §6):

- the ledger is **Core-owned**: only the LifecycleManager closes a ledger and
  runs the undo callbacks — a failing plugin is never asked to clean up;
- the undos run in **reverse registration order** (LIFO) so nested
  registrations unwind correctly;
- an undo that raises is isolated and journalised: the compensation always
  runs to the end (LC-003 — no half-compensated state);
- a closed ledger (all undos run, or the activation is being compensated)
  refuses further registrations — a late registration from a hook whose
  timeout already fired fails cleanly instead of leaking (prompt 02-04 §12).
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass

__all__ = [
    "ActivationLedger",
    "ActivationLedgerError",
    "DuplicateRegistrationError",
    "LedgerClosedError",
    "PluginRegistration",
    "UndoCallback",
]

logger = logging.getLogger("orbit.core.plugins.lifecycle")

#: An undo callback: Core-side code that withdraws one registration.
UndoCallback = Callable[[], None]


class ActivationLedgerError(RuntimeError):
    """Base class of the activation-ledger errors."""


class DuplicateRegistrationError(ActivationLedgerError):
    """The same registration key is registered twice in one activation."""


class LedgerClosedError(ActivationLedgerError):
    """A registration was attempted after the ledger was closed (undo done
    or compensation started) — late registrations fail cleanly."""


@dataclass(frozen=True)
class PluginRegistration:
    """One reversible registration of an activation.

    Attributes:
        key: Generic registration key (capability name, route, tool id...).
            Opaque to the lifecycle layer — no capability-specific shape
            (ARCH-005).
        undo: Core-side callback withdrawing the registration.
    """

    key: str
    undo: UndoCallback


class ActivationLedger:
    """The reversible registrations of one plugin activation.

    Thread-safe: a hook may run on a worker thread (sync hooks run off the
    loop via ``asyncio.to_thread``) while the LifecycleManager compensates.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: dict[str, PluginRegistration] = {}
        self._closed = False

    def register(self, key: str, undo: UndoCallback) -> PluginRegistration:
        """Record one registration with its undo callback.

        Args:
            key: Generic registration key; duplicates are refused (the
                double-registration error of the Initialize step, arch. 06
                §3.1).
            undo: The callback the Core will run to withdraw the
                registration — never a plugin hook (arch. 06 §6).

        Returns:
            The immutable registration record.

        Raises:
            LedgerClosedError: The ledger is closed (undone or under
                compensation) — late registrations fail cleanly.
            DuplicateRegistrationError: ``key`` is already registered.
        """
        if not isinstance(key, str) or not key.strip():
            msg = "A registration key must be a non-empty, non-blank string"
            raise ActivationLedgerError(msg)
        if not callable(undo):
            msg = f"The undo of registration {key!r} must be callable"
            raise ActivationLedgerError(msg)
        with self._lock:
            if self._closed:
                msg = (
                    f"Registration {key!r} refused: the activation ledger is "
                    "closed (registrations undone or compensation in progress)"
                )
                raise LedgerClosedError(msg)
            if key in self._entries:
                msg = (
                    f"Registration {key!r} is already registered in this "
                    "activation (double enregistrement, arch. 06 §3.1)"
                )
                raise DuplicateRegistrationError(msg)
            registration = PluginRegistration(key=key, undo=undo)
            self._entries[key] = registration
            return registration

    def keys(self) -> tuple[str, ...]:
        """Currently visible registration keys, in registration order."""
        with self._lock:
            return tuple(self._entries)

    def registrations(self) -> tuple[PluginRegistration, ...]:
        """Currently visible registrations, in registration order."""
        with self._lock:
            return tuple(self._entries.values())

    @property
    def closed(self) -> bool:
        """Whether the ledger is closed (no further registration accepted)."""
        with self._lock:
            return self._closed

    def undo_all(self) -> tuple[str, ...]:
        """Close the ledger and run every undo callback in reverse order.

        Core-only compensation entry point (arch. 06 §6): a failing plugin is
        never asked to clean up — the undos are the callbacks the Core
        collected at registration time. An undo that raises is isolated and
        journalised; the remaining undos still run (LC-003: the compensation
        always completes).

        Returns:
            The keys whose undo ran without raising, in execution order
            (reverse of the registration order).
        """
        with self._lock:
            self._closed = True
            ordered = list(self._entries.values())
            self._entries.clear()
        undone: list[str] = []
        for registration in reversed(ordered):
            try:
                registration.undo()
            except Exception:
                logger.exception(
                    "Undo of registration %r failed during the Core compensation "
                    "(arch. 06 §6): the remaining undos still run",
                    registration.key,
                )
                continue
            undone.append(registration.key)
        return tuple(undone)
