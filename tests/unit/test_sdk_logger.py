"""Unit tests of ``ctx.logger`` (prompt 03-01, arch. 03 §6, arch. 07 §3.1):
correlation injection by the proxy, source unforgeable, structured fields."""

from __future__ import annotations

import logging

import pytest

from orbit.sdk._host import SdkProviders
from orbit.sdk.context import PluginContext
from orbit.sdk.errors import PluginUnloadedError

from sdk_fakes import FakeLoggerProvider


@pytest.fixture(name="logger_context")
def _logger_context() -> tuple[PluginContext, FakeLoggerProvider]:
    provider = FakeLoggerProvider()
    context = PluginContext(
        plugin_id="fake-plugin",
        plugin_version="1.0.0",
        instance_id="inst-1",
        providers=SdkProviders(logger=provider),
    )
    return context, provider


@pytest.mark.unit
class TestLoggerCorrelation:
    def test_logs_reach_the_plugin_namespace_logger(self, logger_context) -> None:
        context, provider = logger_context
        context.logger.info("hello world", count=2)
        assert len(provider.handler.records) == 1
        record = provider.handler.records[0]
        assert record.name == "orbit.plugins.fake-plugin"
        assert record.getMessage() == "hello world"
        assert record.count == 2  # type: ignore[attr-defined]
        assert record.levelno == logging.INFO

    def test_invocation_id_injected_by_the_proxy_per_call(self, logger_context) -> None:
        context, provider = logger_context
        context.logger.info("first")
        context.logger.info("second")
        assert len(provider.scopes) == 2
        assert provider.scopes[0] == ("fake-plugin", provider.scopes[0][1])
        assert provider.scopes[0][1] != provider.scopes[1][1]
        ids = [record.invocation_id for record in provider.handler.records]  # type: ignore[attr-defined]
        assert ids[0] != ids[1]
        # the correlation scope received the same identifier as the record
        assert [scope[1] for scope in provider.scopes] == ids

    @pytest.mark.parametrize("field", ["plugin_id", "invocation_id", "request_id", "event_id"])
    def test_correlation_fields_cannot_be_forged(self, logger_context, field: str) -> None:
        context, _provider = logger_context
        with pytest.raises(ValueError, match="cannot be forged"):
            context.logger.info("attempt", **{field: "forged"})

    def test_no_log_after_destroy(self, logger_context) -> None:
        context, provider = logger_context
        context._invalidate()
        with pytest.raises(PluginUnloadedError):
            context.logger.error("ghost")
        assert provider.handler.records == []

    def test_sync_and_async(self, logger_context) -> None:
        # Logging is fire-and-forget (one sync form; SDK-003 applies to the
        # blocking services, verified on config/storage/resources/events).
        context, _provider = logger_context
        context.logger.debug("debug")
        context.logger.warning("warning")
        context.logger.error("error")
        levels = [record.levelno for record in _provider.handler.records]
        assert levels == [logging.DEBUG, logging.WARNING, logging.ERROR]
