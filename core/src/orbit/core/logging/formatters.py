"""Log formatters of the LoggingSystem (prompt 01-05, arch. 03 §6).

Two renderings of the same records (prompt 01-05 §12: the two rendus are
separated on purpose):

- :class:`StructuredJsonFormatter` — the **file** format: one JSON object per
  line with an UTC ISO 8601 timestamp (TIME-001), level, logger name, message,
  the correlation fields from :mod:`orbit.core.logging.context` and the
  caller's ``extra`` fields; sensitive data is redacted just before serialisation
  (SEC-004, last line of defense).
- :class:`ConsoleLogFormatter` — the **console** format: human-readable text
  (never JSON), also redacted.

Failure containment (prompt 01-05 §8): a record that cannot be serialised
(e.g. a non-JSON-serialisable ``extra``) never breaks the application — the
formatter falls back to a minimal, JSON-safe record describing the failure,
and the failure is visible in that fallback instead of being silently dropped.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from orbit.core.logging import context
from orbit.core.logging.redaction import SHARED_REDACTOR, Redactor

__all__ = ["ConsoleLogFormatter", "StructuredJsonFormatter", "iso_utc"]


#: Console stream: stderr keeps stdout clean for CLI outputs (prompt 01-02).
CONSOLE_STREAM = sys.stderr


def iso_utc(timestamp: float) -> str:
    """Format a POSIX timestamp as ISO 8601 UTC (TIME-001), e.g.
    ``2026-11-29T12:34:56.789Z``."""
    moment = datetime.fromtimestamp(timestamp, tz=UTC)
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


#: ``LogRecord`` attributes that are not caller-supplied ``extra`` fields.
_RESERVED_RECORD_ATTRS: frozenset[str] = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "stacklevel",
        "taskName",
        "thread",
        "threadName",
    }
)

#: Base keys of the JSON record; ``extra`` fields never override them.
_BASE_KEYS: frozenset[str] = frozenset({"ts", "level", "logger", "message"})


def _correlation(record: logging.LogRecord) -> dict[str, str | None]:
    """Correlation fields of ``record`` (set by the CorrelationFilter), with
    a direct-context fallback for records that bypassed the filter."""
    values = {name: getattr(record, name, None) for name in context.CORRELATION_FIELDS}
    if all(value is None for value in values.values()):
        return context.current_correlation()
    return values


class StructuredJsonFormatter(logging.Formatter):
    """One JSON object per line, written to ``<orbit-home>/logs/orbit.log``."""

    def __init__(self, *, redactor: Redactor | None = None) -> None:
        super().__init__()
        self._redactor = redactor if redactor is not None else SHARED_REDACTOR

    def format(self, record: logging.LogRecord) -> str:
        """Render ``record`` as a JSON line (never raises).

        Correlation fields come from the context (arch. 03 §6); explicit
        ``extra`` fields are redacted (SEC-004) and merged over them.
        On a serialisation failure the minimal fallback record is returned —
        the application never breaks because of a bad payload.
        """
        try:
            payload: dict[str, Any] = {
                "ts": iso_utc(record.created),
                "level": record.levelname,
                "logger": record.name,
                "message": self._redactor.mask_text(record.getMessage()),
            }
            for name, value in _correlation(record).items():
                payload[name] = value
            extras = {
                key: value
                for key, value in record.__dict__.items()
                if key not in _RESERVED_RECORD_ATTRS
                and key not in _BASE_KEYS
                and key not in context.CORRELATION_FIELDS
            }
            if extras:
                payload.update(self._redactor.mask_value("", extras))
            if record.exc_info:
                # Stacks are diagnostics: they may be logged (file/console are
                # Core-internal sinks) but are rendered as a text field, never
                # structured data, and never leave the Core (API-ERR-002).
                # The rendered stack is masked too: an exception message can
                # carry a secret value (SEC-004).
                payload["exception"] = self._redactor.mask_text(
                    self.formatException(record.exc_info)
                )
            return json.dumps(payload, ensure_ascii=False, allow_nan=False)
        except Exception as error:
            return self._fallback(record, error)

    def _fallback(self, record: logging.LogRecord, error: Exception) -> str:
        """Minimal JSON-safe record used when normal formatting fails."""
        try:
            return json.dumps(
                {
                    "ts": iso_utc(record.created),
                    "level": record.levelname,
                    "logger": record.name,
                    "message": self._redactor.mask_text(record.getMessage()),
                    "format_error": f"log record formatting failed ({type(error).__name__})",
                },
                ensure_ascii=False,
                default=repr,
            )
        except Exception:  # pragma: no cover - absolute last resort
            return json.dumps({"message": "unformattable log record", "level": record.levelname})


class ConsoleLogFormatter(logging.Formatter):
    """Human-readable console rendering (never JSON)."""

    def __init__(self, *, redactor: Redactor | None = None) -> None:
        super().__init__()
        self._redactor = redactor if redactor is not None else SHARED_REDACTOR

    def format(self, record: logging.LogRecord) -> str:
        """Render ``record`` as ``<ts> <LEVEL>  <logger>: <message> [k=v …]``.

        Only the bound correlation fields are shown (brevity); sensitive text
        is redacted exactly like the file format (SEC-004).
        """
        message = self._redactor.mask_text(record.getMessage())
        line = f"{iso_utc(record.created)} {record.levelname:<8} {record.name}: {message}"
        bound = [
            f"{name}={value}" for name, value in _correlation(record).items() if value is not None
        ]
        if bound:
            line = f"{line}  [{', '.join(bound)}]"
        if record.exc_info:
            line = f"{line}\n{self._redactor.mask_text(self.formatException(record.exc_info))}"
        return line
