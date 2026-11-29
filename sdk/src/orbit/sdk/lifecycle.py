"""``ctx.lifecycle`` — inventoried task/thread helpers and health reporting
(arch. 07 §4, PLUGIN-CLS-004).

Everything a plugin starts through this service is **inventoried** per
activation: the Core can cancel it at the Stop (forced stop included) and
the future HealthMonitor (phase 10, prompt 10-01) can consume the
inventory without refoundation — the structures below are already a plain,
inspectable snapshot (``inventory_snapshot``).

Threads are not interruptible in Python: ``spawn_thread`` hands the target
a :class:`ThreadHandle` exposing a ``stop_event`` the thread must honour;
the Stop signals it and joins briefly (PLUGIN-CLS-004: threads are started
in ``on_start`` and stopped in ``on_stop`` — the SDK teardown is the
backstop, not the primary mechanism).
"""

from __future__ import annotations

import asyncio
import inspect
import threading
from contextlib import suppress
from typing import TYPE_CHECKING, Any

from orbit.sdk.contracts import HealthReport, StateChange, StateChangeCallback, Unsubscribe
from orbit.sdk.errors import CapabilityUnavailable

if TYPE_CHECKING:
    from collections.abc import Coroutine, Mapping

    from orbit.sdk._host import LifecycleProvider
    from orbit.sdk._state import ContextState

__all__ = ["LifecycleAccess", "TaskInventory", "ThreadHandle"]

#: Bounded join applied to an inventoried thread at the Stop teardown.
THREAD_JOIN_TIMEOUT_SECONDS: float = 0.5

#: Bounded wait applied to cancelled tasks at the Stop teardown.
TASK_CANCEL_WAIT_SECONDS: float = 0.5


class ThreadHandle:
    """Handle of one inventoried thread (arch. 07 §4).

    Attributes:
        name: SDK-enforced thread name (``plugin.<id>.<name>``).
        stop_event: Event signalled by the Stop teardown — the thread
            target is expected to poll it (PLUGIN-CLS-004).
        thread: The underlying (started) thread, for inspection only.
    """

    __slots__ = ("name", "stop_event", "thread")

    def __init__(self, name: str, stop_event: threading.Event, thread: threading.Thread) -> None:
        self.name = name
        self.stop_event = stop_event
        self.thread = thread


class TaskInventory:
    """The per-activation inventory of started tasks/threads (PLUGIN-CLS-004,
    designed for the future HealthMonitor: a plain, serialisable snapshot)."""

    __slots__ = ("_health", "_lock", "_tasks", "_threads")

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tasks: dict[str, asyncio.Future[Any]] = {}
        self._threads: dict[str, threading.Thread] = {}
        self._health: HealthSnapshot | None = None

    def register_task(self, name: str, task: asyncio.Future[Any]) -> None:
        with self._lock:
            self._tasks[name] = task

    def forget_task(self, name: str) -> None:
        with self._lock:
            self._tasks.pop(name, None)

    def register_thread(self, name: str, thread: threading.Thread) -> None:
        with self._lock:
            self._threads[name] = thread

    def set_health(self, report: Mapping[str, Any]) -> None:
        with self._lock:
            self._health = HealthSnapshot(
                status=str(report["status"]),
                message=str(report.get("message", "")),
                details=dict(report.get("details", {})),
            )

    def snapshot(self) -> dict[str, Any]:
        """Plain snapshot of the inventory (HealthMonitor-ready, 10-01)."""
        with self._lock:
            health = self._health
            return {
                "tasks": {
                    name: {
                        "done": bool(task.done()),
                        "cancelled": bool(task.cancelled()),
                        "cancel_on_stop": getattr(task, "_orbit_cancel_on_stop", True),
                    }
                    for name, task in self._tasks.items()
                },
                "threads": {
                    name: {"alive": bool(thread.is_alive())}
                    for name, thread in self._threads.items()
                },
                "health": (
                    {
                        "status": health.status,
                        "message": health.message,
                        "details": dict(health.details),
                    }
                    if health is not None
                    else None
                ),
            }


class HealthSnapshot:
    """Plain storage of the last voluntary health report (10-01-ready)."""

    __slots__ = ("details", "message", "status")

    def __init__(self, status: str, message: str, details: dict[str, Any]) -> None:
        self.status = status
        self.message = message
        self.details = details

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"HealthSnapshot(status={self.status!r}, message={self.message!r})"


class LifecycleAccess:
    """The ``ctx.lifecycle`` service (arch. 07 §4)."""

    __slots__ = ("_inventory", "_provider", "_state", "_subscriptions")

    def __init__(self, state: ContextState, provider: LifecycleProvider | None) -> None:
        self._state = state
        self._provider = provider
        self._inventory = TaskInventory()
        self._subscriptions: list[Unsubscribe] = []

    def _require_provider(self) -> LifecycleProvider:
        self._state.require_alive()
        if self._provider is None:
            msg = "The lifecycle service is not wired in this deployment"
            raise CapabilityUnavailable(msg)
        return self._provider

    # ------------------------------------------------------------ tasks ---

    def create_task(
        self,
        coro: Coroutine[Any, Any, Any],
        *,
        name: str,
        cancel_on_stop: bool = True,
    ) -> asyncio.Future[Any]:
        """Schedule ``coro`` on the running loop, inventoried under ``name``.

        Args:
            coro: The coroutine to run (started immediately).
            name: Inventory name (thread/task label ``plugin.<id>.<name>``);
                must be unique per activation.
            cancel_on_stop: Cancel the task at the Stop teardown (default;
                set ``False`` only for tasks whose result outlives the
                activation — they are still inventoried).

        Returns:
            The running task (an ``asyncio.Future`` from the plugin's
            perspective — never serialise it, SDK-002).

        Raises:
            ValueError: Duplicate inventory name.
            PluginUnloadedError: Context invalidated (SDK-002).
        """
        self._state.require_alive()  # even without a provider, inventory is SDK-side
        plugin_id = self._state.identity.plugin_id
        full_name = f"plugin.{plugin_id}.{name}"
        if name in self._inventory._tasks:
            msg = f"Task name {name!r} is already inventoried for this activation"
            raise ValueError(msg)
        task = asyncio.create_task(coro, name=full_name)
        setattr(task, "_orbit_cancel_on_stop", cancel_on_stop)  # noqa: B010
        self._inventory.register_task(name, task)

        def _forget(done: asyncio.Future[Any]) -> None:
            self._inventory.forget_task(name)

        task.add_done_callback(_forget)
        return task

    def spawn_thread(self, target: Any, *, name: str) -> ThreadHandle:
        """Start and inventory a thread (arch. 07 §4, PLUGIN-CLS-004).

        The ``target`` is called with the :class:`ThreadHandle` when it
        accepts one positional argument (so it can poll
        ``handle.stop_event``), or without arguments otherwise. The Stop
        teardown signals ``stop_event`` and joins the thread briefly — a
        thread ignoring the event is abandoned and reported in the
        inventory (a hung thread cannot be killed in Python).

        Raises:
            ValueError: Duplicate inventory name.
            PluginUnloadedError: Context invalidated (SDK-002).
            RuntimeError: The thread could not be started.
        """
        self._state.require_alive()
        plugin_id = self._state.identity.plugin_id
        full_name = f"plugin.{plugin_id}.{name}"
        if name in self._inventory._threads:
            msg = f"Thread name {name!r} is already inventoried for this activation"
            raise ValueError(msg)
        stop_event = threading.Event()
        takes_handle = _accepts_one_argument(target)

        def _runner() -> None:
            if takes_handle:
                created = cell["handle"]
                assert created is not None
                target(created)
            else:
                target()

        thread = threading.Thread(target=_runner, name=full_name, daemon=True)
        handle: ThreadHandle | None = ThreadHandle(
            name=full_name, stop_event=stop_event, thread=thread
        )
        cell = {"handle": handle}
        setattr(thread, "_orbit_stop_event", stop_event)  # noqa: B010
        thread.start()
        self._inventory.register_thread(name, thread)
        created_handle = cell["handle"]
        assert created_handle is not None
        return created_handle

    # ------------------------------------------------- state & health ---

    def on_state_change(self, callback: StateChangeCallback) -> Unsubscribe:
        """Subscribe ``callback`` to the plugin's own state changes
        (LC-004). Sync and async callbacks accepted; returns an idempotent
        unsubscription.

        Raises:
            CapabilityUnavailable: Provider not wired.
            PluginUnloadedError: Context invalidated (SDK-002).
        """
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        state = self._state

        def dispatcher(change: StateChange) -> None:
            if state.invalidated:
                return  # SDK-002: no ghost delivery after Destroy
            result = callback(change)
            if asyncio.iscoroutine(result):
                asyncio.get_running_loop().create_task(result)

        unsubscribe = provider.subscribe_state(plugin_id, dispatcher)
        self._subscriptions.append(unsubscribe)
        return unsubscribe

    def set_health(
        self,
        report: HealthReport | str,
        *,
        message: str = "",
        details: Mapping[str, Any] | None = None,
    ) -> None:
        """Publish a voluntary health report (degradation volontaire,
        arch. 07 §4). Accepts a validated :class:`HealthReport`, or the
        convenient status-string form with keyword details.

        The report is kept in the activation inventory — the HealthMonitor
        (phase 10) will consume it without refoundation.

        Raises:
            ValueError: Unknown status or mixed report/string arguments.
            PluginUnloadedError: Context invalidated (SDK-002).
        """
        self._state.require_alive()
        if isinstance(report, HealthReport):
            if message or details is not None:
                raise ValueError("message/details must be omitted when passing HealthReport")
        else:
            report = HealthReport(status=report, message=message, details=details or {})
        self._inventory.set_health(
            {"status": report.status, "message": report.message, "details": report.details}
        )

    def inventory_snapshot(self) -> dict[str, Any]:
        """Plain snapshot of the activation inventory (diagnostics, 10-01)."""
        return self._inventory.snapshot()

    # ------------------------------------------------------- internals ---

    def _shutdown_inventory(self) -> None:
        """Stop teardown (Core-side, idempotent): cancel the
        ``cancel_on_stop`` tasks, signal the threads and join them briefly,
        withdraw the state-change subscriptions."""
        for _name, task in list(self._inventory._tasks.items()):
            if getattr(task, "_orbit_cancel_on_stop", True) and not task.done():
                task.cancel()
        for thread in list(self._inventory._threads.values()):
            handle_event = getattr(thread, "_orbit_stop_event", None)
            if handle_event is not None:
                handle_event.set()
        for thread in list(self._inventory._threads.values()):
            if thread.is_alive():
                thread.join(THREAD_JOIN_TIMEOUT_SECONDS)
        for unsubscribe in list(self._subscriptions):
            with suppress(Exception):
                unsubscribe()
        self._subscriptions.clear()


def _accepts_one_argument(target: Any) -> bool:
    """Whether ``target`` should receive the :class:`ThreadHandle`."""
    try:
        signature = inspect.signature(target)
    except (TypeError, ValueError):  # pragma: no cover - builtins without signature
        return False
    positional = [
        parameter
        for parameter in signature.parameters.values()
        if parameter.kind
        in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    has_var_positional = any(
        parameter.kind is inspect.Parameter.VAR_POSITIONAL
        for parameter in signature.parameters.values()
    )
    return len(positional) >= 1 or has_var_positional
