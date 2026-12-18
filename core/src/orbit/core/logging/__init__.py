"""LoggingSystem of the Orbit Core (prompt 01-05, arch. 03 §6).

Structured JSON logs in file, readable console output, hierarchical loggers
(``orbit.core.<component>``, ``orbit.plugins.<id>``), correlation via
``contextvars``, size-based rotation with age-based retention, and SEC-004
redaction as the last line of defense.

**These logs are diagnostic and rotating — they are NOT the AuditLog**
(arch. 12 §7): the AuditLog is a separate append-only proof system, delivered
in phase 05 (prompt 05-01). No audit mode exists in this package on purpose.
"""

from __future__ import annotations

from orbit.core.logging.context import (
    CORE_LOGGER_PREFIX,
    CORRELATION_FIELDS,
    ORBIT_LOG_ROOT,
    PLUGINS_LOGGER_PREFIX,
    CorrelationFilter,
    CorrelationScope,
    UnknownCorrelationFieldError,
    bind_context,
    core_logger,
    current_correlation,
    plugin_logger,
)
from orbit.core.logging.formatters import (
    ConsoleLogFormatter,
    StructuredJsonFormatter,
    iso_utc,
)
from orbit.core.logging.redaction import (
    DEFAULT_SENSITIVE_KEYS,
    REDACTED,
    SHARED_REDACTOR,
    Redactor,
    add_sensitive_key,
    mask_text,
    mask_value,
    register_secret,
)
from orbit.core.logging.system import (
    LOG_FILE_NAME,
    LOGS_DIR_NAME,
    VALID_LOG_LEVELS,
    LoggingSystem,
    LoggingSystemError,
)

__all__ = [
    "CORE_LOGGER_PREFIX",
    "CORRELATION_FIELDS",
    "DEFAULT_SENSITIVE_KEYS",
    "LOGS_DIR_NAME",
    "LOG_FILE_NAME",
    "ORBIT_LOG_ROOT",
    "PLUGINS_LOGGER_PREFIX",
    "REDACTED",
    "SHARED_REDACTOR",
    "VALID_LOG_LEVELS",
    "ConsoleLogFormatter",
    "CorrelationFilter",
    "CorrelationScope",
    "LoggingSystem",
    "LoggingSystemError",
    "Redactor",
    "StructuredJsonFormatter",
    "UnknownCorrelationFieldError",
    "add_sensitive_key",
    "bind_context",
    "core_logger",
    "current_correlation",
    "iso_utc",
    "mask_text",
    "mask_value",
    "plugin_logger",
    "register_secret",
]
