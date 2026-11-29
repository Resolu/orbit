"""Unit tests for the generic reversible-registration mechanism (prompt 02-04
task 5, LC-006, arch. 06 §6).

Scenarios: registration + undo round trip, reverse-order (LIFO) undo, undo
failure isolation (the compensation always completes), duplicate refusal,
closed-ledger refusal (late registrations fail cleanly), and the generic
(no capability-specific shape) nature of the API.
"""

from __future__ import annotations

import logging
from typing import Any

import pytest

from orbit.core.plugins.lifecycle.registrations import (
    ActivationLedger,
    ActivationLedgerError,
    DuplicateRegistrationError,
    LedgerClosedError,
)

pytestmark = pytest.mark.unit


class TestRegistrationRoundTrip:
    def test_register_then_inspect(self) -> None:
        ledger = ActivationLedger()
        ledger.register("weather.api", lambda: None)
        ledger.register("view.dashboard", lambda: None)
        assert ledger.keys() == ("weather.api", "view.dashboard")
        assert ledger.closed is False

    def test_undo_runs_in_reverse_order(self) -> None:
        undone: list[str] = []
        ledger = ActivationLedger()
        ledger.register("a", lambda: undone.append("a"))
        ledger.register("b", lambda: undone.append("b"))
        ledger.register("c", lambda: undone.append("c"))
        assert ledger.undo_all() == ("c", "b", "a")
        assert ledger.closed is True

    def test_after_undo_nothing_is_visible(self) -> None:
        ledger = ActivationLedger()
        ledger.register("k", lambda: None)
        ledger.undo_all()
        assert ledger.keys() == ()
        assert ledger.registrations() == ()


class TestCompensationRobustness:
    def test_a_failing_undo_does_not_stop_the_compensation(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        undone: list[str] = []

        def _boom() -> None:
            raise RuntimeError("undo failed")

        ledger = ActivationLedger()
        ledger.register("first", lambda: undone.append("first"))
        ledger.register("broken", _boom)
        ledger.register("last", lambda: undone.append("last"))
        with caplog.at_level(logging.ERROR, logger="orbit.core.plugins.lifecycle"):
            undone_keys = ledger.undo_all()
        assert undone_keys == ("last", "first")  # 'broken' failed, the rest ran
        assert undone == ["last", "first"]
        assert any("broken" in record.getMessage() for record in caplog.records)

    def test_undo_receives_only_core_side_callbacks(self) -> None:
        # The undo is an arbitrary Core-side callable — the ledger never
        # calls back into the plugin beyond what was registered.
        calls: list[str] = []
        ledger = ActivationLedger()
        ledger.register("k", lambda: calls.append("undo-k"))
        assert calls == []
        ledger.undo_all()
        assert calls == ["undo-k"]


class TestRefusals:
    def test_duplicate_key_is_refused(self) -> None:
        ledger = ActivationLedger()
        ledger.register("k", lambda: None)
        with pytest.raises(DuplicateRegistrationError, match="'k'"):
            ledger.register("k", lambda: None)

    def test_registration_after_undo_all_is_refused(self) -> None:
        ledger = ActivationLedger()
        ledger.register("k", lambda: None)
        ledger.undo_all()
        with pytest.raises(LedgerClosedError):
            ledger.register("late", lambda: None)

    @pytest.mark.parametrize("key", ["", "  "])
    def test_empty_keys_are_refused(self, key: str) -> None:
        with pytest.raises(ActivationLedgerError):
            ledger = ActivationLedger()
            ledger.register(key, lambda: None)

    def test_non_callable_undo_is_refused(self) -> None:
        ledger = ActivationLedger()
        with pytest.raises(ActivationLedgerError):
            ledger.register("k", "not-callable")  # type: ignore[arg-type]


class TestGenericity:
    def test_the_api_is_not_specialised_by_capability_kind(self) -> None:
        # Any key/undo pair is accepted: the mechanism stays generic
        # (ARCH-005) — routes, tools, views, capabilities, subscriptions.
        ledger = ActivationLedger()
        for key in ("route:/api/x", "tool:grep", "view:dashboard", "cap:weather.api"):
            ledger.register(key, lambda: None)
        assert ledger.keys() == ("route:/api/x", "tool:grep", "view:dashboard", "cap:weather.api")

    def test_thread_safety_of_register_and_undo(self) -> None:
        # A hook on a worker thread may register while the Core compensates;
        # the ledger serialises both (register after the undo started fails).
        import threading

        ledger = ActivationLedger()
        ledger.register("k", lambda: None)
        outcome: dict[str, Any] = {}

        def _racer() -> None:
            try:
                ledger.register("raced", lambda: None)
                outcome["raced"] = True
            except LedgerClosedError:
                outcome["raced"] = False

        thread = threading.Thread(target=_racer)
        thread.start()
        ledger.undo_all()
        thread.join()
        # Either the registration landed before the undo (then undone) or it
        # was refused as closed — never a leak nor a crash.
        assert ledger.keys() == ()
        assert ledger.closed is True
        assert outcome["raced"] in (True, False)
