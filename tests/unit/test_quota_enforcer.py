"""Unit tests of the quota enforcer (prompt 05-02 task 5, arch. 12 §8).

Quotas are a **stability** mechanism, never a security one (arch. 12 §8):
frequency per (consumer, capability) and payload size per capability kind.
A saturated consumer must not penalise the others.
"""

from __future__ import annotations

import pytest

from orbit.core.permissions.quotas import (
    PayloadTooLargeError,
    QuotaEnforcer,
    QuotaOptions,
    QuotaRateExceededError,
)

pytestmark = pytest.mark.unit


def _enforcer(**kwargs: object) -> QuotaEnforcer:
    options = QuotaOptions(
        rate_per_minute=3,
        payload_max_bytes={"generic": 128, "tool": 1024},
        **kwargs,  # type: ignore[arg-type]
    )
    return QuotaEnforcer(options)


def test_rate_quota_admits_up_to_the_limit_per_consumer_capability_pair():
    enforcer = _enforcer()
    for _ in range(3):
        enforcer.check_rate("plugin:a", "generic:p:cap@1")
    with pytest.raises(QuotaRateExceededError):
        enforcer.check_rate("plugin:a", "generic:p:cap@1")


def test_rate_quota_is_per_consumer_and_capability():
    enforcer = _enforcer()
    for _ in range(3):
        enforcer.check_rate("plugin:a", "generic:p:cap@1")
    # Another consumer is untouched (stability, not security).
    enforcer.check_rate("plugin:b", "generic:p:cap@1")
    # Another capability of the same consumer is untouched.
    enforcer.check_rate("plugin:a", "generic:p:other@1")


def test_rate_window_slides_with_time(monkeypatch: pytest.MonkeyPatch):
    enforcer = _enforcer()
    now = 1_000.0
    monkeypatch.setattr(enforcer, "_monotonic", lambda: now)
    for _ in range(3):
        enforcer.check_rate("plugin:a", "generic:p:cap@1")
    now += 61.0  # past the one-minute window
    enforcer.check_rate("plugin:a", "generic:p:cap@1")
    assert True  # no exception: the window slid


def test_payload_size_quota_rejects_oversized_payload():
    enforcer = _enforcer()
    with pytest.raises(PayloadTooLargeError):
        enforcer.check_payload("generic", b"x" * 129)
    enforcer.check_payload("generic", b"x" * 128)


def test_unknown_kind_uses_the_default_payload_limit():
    enforcer = _enforcer()
    with pytest.raises(PayloadTooLargeError):
        enforcer.check_payload("mcp", b"x" * (QuotaOptions().default_payload_max_bytes + 1))
    enforcer.check_payload("mcp", b"x" * QuotaOptions().default_payload_max_bytes)


def test_quota_exceeded_error_reports_the_details():
    enforcer = _enforcer()
    for _ in range(3):
        enforcer.check_rate("plugin:a", "generic:p:cap@1")
    with pytest.raises(QuotaRateExceededError) as excinfo:
        enforcer.check_rate("plugin:a", "generic:p:cap@1")
    assert excinfo.value.limit == 3
    assert excinfo.value.consumer == "plugin:a"
    assert excinfo.value.capability == "generic:p:cap@1"
