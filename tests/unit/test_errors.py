"""Unit tests for the shared structured error model (prompt 01-05, arch. 10 §9).

Scenarios: the closed catalogue of canonical codes, the structured payload
format, unknown-code rejection, redaction of details (SEC-004) and the
API-ERR-001/002 guarantee of :func:`structured_from_exception` (no stack
trace, no system path, no raw exception message in the exposed payload —
the stack stays in the Core logs).
"""

from __future__ import annotations

import json
import logging

import pytest

from orbit.core.errors import (
    CANONICAL_ERROR_CODES,
    ErrorCode,
    InternalError,
    NotFoundError,
    OrbitError,
    OrbitTimeoutError,
    PluginError,
    structured_from_exception,
)


class TestCatalogue:
    def test_catalogue_matches_architecture_10_section_9(self) -> None:
        assert (
            frozenset(
                {
                    "NOT_FOUND",
                    "PLUGIN_INACTIVE",
                    "CAPABILITY_UNAVAILABLE",
                    "UNAUTHENTICATED",
                    "PERMISSION_DENIED",
                    "VALIDATION_FAILED",
                    "RATE_LIMITED",
                    "PLUGIN_ERROR",
                    "TIMEOUT",
                    "INTERNAL",
                }
            )
            == CANONICAL_ERROR_CODES
        )

    def test_unknown_code_is_refused_at_construction(self) -> None:
        with pytest.raises(ValueError, match="closed"):
            OrbitError("boom", code="TOTALLY_UNKNOWN")

    def test_code_accepts_plain_catalogued_string(self) -> None:
        error = OrbitError("boom", code="NOT_FOUND")
        assert error.code is ErrorCode.NOT_FOUND


class TestStructuredPayload:
    def test_payload_follows_arch_10_format(self) -> None:
        error = PluginError(
            "Plugin 'github-connector' is paused.",
            plugin_id="github-connector",
            request_id="req_01H",
            details={"attempt": 2},
        )
        payload = error.to_structured()
        assert payload == {
            "error": {
                "code": "PLUGIN_ERROR",
                "message": "Plugin 'github-connector' is paused.",
                "plugin_id": "github-connector",
                "request_id": "req_01H",
                "details": {"attempt": 2},
            }
        }
        json.dumps(payload)  # must be JSON-serialisable

    def test_optional_fields_are_omitted_when_unset(self) -> None:
        payload = InternalError("boom").to_structured()
        assert payload == {"error": {"code": "INTERNAL", "message": "boom"}}

    def test_non_serialisable_details_become_type_placeholders(self) -> None:
        error = InternalError("boom", details={"obj": object(), "items": [1, {"a": 2}]})
        payload = error.to_structured()
        assert payload["error"]["details"]["items"] == [1, {"a": 2}]
        assert payload["error"]["details"]["obj"] == "<object>"

    def test_sensitive_details_are_redacted_sec_004(self) -> None:
        error = InternalError("boom", details={"password": "hunter2", "note": "ok"})
        payload = error.to_structured()
        assert payload["error"]["details"]["password"] == "[REDACTED]"
        assert payload["error"]["details"]["note"] == "ok"

    def test_registered_secret_values_are_redacted_from_details(self) -> None:
        from orbit.core.logging.redaction import register_secret

        register_secret("sk-live-abc123")
        try:
            error = InternalError("boom", details={"note": "key is sk-live-abc123"})
            payload = error.to_structured()
            assert payload["error"]["details"]["note"] == "key is [REDACTED]"
        finally:
            from orbit.core.logging.redaction import SHARED_REDACTOR

            SHARED_REDACTOR._secrets.clear()

    def test_subclasses_carry_their_canonical_code(self) -> None:
        assert NotFoundError("nope").code is ErrorCode.NOT_FOUND
        assert OrbitTimeoutError("slow").code is ErrorCode.TIMEOUT
        assert InternalError("boom").code is ErrorCode.INTERNAL


class TestExceptionConversion:
    def test_orbit_error_is_rendered_as_is(self) -> None:
        error = PluginError("paused", plugin_id="p1", details={"attempt": 1})
        payload = structured_from_exception(error, source="plugin")
        assert payload["error"]["code"] == "PLUGIN_ERROR"
        assert payload["error"]["message"] == "paused"

    def test_arbitrary_plugin_exception_becomes_generic_plugin_error(self) -> None:
        try:
            raise RuntimeError("/home/jeremy/secret/path.py: boom with stack")
        except RuntimeError as exc:
            payload = structured_from_exception(exc, source="plugin", request_id="req_9")
        text = json.dumps(payload)
        assert payload["error"]["code"] == "PLUGIN_ERROR"
        assert payload["error"]["request_id"] == "req_9"
        # API-ERR-002: neither the raw message, nor a stack, nor system paths.
        assert "/home/jeremy" not in text
        assert "RuntimeError" not in text
        assert "traceback" not in text.lower()

    def test_arbitrary_core_exception_becomes_internal(self) -> None:
        try:
            raise ValueError("core internals: /etc/passwd")
        except ValueError as exc:
            payload = structured_from_exception(exc)
        text = json.dumps(payload)
        assert payload["error"]["code"] == "INTERNAL"
        assert "/etc/passwd" not in text
        assert "ValueError" not in text

    def test_stack_is_journaled_in_core_logs_only(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.ERROR, logger="orbit.core.errors"):
            try:
                raise RuntimeError("/home/jeremy/secret/path.py: boom")
            except RuntimeError as exc:
                structured_from_exception(exc, request_id="req_42")
        assert any(record.exc_info is not None for record in caplog.records)
        # The stack (with its system paths) is rendered in the Core logs.
        assert "secret/path.py" in caplog.text

    def test_orbit_error_gains_the_boundary_request_id(self) -> None:
        error = NotFoundError("missing")
        payload = structured_from_exception(error, request_id="req_7")
        assert payload["error"]["request_id"] == "req_7"
