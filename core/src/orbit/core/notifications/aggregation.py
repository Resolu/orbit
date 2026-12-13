"""Anti-spam aggregation of the NotificationCenter (CUI-1307, prompt 09-01).

The rule is deliberately simple and observable:

- aggregation groups by ``(source, category, level)`` within a sliding
  window (default 60 s) — the documented ``(source, type)`` pair, where the
  ``type`` of an informative notification is its level;
- **interactive requests and critical notifications are never aggregated**:
  a critical action request must never be folded into a group (prompt 09-01
  §12 vigilance, UI-DEC-P05);
- a per-source emission quota forces aggregation once exceeded: the excess
  is grouped, never silently dropped (the quota is a stability mechanism,
  not a security one).

The aggregator is stateless regarding persistence: it only answers *"should
this emission extend an existing group?"*; the store owns the grouped row.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from orbit.core.notifications.model import (
    Notification,
    NotificationCategory,
    NotificationPriority,
)

__all__ = ["AggregationDecision", "NotificationAggregator"]


@dataclass(frozen=True, slots=True)
class AggregationDecision:
    """Outcome of one aggregation evaluation."""

    key: str
    #: ``True`` when the emission exceeded the source quota and is forced into
    #: a group even if no group exists yet.
    quota_exceeded: bool = False


class NotificationAggregator:
    """Sliding-window aggregation and per-source emission quota."""

    def __init__(
        self,
        *,
        window_seconds: float = 60.0,
        quota_per_window: int = 60,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._window = max(1.0, float(window_seconds))
        self._quota = max(1, int(quota_per_window))
        self._clock = clock
        self._emissions: dict[str, deque[float]] = {}

    def _prune(self, source: str, now: float) -> deque[float]:
        events = self._emissions.setdefault(source, deque())
        while events and now - events[0] >= self._window:
            events.popleft()
        return events

    def source_emissions(self, source: str) -> int:
        """Emissions of ``source`` still inside the current window."""
        return len(self._prune(source, self._clock()))

    def decide(self, notification: Notification) -> AggregationDecision | None:
        """Return the aggregation group to extend, or ``None`` to create a row.

        Aggregatable emissions are counted against the source quota; the
        first one of a group creates the row, the following ones extend it.
        """
        if (
            notification.category is not NotificationCategory.INFORMATIVE
            or notification.priority is NotificationPriority.CRITICAL
        ):
            return None
        now = self._clock()
        events = self._prune(notification.source, now)
        quota_exceeded = len(events) >= self._quota
        events.append(now)
        key = f"{notification.source}|{notification.category.value}|{notification.level.value}"
        return AggregationDecision(key=key, quota_exceeded=quota_exceeded)
