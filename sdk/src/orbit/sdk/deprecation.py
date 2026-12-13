"""Deprecation policy of the ``orbit.sdk`` contract (SDK-005, arch. 18 §2.1).

A removed or re-signatured API is a MAJOR change, preceded by a deprecation
period of **at least two MINOR versions**: a plugin written against the
deprecated API keeps working during the window and sees a
:class:`DeprecationWarning` at import/call time. At the removal version the
call raises :class:`DeprecatedApiRemovedError`, so a plugin still using it
fails at load instead of silently running on a contract that no longer
exists.

The helpers here are additive to the SDK surface (MINOR, DEC-P10): they do
not change the behaviour of any existing component.
"""

from __future__ import annotations

import functools
import warnings
from collections.abc import Callable
from typing import Any, TypeVar

from orbit.sdk.version import SDK_VERSION

__all__ = [
    "DeprecatedApiRemovedError",
    "DeprecationPolicyError",
    "check_deprecation_window",
    "deprecated",
    "warn_deprecated",
]

F = TypeVar("F", bound=Callable[..., Any])


class DeprecationPolicyError(ValueError):
    """The declared deprecation window violates SDK-005."""


class DeprecatedApiRemovedError(RuntimeError):
    """A deprecated API was used at or after its removal version."""


def _parse(version: str) -> tuple[int, int, int]:
    """Parse the ``MAJOR.MINOR.PATCH`` head of a SemVer string."""
    head = version.split("-", 1)[0].split("+", 1)[0]
    parts = head.split(".")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        msg = f"Not a SemVer version: {version!r}"
        raise DeprecationPolicyError(msg)
    major, minor, patch = (int(part) for part in parts)
    return major, minor, patch


def check_deprecation_window(*, deprecated_in: str, removed_in: str) -> None:
    """Enforce the two-MINOR (or next-MAJOR) deprecation window of SDK-005.

    Args:
        deprecated_in: SDK version that introduced the warning.
        removed_in: SDK version that removes the API.

    Raises:
        DeprecationPolicyError: The removal comes too early (same MAJOR and
            fewer than two MINOR versions later), or the versions are not
            ordered.
    """
    dep_major, dep_minor, _ = _parse(deprecated_in)
    rem_major, rem_minor, _ = _parse(removed_in)
    if (rem_major, rem_minor) <= (dep_major, dep_minor):
        msg = f"removed_in {removed_in} must be later than deprecated_in {deprecated_in}"
        raise DeprecationPolicyError(msg)
    if rem_major == dep_major and rem_minor - dep_minor < 2:
        msg = (
            f"SDK-005 requires at least two MINOR versions between the "
            f"deprecation ({deprecated_in}) and the removal ({removed_in})"
        )
        raise DeprecationPolicyError(msg)


def warn_deprecated(
    name: str,
    *,
    deprecated_in: str,
    removed_in: str,
    alternative: str | None = None,
    stacklevel: int = 2,
) -> None:
    """Warn about a deprecated API, or fail once its removal version is reached.

    Args:
        name: Public name of the deprecated API.
        deprecated_in: SDK version that introduced the warning.
        removed_in: SDK version that removes the API.
        alternative: Optional replacement to recommend.
        stacklevel: ``warnings.warn`` stack level (3 from a decorator wrapper).

    Raises:
        DeprecationPolicyError: The declared window violates SDK-005.
        DeprecatedApiRemovedError: The running SDK already reached
            ``removed_in`` (the API is effectively removed).
    """
    check_deprecation_window(deprecated_in=deprecated_in, removed_in=removed_in)
    if _parse(SDK_VERSION) >= _parse(removed_in):
        msg = f"{name} was removed in SDK {removed_in} (deprecated since {deprecated_in})"
        raise DeprecatedApiRemovedError(msg)
    message = f"{name} is deprecated since SDK {deprecated_in} and will be removed in {removed_in}"
    if alternative is not None:
        message += f"; use {alternative} instead"
    warnings.warn(message, DeprecationWarning, stacklevel=stacklevel)


def deprecated(
    *,
    deprecated_in: str,
    removed_in: str,
    alternative: str | None = None,
    name: str | None = None,
) -> Callable[[F], F]:
    """Decorate an SDK callable with the SDK-005 deprecation policy.

    The wrapper warns on every call during the window and keeps the original
    behaviour untouched; at the removal version it raises instead.
    """

    def decorate(func: F) -> F:
        public_name = name or func.__qualname__

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            warn_deprecated(
                public_name,
                deprecated_in=deprecated_in,
                removed_in=removed_in,
                alternative=alternative,
                stacklevel=3,
            )
            return func(*args, **kwargs)

        return wrapper  # type: ignore[return-value]

    return decorate
