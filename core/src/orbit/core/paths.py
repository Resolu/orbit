"""Resolution of ``ORBIT_HOME`` and ``ORBIT_PLUGINS_DIR`` (architecture 02 §3).

Rules (prompt 01-02 §5.2):

- ``ORBIT_HOME`` is read from the environment, defaulting to ``~/.orbit``
  (Windows: ``%APPDATA%/orbit``, confirmed at prompt 01-01).
- ``ORBIT_PLUGINS_DIR`` is read from the environment, defaulting to
  ``<orbit-home>/plugins``.
- ``~`` is expanded; missing directories are created at startup; a path that
  cannot be created or is not writable is an explicit error that stops the
  Core (the CLI turns it into a non-zero exit code).
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from orbit.core import (
    DEFAULT_PLUGINS_DIR_NAME,
    ENV_ORBIT_HOME,
    ENV_ORBIT_PLUGINS_DIR,
)

_WINDOWS_ENV_APPDATA = "APPDATA"


class OrbitPathError(RuntimeError):
    """Raised when Orbit home paths cannot be resolved, created or written."""


@dataclass(frozen=True)
class OrbitPaths:
    """Resolved locations of the Orbit home directory and plugin directory."""

    home: Path
    plugins_dir: Path

    def ensure_directories(self) -> None:
        """Create missing directories and verify they are writable.

        Raises:
            OrbitPathError: If a directory cannot be created or is not
                writable by the current process.
        """
        for directory in (self.home, self.plugins_dir):
            try:
                directory.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                msg = f"Cannot create Orbit directory {directory}: {exc}"
                raise OrbitPathError(msg) from exc
            if not os.access(directory, os.W_OK):
                msg = f"Orbit directory is not writable: {directory}"
                raise OrbitPathError(msg)


def resolve_orbit_paths(
    env: Mapping[str, str] | None = None,
    *,
    platform: str | None = None,
    appdata: Path | None = None,
) -> OrbitPaths:
    """Resolve the Orbit home and plugins directories.

    Args:
        env: Environment mapping to read (defaults to ``os.environ``).
        platform: Platform identifier override (defaults to ``sys.platform``);
            used to apply the Windows default location.
        appdata: Windows ``APPDATA`` base override (defaults to the ``APPDATA``
            environment variable).

    Returns:
        The resolved paths (no directory is created by this function; call
        :meth:`OrbitPaths.ensure_directories` at startup).

    Raises:
        OrbitPathError: If the Windows default applies but ``APPDATA`` is
            unavailable.
    """
    env_map: Mapping[str, str] = os.environ if env is None else env
    effective_platform = sys.platform if platform is None else platform
    home = _resolve_home(env_map, effective_platform, appdata)
    raw_plugins_dir = env_map.get(ENV_ORBIT_PLUGINS_DIR)
    if raw_plugins_dir:
        plugins_dir = Path(raw_plugins_dir).expanduser()
    else:
        plugins_dir = home / DEFAULT_PLUGINS_DIR_NAME
    return OrbitPaths(home=home, plugins_dir=plugins_dir)


def _resolve_home(
    env_map: Mapping[str, str],
    platform: str,
    appdata: Path | None,
) -> Path:
    raw_home = env_map.get(ENV_ORBIT_HOME)
    if raw_home:
        return Path(raw_home).expanduser()
    if platform.startswith("win"):
        raw_appdata = env_map.get(_WINDOWS_ENV_APPDATA)
        if appdata is not None:
            return appdata / "orbit"
        if not raw_appdata:
            msg = (
                "ORBIT_HOME is not set and APPDATA is unavailable: "
                "cannot apply the Windows default Orbit home"
            )
            raise OrbitPathError(msg)
        return Path(raw_appdata) / "orbit"
    return Path.home() / ".orbit"
