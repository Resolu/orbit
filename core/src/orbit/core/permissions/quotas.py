"""Quota enforcer — the encadrement limits of the invocation pipeline
(prompt 05-02 task 5, arch. 12 §8).

Two documented quota families, both **configurable** with the documented
defaults of arch. 12 §8:

- a **frequency quota** per ``(consumer, capability)`` pair — default
  100 invocations/minute, the generous example of arch. 12 §8 (the exact
  value is calibrated at 06-01, decisions journal §3);
- a **payload size quota** per capability *kind* — defaults per kind with a
  shared default for the undeclared kinds (the documentation fixes no
  number: the defaults below are conservative, flagged for calibration).

Quotas are a mechanism of **stability**, not of security (arch. 12 §8, and
the contract note on :class:`~orbit.core.permissions.manager.PermissionManager`):
they protect the shared process from a failing consumer. They are therefore:

- enforced **per (consumer, capability)** — one saturated consumer never
  penalises the others;
- tracked in **memory only, per window** — a quota counter is never an
  authorization state: it survives nothing and authorizes nothing
  (CAP-005 is untouched: the authorization decision is re-evaluated by the
  PermissionManager at every invocation).

The enforcer raises Core-internal typed errors, converted by the invocation
pipeline into the canonical SDK ``QuotaExceeded`` (arch. 07 §7) and audited
in the append-only AuditLog.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from collections.abc import Mapping
from dataclasses import dataclass, field

__all__ = [
    "PayloadTooLargeError",
    "QuotaEnforcer",
    "QuotaOptions",
    "QuotaRateExceededError",
]


@dataclass(frozen=True, slots=True)
class QuotaOptions:
    """The configurable quota values (arch. 12 §8 defaults, calibrated later).

    Attributes:
        rate_per_minute: Maximum invocations per minute per
            ``(consumer, capability)`` pair (arch. 12 §8: "généreux,
            ex. 100 invocations/min").
        payload_max_bytes: Maximum serialized payload size per capability
            kind (``generic``/``tool``/``mcp``/``api``).
        default_payload_max_bytes: Limit for a kind not listed in
            :attr:`payload_max_bytes`.
    """

    rate_per_minute: int = 100
    payload_max_bytes: Mapping[str, int] = field(
        default_factory=lambda: {
            "generic": 1_048_576,
            "tool": 1_048_576,
            "mcp": 1_048_576,
            "api": 65_536,
        }
    )
    default_payload_max_bytes: int = 1_048_576


class QuotaRateExceededError(Exception):
    """The frequency quota of one (consumer, capability) pair is exceeded."""

    def __init__(self, consumer: str, capability: str, limit: int) -> None:
        super().__init__(
            f"Quota exceeded: consumer {consumer!r} invoked {capability!r} more than "
            f"{limit} time(s) per minute (arch. 12 §8 — stability limit)"
        )
        self.consumer = consumer
        self.capability = capability
        self.limit = limit


class PayloadTooLargeError(Exception):
    """The payload exceeds the size quota of the capability kind."""

    def __init__(self, kind: str, size: int, limit: int) -> None:
        super().__init__(
            f"Payload of {size} byte(s) exceeds the {kind!r} capability size quota "
            f"of {limit} byte(s) (arch. 12 §8 — stability limit)"
        )
        self.kind = kind
        self.size = size
        self.limit = limit


class QuotaEnforcer:
    """In-memory, per-(consumer, capability) quota accounting (stability).

    The counters are plain sliding windows keyed by the pair: they are
    **not** authorization state, never consulted by the PermissionManager
    and never persisted (a restart resets them; a revocation is unaffected).
    """

    def __init__(self, options: QuotaOptions | None = None) -> None:
        self._options = options if options is not None else QuotaOptions()
        self._windows: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    @property
    def options(self) -> QuotaOptions:
        """The configured quota values."""
        return self._options

    @staticmethod
    def _monotonic() -> float:
        """The wall clock of the windows (isolated for tests)."""
        return time.monotonic()

    def check_rate(self, consumer: str, capability: str) -> None:
        """Account one invocation and refuse past the frequency quota.

        Raises:
            QuotaRateExceededError: The (consumer, capability) pair already
                reached :attr:`QuotaOptions.rate_per_minute` within the
                sliding minute.
        """
        limit = self._options.rate_per_minute
        if limit < 1:
            return
        window = self._windows[(consumer, capability)]
        now = self._monotonic()
        while window and now - window[0] > 60.0:
            window.popleft()
        if len(window) >= limit:
            raise QuotaRateExceededError(consumer, capability, limit)
        window.append(now)

    def check_payload(self, kind: str, payload: bytes | bytearray | int) -> None:
        """Refuse a payload past the size quota of its capability kind.

        Args:
            kind: The capability kind (``generic``/``tool``/``mcp``/``api``).
            payload: The serialized payload, or its size in bytes.

        Raises:
            PayloadTooLargeError: The size exceeds the kind limit.
        """
        payload_size = payload if isinstance(payload, int) else len(payload)
        limit = self._options.payload_max_bytes.get(kind, self._options.default_payload_max_bytes)
        if payload_size > limit:
            raise PayloadTooLargeError(kind, payload_size, limit)
