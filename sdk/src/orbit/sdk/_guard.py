"""Encadrement of the SDK blocking operations (SDK-003, GLOB-003, DEC-P02).

Every potentially blocking SDK call is guarded:

- **async variant** — the host call runs in the SDK worker executor and is
  awaited under ``asyncio.wait_for``: on timeout the awaiting is cancelled
  and :class:`~orbit.sdk.errors.OperationTimeout` is raised;
- **sync variant** — the host call runs in the same worker executor and the
  calling thread waits at most ``timeout`` on the future: on timeout,
  :class:`~orbit.sdk.errors.OperationTimeout` is raised. The worker thread
  keeps running in the background: the in-process runtime cannot interrupt
  a blocked thread (documented limit, arch. 09 §2.2 — detection a
  posteriori).

A shared, explicitly bounded executor is used (DEC-P02: sync work runs off
the loop, never on it).
"""

from __future__ import annotations

import asyncio
import functools
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError

from orbit.sdk.errors import OperationTimeout

__all__ = [
    "DEFAULT_OPERATION_TIMEOUT_SECONDS",
    "SDK_EXECUTOR_MAX_WORKERS",
    "on_event_loop",
    "run_guarded_async",
    "run_guarded_sync",
]

#: Default timeout of a guarded SDK operation (arch. 06 §4 spirit: bounded).
DEFAULT_OPERATION_TIMEOUT_SECONDS: float = 10.0

#: Bounded shared executor of the SDK guards (DEC-P02: off-loop sync work).
SDK_EXECUTOR_MAX_WORKERS: int = 8

_executor = ThreadPoolExecutor(
    max_workers=SDK_EXECUTOR_MAX_WORKERS, thread_name_prefix="orbit-sdk-guard"
)

def _validate_timeout(timeout: float) -> float:
    if timeout <= 0:
        msg = f"The operation timeout must be > 0, got {timeout}"
        raise ValueError(msg)
    return timeout


def on_event_loop() -> bool:
    """Whether the calling thread is currently running an event loop.

    Used by the sync SDK variants to detect a blocking call made **on the
    loop** (a DEC-P02 violation by the caller): the call is then offloaded
    to the SDK executor with a bounded wait instead of blocking the loop
    unboundedly (detection + encadrement, prompt 03-01 §8).
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def run_guarded_sync[T](
    operation: Callable[[], T], *, what: str, timeout: float
) -> T:
    """Run ``operation`` off the calling thread with a bounded wait.

    Raises:
        OperationTimeout: ``timeout`` elapsed before completion.
    """
    _validate_timeout(timeout)
    future: Future[T] = _executor.submit(operation)
    try:
        return future.result(timeout=timeout)
    except FutureTimeoutError as error:
        future.cancel()
        msg = f"The SDK operation {what!r} timed out after {timeout}s (GLOB-003)"
        raise OperationTimeout(msg) from error


async def run_guarded_async[T](
    operation: Callable[[], T], *, what: str, timeout: float
) -> T:
    """Run ``operation`` off the loop and await it under ``timeout``.

    Raises:
        OperationTimeout: ``timeout`` elapsed; the pending await is
            cancelled (the worker thread itself cannot be interrupted).
    """
    _validate_timeout(timeout)
    # Keep the concurrent future instead of awaiting the asyncio wrapper
    # returned by ``run_in_executor``. Apart from making cancellation
    # explicit, this avoids depending on the event-loop wake-up callback for
    # the timeout race: a completed worker future is observable directly and
    # can be polled without ever blocking the loop.
    loop = asyncio.get_running_loop()
    pending = _executor.submit(functools.partial(operation))
    deadline = loop.time() + timeout
    try:
        while not pending.done():
            remaining = deadline - loop.time()
            if remaining <= 0:
                pending.cancel()
                msg = f"The SDK operation {what!r} timed out after {timeout}s (GLOB-003)"
                raise OperationTimeout(msg)
            # Yield to both the worker and other loop tasks. A short bounded
            # sleep prevents a fast operation from spinning the loop while
            # preserving the configured timeout for slow operations.
            await asyncio.sleep(min(0.001, remaining))
        return pending.result()
    except asyncio.CancelledError:
        pending.cancel()
        raise
    except TimeoutError as error:  # defensive: operation code may raise it
        msg = f"The SDK operation {what!r} timed out after {timeout}s (GLOB-003)"
        raise OperationTimeout(msg) from error
