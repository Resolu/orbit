"""Capability invocation pipeline — the CORE-006 sequence of the proxies
(prompt 05-02 task 3, arch. 03 §4, arch. 11 §5).

Every invocation of a capability — ``ctx.capabilities.invoke`` — crosses,
in this order:

1. **identification** — the principal is the Core-verified identity injected
   by the SDK proxy (PERM-004, DEC-P08): no caller-supplied field ever
   contributes to it, so a payload carrying a forged identity claim cannot
   change who is evaluated or audited;
2. **authorization** — :meth:`PermissionManager.check` re-evaluated at every
   invocation, without cache (PERM-003, CAP-005, DEC-V12); a refusal is
   audited by the manager itself and raises the canonical
   ``PermissionDenied``;
3. **liveness** — the CapabilityRegistry is consulted: an absent capability
   is ``CapabilityNotFound`` (provider stopped or never exposed), a present
   but paused/stopping one is ``CapabilityUnavailable`` (arch. 11 §6);
4. **encadrement** — the frequency quota of the (consumer, capability) pair,
   the payload size quota of the kind and the payload validation against the
   declared input schema (rejected **before** the handler), then the handler
   execution under timeout; the result is validated against the declared
   output schema (arch. 11 §5: the two sides) and must be JSON-ready;
5. **audit** — the append-only AuditLog records every decision (the manager)
   and every quota refusal (here); handler failures are journalised Core-side
   and leave as canonical SDK errors, never raw exceptions (GLOB-003).

The sequence is **identical for in-process and subprocess** activations
(arch. 03 §4): a subprocess plugin reaches this pipeline through the
``sdk/capabilities.invoke`` IPC method answered by the same provider, so an
IPC-proxied call can never short-circuit the check.

Error ordering matters and is deliberate (arch. 12 §6, arch. 11 §5): a
missing or revoked grant is ``PermissionDenied`` even if the provider is
also stopped — the authorization decision does not leak the liveness of the
capability — while a valid grant on a stopped provider is
``CapabilityNotFound`` (the grant is kept but without effect, arch. 12 §6).
"""

from __future__ import annotations

import asyncio
import functools
import json
import logging
import uuid
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import dataclass
from typing import Any

from jsonschema import Draft202012Validator

from orbit.core.permissions.audit import AuditAction, AuditLog
from orbit.core.permissions.capabilities import (
    CapabilityNotFoundError,
    CapabilityRegistry,
    CapabilityUnavailableError,
)
from orbit.core.permissions.manager import PermissionManager
from orbit.core.permissions.quotas import (
    PayloadTooLargeError,
    QuotaEnforcer,
    QuotaOptions,
    QuotaRateExceededError,
)
from orbit.core.permissions.refs import CapabilityRef, CapabilityRefError, parse_capability_ref
from orbit.sdk.errors import (
    CapabilityNotFound,
    CapabilityUnavailable,
    OperationTimeout,
    PermissionDenied,
    QuotaExceeded,
    SdkError,
    ValidationFailed,
)

__all__ = ["CapabilityInvocationPipeline", "InvocationOptions"]

logger = logging.getLogger("orbit.core.permissions.invocation")

#: Handler of one exposed capability (sync or async) — the provider's
#: runtime map, kept out of the declarative CapabilityRegistry (CORE-003).
Handler = Any

#: Single-thread executor for the handler runs of an **on-loop** sync caller
#: (a bounded DEC-P02 violation): the handler cannot be marshalled onto the
#: loop the caller is blocking, so it runs here — sync directly, async in a
#: private loop — under the configured timeout.
_HANDLER_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="orbit-capability")


@dataclass(frozen=True, slots=True)
class _HandlerFailure(Exception):
    """Internal carrier of a handler failure of the off-loop regime."""

    timeout: bool
    cause_type: str | None


@dataclass(frozen=True, slots=True)
class InvocationOptions:
    """The configurable encadrement of one invocation.

    Attributes:
        handler_timeout_seconds: Maximum wall-clock time of the handler
            execution (arch. 16 §5: every bounded operation has an explicit
            consequence — here the canonical ``OperationTimeout``).
        quota_options: The frequency/payload quota values (arch. 12 §8).
    """

    handler_timeout_seconds: float = 10.0
    quota_options: QuotaOptions | None = None


class CapabilityInvocationPipeline:
    """The CORE-006 sequence executed Core-side for every invocation.

    The pipeline is called from a **worker thread** (the SDK guard executor
    in-process, the IPC serve thread in subprocess) — or, for a sync SDK
    call made on the loop (a DEC-P02 violation by the caller, bounded), from
    the loop thread itself. The evaluation (authorization, liveness, quotas,
    validation) is **thread-agnostic**: it runs in the calling thread, on
    the single Core-database connection (opened for cross-thread use,
    serialized by SQLite — see ``CoreDatabase._connect``). The handler
    execution follows DEC-P02:

    - from a worker thread, the handler is marshalled onto the Core loop
      (async handlers directly, sync ones via ``asyncio.to_thread``) under
      the configured timeout;
    - from the loop thread itself (where marshalling would block the very
      loop the caller is already blocking), the handler runs in a dedicated
      executor thread — sync handlers directly, async ones in a private
      loop — under the same timeout: bounded, and never deadlocking.
    """

    def __init__(
        self,
        *,
        capability_registry: CapabilityRegistry,
        permission_manager: PermissionManager,
        audit_log: AuditLog,
        quota_enforcer: QuotaEnforcer,
        handler_for: Any,
        host_loop: asyncio.AbstractEventLoop,
        options: InvocationOptions | None = None,
        activity_observer: Callable[[str], None] | None = None,
        failure_observer: Callable[..., None] | None = None,
    ) -> None:
        self._capability_registry = capability_registry
        self._permission_manager = permission_manager
        self._audit_log = audit_log
        self._quota = quota_enforcer
        self._handler_for = handler_for
        self._host_loop = host_loop
        self._options = options if options is not None else InvocationOptions()
        # Prompt 10-01: optional HealthMonitor hooks. They observe only the
        # handler execution (never an authorization or quota refusal) and
        # never change the canonical error the caller receives (GLOB-003).
        self._activity_observer = activity_observer
        self._failure_observer = failure_observer

    # ------------------------------------------------------------- entry ---

    def invoke(
        self,
        *,
        consumer: str,
        ref: str,
        payload: Mapping[str, Any],
        timeout: float | None = None,
        invocation_id: str | None = None,
        handler_error: type[SdkError] = SdkError,
    ) -> Any:
        """Run the full CORE-006 sequence for one invocation.

        The evaluation runs in the calling thread (thread-agnostic); the
        handler runs on the Core loop from a worker thread, or in a bounded
        executor thread when the caller is the Core loop itself.

        Args:
            consumer: The **verified** principal (``plugin:<id>``, injected
                by the proxy — never a caller-supplied value).
            ref: The canonical capability reference addressed by the
                consumer (a contract-level resolution arrives with the
                multi-provider design, DEC-V30).
            payload: The invocation payload (must be JSON-ready).
            timeout: Optional per-invocation wall-clock bound of the handler
                (prompt 06-01: a tool's ``timeout_default`` or the explicit
                call bound); ``None`` keeps the configured default.
            invocation_id: Optional correlation id (prompt 06-01: the
                ToolManager journals the same id as the invocation audit
                entry); a fresh one is generated otherwise.
            handler_error: The canonical SDK error raised when the handler
                fails (``SdkError`` for capabilities, ``ToolError`` for
                tools — arch. 14 §8).

        Returns:
            The handler result, validated against the declared output schema.

        Raises:
            PermissionDenied: No active grant and no policy exception
                (PERM-001) — audited by the PermissionManager.
            CapabilityNotFound: The capability is absent from the active
                inventory (never exposed, withdrawn, provider stopped).
            CapabilityUnavailable: The provider is paused/stopping.
            QuotaExceeded: Frequency or payload-size quota exceeded —
                audited, and never penalising another consumer.
            ValidationFailed: The payload violates the declared input schema
                or is not JSON-ready (rejected **before** the handler).
            OperationTimeout: The handler exceeded the configured timeout.
            SdkError: Any other Core-internal failure, converted (never a
                raw exception, GLOB-003).
        """
        invocation_id = invocation_id or uuid.uuid4().hex
        try:
            parsed = parse_capability_ref(ref)
        except CapabilityRefError as error:
            raise CapabilityNotFound(f"Unknown capability reference {ref!r}") from error
        # 1. identification — the principal above is the Core-verified one;
        #    nothing in ``payload`` contributes to the identity (PERM-004).
        # 2. authorization — re-evaluated at every invocation, no cache.
        decision = self._permission_manager.check(consumer, parsed, invocation_id=invocation_id)
        if not decision.allowed:
            raise PermissionDenied(
                f"Access to {parsed} is denied for {consumer} "
                f"({decision.cause.value}): request access or ask the user for a grant"
            )
        # 3. liveness (arch. 11 §6) — after the authorization decision so a
        #    refusal never leaks the provider state.
        record = self._ensure_invokable(parsed)
        handler = self._handler_for(parsed)
        if handler is None:
            raise CapabilityNotFound(f"Capability {parsed} has no runtime handler (withdrawn)")
        # 4. encadrement — quotas, payload validation, timeout.
        self._check_rate_quota(consumer, parsed, invocation_id)
        self._check_payload(consumer, parsed, payload, record.input_schema, invocation_id)
        self._observe_activity(consumer)
        try:
            result = self._execute_handler(handler, dict(payload), parsed, timeout, handler_error)
        except OperationTimeout:
            self._observe_failure(consumer, timeout=True)
            raise
        except SdkError:
            self._observe_failure(consumer, timeout=False)
            raise
        self._validate_output(record.ref, record.output_schema, result)
        return result

    def _observe_activity(self, consumer: str) -> None:
        """Signal a handler execution as SDK activity (implicit heartbeat)."""
        observer = self._activity_observer
        if observer is None:
            return
        try:
            observer(consumer)
        except Exception:  # pragma: no cover - observation is best-effort
            logger.debug("Activity observer failed for %r", consumer, exc_info=True)

    def _observe_failure(self, consumer: str, *, timeout: bool) -> None:
        """Signal a handler failure to the HealthMonitor (never re-raised)."""
        observer = self._failure_observer
        if observer is None:
            return
        try:
            observer(consumer, timeout=timeout, cause_type=None if timeout else "handler")
        except Exception:  # pragma: no cover - observation is best-effort
            logger.debug("Failure observer failed for %r", consumer, exc_info=True)

    # ---------------------------------------------------------- internals ---

    def _ensure_invokable(self, ref: CapabilityRef) -> Any:
        try:
            return self._capability_registry.ensure_invokable(ref)
        except CapabilityNotFoundError as error:
            raise CapabilityNotFound(str(error)) from error
        except CapabilityUnavailableError as error:
            raise CapabilityUnavailable(str(error)) from error

    def _check_rate_quota(self, consumer: str, ref: CapabilityRef, invocation_id: str) -> None:
        try:
            self._quota.check_rate(consumer, str(ref))
        except QuotaRateExceededError as error:
            self._audit_quota(str(ref), consumer, invocation_id, quota="rate", limit=error.limit)
            raise QuotaExceeded(str(error)) from error

    def _check_payload(
        self,
        consumer: str,
        ref: CapabilityRef,
        payload: Mapping[str, Any],
        input_schema: Mapping[str, Any],
        invocation_id: str,
    ) -> None:
        """Size quota then schema validation — both **before** the handler
        (arch. 12 §8, arch. 17 §4: the rejet precedes the plugin code)."""
        try:
            serialized = json.dumps(payload, ensure_ascii=False)
        except (TypeError, ValueError) as error:
            msg = f"The invocation payload must be JSON-ready: {error}"
            raise ValidationFailed(msg) from error
        try:
            self._quota.check_payload(ref.kind, len(serialized.encode("utf-8")))
        except PayloadTooLargeError as error:
            self._audit_quota(
                str(ref),
                consumer,
                invocation_id,
                quota="payload_size",
                limit=error.limit,
            )
            raise QuotaExceeded(str(error)) from error
        if input_schema:
            validator = Draft202012Validator(dict(input_schema))
            errors = sorted(validator.iter_errors(payload), key=lambda e: list(e.path))
            if errors:
                details = "; ".join(
                    f"{'.'.join(str(part) for part in error.path) or '<root>'}: {error.message}"
                    for error in errors
                )
                msg = f"Invalid invocation payload for {ref}: {details}"
                raise ValidationFailed(msg)

    def _execute_handler(
        self,
        handler: Handler,
        payload: dict[str, Any],
        ref: CapabilityRef,
        timeout: float | None,
        handler_error: type[SdkError],
    ) -> Any:
        """Run the handler under the configured timeout (arch. 16 §5).

        From a worker thread the handler is marshalled onto the Core loop
        (DEC-P02); from the Core loop itself — where marshalling would
        block the loop the caller is already blocking — it runs in a
        dedicated executor thread (sync directly, async in a private loop).
        Both regimes map every failure to the canonical SDK errors
        (GLOB-003: never a raw exception).
        """
        effective_timeout = (
            timeout if timeout is not None else self._options.handler_timeout_seconds
        )
        if self._on_host_loop():
            return self._execute_handler_via_executor(
                handler, payload, ref, effective_timeout, handler_error
            )
        return self._execute_handler_via_host_loop(
            handler, payload, ref, effective_timeout, handler_error
        )

    def _on_host_loop(self) -> bool:
        """Whether the calling thread is currently running the Core loop."""
        try:
            return asyncio.get_running_loop() is self._host_loop
        except RuntimeError:
            return False

    def _execute_handler_via_host_loop(
        self,
        handler: Handler,
        payload: dict[str, Any],
        ref: CapabilityRef,
        timeout: float,
        handler_error: type[SdkError],
    ) -> Any:
        """Worker-thread caller: the handler runs on the Core loop (DEC-P02)."""

        async def _run() -> Any:
            if asyncio.iscoroutinefunction(handler):
                return await asyncio.wait_for(handler(payload), timeout=timeout)
            return await asyncio.wait_for(asyncio.to_thread(handler, payload), timeout=timeout)

        future = asyncio.run_coroutine_threadsafe(_run(), self._host_loop)
        try:
            # Margin over the ``wait_for`` timeout so the cancellation is
            # observed before the cross-thread wait gives up.
            return future.result(timeout=timeout + 1.0)
        except FutureTimeoutError as error:
            future.cancel()
            logger.error(
                "Capability %s handler timed out after %.1fs (MON-006)",
                ref,
                timeout,
            )
            msg = f"The capability {ref} handler timed out after {timeout}s"
            raise OperationTimeout(msg) from error
        except asyncio.CancelledError as error:
            msg = f"The capability {ref} handler was cancelled (timeout {timeout}s)"
            raise OperationTimeout(msg) from error
        except SdkError:
            raise
        except Exception as error:
            logger.exception(
                "Capability %s handler failed (GLOB-003: converted to a canonical "
                "SDK error, never a raw exception)",
                ref,
            )
            msg = f"The capability {ref} handler failed: {type(error).__name__}"
            raise handler_error(msg) from error

    def _execute_handler_via_executor(
        self,
        handler: Handler,
        payload: dict[str, Any],
        ref: CapabilityRef,
        timeout: float,
        handler_error: type[SdkError],
    ) -> Any:
        """On-loop caller (a bounded DEC-P02 violation by the caller): the
        handler runs in the dedicated executor thread — a sync handler
        directly, an async one in a private loop — under the same timeout."""
        future = _HANDLER_EXECUTOR.submit(
            functools.partial(self._run_bounded, handler, payload, timeout)
        )
        try:
            return future.result(timeout=timeout + 1.0)
        except FutureTimeoutError as error:
            future.cancel()
            logger.error("Capability %s handler timed out after %.1fs (MON-006)", ref, timeout)
            msg = f"The capability {ref} handler timed out after {timeout}s"
            raise OperationTimeout(msg) from error
        except _HandlerFailure as error:
            if error.timeout:
                logger.error(
                    "Capability %s handler timed out after %.1fs (MON-006)",
                    ref,
                    timeout,
                )
                msg = f"The capability {ref} handler timed out after {timeout}s"
                raise OperationTimeout(msg) from error
            logger.exception(
                "Capability %s handler failed (GLOB-003: converted to a canonical "
                "SDK error, never a raw exception)",
                ref,
            )
            msg = f"The capability {ref} handler failed: {error.cause_type}"
            raise handler_error(msg) from error

    @staticmethod
    def _run_bounded(handler: Handler, payload: dict[str, Any], timeout: float) -> Any:
        """Run one handler in a worker thread under ``wait_for``; an async
        handler gets a private loop (the Core loop is busy — the caller is
        blocking it)."""

        async def _run() -> Any:
            if asyncio.iscoroutinefunction(handler):
                return await asyncio.wait_for(handler(payload), timeout=timeout)
            return await asyncio.wait_for(asyncio.to_thread(handler, payload), timeout=timeout)

        try:
            return asyncio.run(_run())
        except TimeoutError as error:
            raise _HandlerFailure(timeout=True, cause_type=None) from error
        except SdkError:
            raise
        except Exception as error:
            raise _HandlerFailure(timeout=False, cause_type=type(error).__name__) from error

    def _validate_output(
        self,
        ref: CapabilityRef,
        output_schema: Mapping[str, Any],
        result: Any,
    ) -> None:
        """Output-side validation (arch. 11 §5) and JSON-readiness (the
        result crosses the SDK boundary and, in subprocess, the IPC wire)."""
        try:
            json.dumps(result, ensure_ascii=False)
        except (TypeError, ValueError) as error:
            msg = f"The result of {ref} must be JSON-ready: {error}"
            raise SdkError(msg) from error
        if output_schema:
            validator = Draft202012Validator(dict(output_schema))
            errors = sorted(validator.iter_errors(result), key=lambda e: list(e.path))
            if errors:
                details = "; ".join(
                    f"{'.'.join(str(part) for part in error.path) or '<root>'}: {error.message}"
                    for error in errors
                )
                msg = f"The result of {ref} violates its declared output schema: {details}"
                raise SdkError(msg)

    def _audit_quota(
        self,
        obj: str,
        principal: str,
        invocation_id: str,
        *,
        quota: str,
        limit: int,
    ) -> None:
        """Journalise the quota refusal in the append-only audit journal."""
        self._audit_log.append(
            principal=principal,
            object=obj,
            action=AuditAction.QUOTA_EXCEEDED,
            result="denied",
            invocation_id=invocation_id,
            details={"quota": quota, "limit": limit},
        )
        logger.warning(
            "Quota exceeded (%s) for principal %r on %s (limit: %s) — "
            "stability mechanism, arch. 12 §8",
            quota,
            principal,
            obj,
            limit,
        )
