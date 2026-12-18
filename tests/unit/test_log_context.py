"""Unit tests for the correlation context (prompt 01-05, arch. 03 §6).

Scenarios: scope binding propagates ``request_id`` etc. to every record
emitted in the scope, nested scopes merge and restore, unknown/empty fields
are development errors.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator

import pytest

from orbit.core.logging.context import (
    CorrelationFilter,
    UnknownCorrelationFieldError,
    bind_context,
    core_logger,
    current_correlation,
    plugin_logger,
)


@pytest.fixture(autouse=True)
def _correlation_in_caplog(caplog: pytest.LogCaptureFixture) -> Iterator[None]:
    """Mirror the production pipeline: handlers inject the correlation fields
    (the LoggingSystem attaches the filter to its handlers).

    The filter is removed at teardown: pytest reuses the same ``caplog``
    handler for the whole session, and leaving it installed would overwrite
    ``invocation_id`` on unrelated SDK log records (test-order leakage).
    """
    correlation_filter = CorrelationFilter()
    caplog.handler.addFilter(correlation_filter)
    yield
    caplog.handler.removeFilter(correlation_filter)


def _read_log(
    caplog: pytest.LogCaptureFixture,
) -> list[dict[str, str | None]]:
    return [record.__dict__ for record in caplog.records]


class TestBindContext:
    def test_every_entry_in_scope_carries_the_request_id(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        logger = logging.getLogger("orbit.core.test-scope")
        with caplog.at_level(logging.INFO, logger="orbit.core.test-scope"):
            with bind_context(request_id="req_01H"):
                logger.info("inside")
            logger.info("outside")
        inside, outside = caplog.records[0], caplog.records[1]
        assert inside.request_id == "req_01H"
        assert outside.request_id is None

    def test_fields_are_none_outside_any_scope(self) -> None:
        assert current_correlation() == {
            "request_id": None,
            "invocation_id": None,
            "plugin_id": None,
            "event_id": None,
        }

    def test_nested_scopes_merge_and_restore(self, caplog: pytest.LogCaptureFixture) -> None:
        logger = logging.getLogger("orbit.core.test-nesting")
        with caplog.at_level(logging.INFO, logger="orbit.core.test-nesting"):
            with bind_context(request_id="req_A"):
                with bind_context(plugin_id="github-connector", invocation_id="inv_1"):
                    logger.info("inner")
                logger.info("mid")
            logger.info("outer")
        inner, mid, outer = caplog.records[0], caplog.records[1], caplog.records[2]
        assert (inner.request_id, inner.plugin_id, inner.invocation_id) == (
            "req_A",
            "github-connector",
            "inv_1",
        )
        # Restored after the child scope exits: request_id kept, plugin gone.
        assert (mid.request_id, mid.plugin_id, mid.invocation_id) == ("req_A", None, None)
        assert (outer.request_id, outer.plugin_id) == (None, None)

    def test_child_scope_overrides_parent_field(self) -> None:
        with bind_context(request_id="req_parent"):
            with bind_context(request_id="req_child"):
                assert current_correlation()["request_id"] == "req_child"
            assert current_correlation()["request_id"] == "req_parent"

    def test_context_survives_await_points_and_is_isolated_per_task(self) -> None:
        import asyncio

        seen: list[str | None] = []

        async def scenario(request_id: str) -> None:
            with bind_context(request_id=request_id):
                await asyncio.sleep(0.01)
                seen.append(current_correlation()["request_id"])

        async def main() -> None:
            await asyncio.gather(scenario("req_1"), scenario("req_2"))

        asyncio.run(main())
        assert sorted(seen) == ["req_1", "req_2"]

    def test_unknown_field_is_a_development_error(self) -> None:
        with pytest.raises(UnknownCorrelationFieldError, match="allowed fields"):
            bind_context(session_id="xyz")

    def test_empty_value_is_refused(self) -> None:
        with pytest.raises(ValueError, match="non-empty"):
            bind_context(request_id="")


class TestHierarchicalLoggers:
    def test_core_logger_namespace(self) -> None:
        assert core_logger("http").name == "orbit.core.http"
        assert core_logger("events").name == "orbit.core.events"

    def test_plugin_logger_namespace(self) -> None:
        assert plugin_logger("github-connector").name == "orbit.plugins.github-connector"

    def test_invalid_component_name_is_refused(self) -> None:
        with pytest.raises(ValueError, match="component"):
            core_logger("Not/Valid")

    def test_invalid_plugin_id_is_refused(self) -> None:
        with pytest.raises(ValueError, match="plugin id"):
            plugin_logger("Bad_ID")


def test_records_outside_scopes_carry_no_correlation(caplog: pytest.LogCaptureFixture) -> None:
    logger = logging.getLogger("orbit.core.test-bare")
    with caplog.at_level(logging.INFO, logger="orbit.core.test-bare"):
        logger.info("plain")
    record = caplog.records[0]
    assert record.request_id is None
    assert record.plugin_id is None
