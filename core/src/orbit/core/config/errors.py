"""Configuration errors (prompt 01-04, arch. 15 §2/§7, CFG-001/CFG-002).

Every violation is explicit: path in the configuration tree, offending value
and violated rule. A :class:`ConfigurationValidationError` blocks the startup
(CFG-001): the bootstrap converts it into its startup error so the CLI exits
with a non-zero code (the conversion lives in :mod:`orbit.core.app`, keeping
this module free of a circular dependency on the bootstrap).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class ConfigurationError(RuntimeError):
    """Base class of configuration errors."""


class ConfigurationReadError(ConfigurationError):
    """Raised when a configuration file exists but cannot be read."""


class ConfigurationNotLoadedError(ConfigurationError):
    """Raised when the configuration is read before being loaded/validated."""


class ConfigurationValidationError(ConfigurationError):
    """Configuration invalid: startup is blocked (CFG-001).

    Carries one :class:`ConfigViolation` per violation so the error message
    lists each of them (path, value, violated rule). The bootstrap converts
    it into a blocking startup failure.
    """

    def __init__(self, source: str, violations: list[ConfigViolation]) -> None:
        self.source = source
        self.violations = tuple(violations)
        details = "\n".join(f"  - {violation}" for violation in self.violations)
        super().__init__(
            f"Invalid configuration ({source}): {len(self.violations)} violation(s), "
            f"startup is blocked (CFG-001):\n{details}"
        )


class ConfigurationConflictError(ConfigurationError):
    """Optimistic-concurrency conflict on a plugin configuration save.

    The caller sent an ``if_revision`` that no longer matches the effective
    configuration (another save won the race). The admin API maps it to 409
    and the SDK to ``ValidationFailed(reason="conflict")``; nothing is
    written.
    """

    def __init__(self, plugin_id: str, *, expected: str, current: str) -> None:
        self.plugin_id = plugin_id
        self.expected = expected
        self.current = current
        super().__init__(
            f"The configuration of plugin {plugin_id!r} changed since revision "
            f"{expected[:12]}… (current {current[:12]}…): reload and reapply the patch"
        )


class ConfigurationWriteError(ConfigurationError):
    """Raised when a plugin configuration file cannot be written atomically."""


@dataclass(frozen=True, slots=True)
class ConfigViolation:
    """A single configuration violation (path, value, rule)."""

    #: Dotted path of the offending value in the configuration tree.
    path: str
    #: Offending value, rendered for the error message (may be ``<missing>``).
    value: str
    #: Identifier of the violated rule (pydantic error type or explicit rule).
    rule: str
    #: Human-readable explanation.
    message: str

    def __str__(self) -> str:
        return f"{self.path}: value {self.value} violates rule '{self.rule}': {self.message}"


def violation_from_pydantic_error(
    source: str,
    error: Exception,  # pydantic.ValidationError, imported lazily to keep this module light
) -> ConfigurationValidationError:
    """Build a :class:`ConfigurationValidationError` from a pydantic error.

    Kept in errors.py so both the global and plugin-config paths share the
    same violation formatting.
    """
    from pydantic import ValidationError

    if not isinstance(error, ValidationError):  # pragma: no cover - defensive
        raise error
    violations = [
        ConfigViolation(
            path=".".join(str(part) for part in err["loc"]) or "<root>",
            value=repr(err.get("input")),
            rule=str(err["type"]),
            message=str(err["msg"]),
        )
        for err in error.errors()
    ]
    return ConfigurationValidationError(source, violations)


def read_violation(source: str, value: Any, rule: str, message: str) -> ConfigViolation:
    """Convenience builder for a single violation."""
    return ConfigViolation(path=source, value=repr(value), rule=rule, message=message)
