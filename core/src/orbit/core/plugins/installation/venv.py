"""Idempotent dedicated-venv preparation step (prompt 03-05, arch. 08 §5).

Executed by the installation pipeline, never by a permanent Core component
(DEC-V05). It only writes under ``<plugin>/.orbit/`` (INSTALL-003/STRUCT-002)
and creates/feeds ``.orbit/venv/`` from ``runtime.dependencies`` and
``dependencies.packages``. Replaying the step with the same requirements is a
no-op; a changed fingerprint re-feeds the venv. A pip failure is an explicit
result — the pipeline then registers ``InstalledInvalid`` with a runtime cause
and **no plugin code is executed** (INSTALL-001).

The venv is created with ``--system-site-packages`` in v1. When Orbit itself
runs from a virtual environment, a small ``.pth`` file additionally exposes
that environment's site-packages (where ``orbit.sdk`` lives) to the plugin
interpreter — no network install, no copy of the SDK. Only the plugin's own
dependencies are installed into the venv; because each plugin gets its own
interpreter, two incompatible dependency versions never share a process
(RT-002). Three-party packages are installed by the standard pip of that venv
— no new Core dependency is introduced.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import sysconfig
import venv
from collections.abc import Sequence
from pathlib import Path
from typing import Final, Protocol

from orbit.core.manifest.model import PluginManifest
from orbit.core.plugins.installation.dependencies import (
    VenvPreparationResult,
)

__all__ = [
    "DEFAULT_PIP_TIMEOUT_SECONDS",
    "SubprocessVenvPreparationStep",
    "VenvInvoker",
    "venv_python",
]

logger = logging.getLogger("orbit.core.plugins.installation.venv")

VENV_DIR_NAME: Final[str] = "venv"
STATE_FILE: Final[str] = "venv-state.json"
SDK_LINK_FILE: Final[str] = "_orbit_sdk.pth"

#: Bound on a single pip invocation; a hung installer must not block the
#: installation watcher forever.
DEFAULT_PIP_TIMEOUT_SECONDS: Final[float] = 120.0

_NAME_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_SPEC_RE: Final[re.Pattern[str]] = re.compile(
    r"^(==|!=|>=|<=|>|<|~=|===)?\s*([0-9][A-Za-z0-9.+!_-]*)$"
)


class VenvInvoker(Protocol):
    """Injection point for tests: run pip in the freshly created venv."""

    def install(self, python: Path, requirements: Sequence[str], timeout: float) -> str:
        """Install ``requirements``; return a readable output or raise."""
        ...


class _PipVenvInvoker:
    """Default invoker: the venv's own ``python -m pip``."""

    def install(self, python: Path, requirements: Sequence[str], timeout: float) -> str:
        command = [
            str(python),
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "--no-input",
            *requirements,
        ]
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if completed.returncode != 0:
            detail = " ".join((completed.stderr or completed.stdout).split())[-500:]
            msg = f"pip exited with code {completed.returncode}: {detail or 'no output'}"
            raise RuntimeError(msg)
        return " ".join(completed.stdout.split())[-500:]


def venv_python(venv_dir: Path) -> Path:
    """Interpreter of a prepared venv (POSIX and Windows layouts)."""
    candidate = venv_dir / "bin" / "python"
    if os.name == "nt":  # pragma: no cover - exercised by Windows CI only
        candidate = venv_dir / "Scripts" / "python.exe"
    return candidate


def _requirements(manifest: PluginManifest, folder: Path) -> tuple[str, ...]:
    """Merge ``dependencies.packages`` and an optional requirements file."""
    requirements: list[str] = []
    for package in manifest.dependencies_packages:
        if package.optional:
            continue
        if not _NAME_RE.match(package.name):
            msg = f"Unsafe package name in the manifest: {package.name!r}"
            raise ValueError(msg)
        version = package.version
        if version is not None:
            version = version.strip()
            if not _SPEC_RE.match(version):
                msg = f"Unsupported version specifier for {package.name!r}: {version!r}"
                raise ValueError(msg)
            if version[0].isdigit():
                version = "==" + version
        requirements.append(f"{package.name}{version or ''}")
    relative = manifest.runtime.dependencies
    if relative is not None:
        path = (folder / relative).resolve()
        if not path.is_relative_to(folder.resolve()):
            msg = f"Requirements file escapes the plugin folder: {relative!r}"
            raise ValueError(msg)
        for line in path.read_text(encoding="utf-8").splitlines():
            entry = line.split("#", 1)[0].strip()
            if entry:
                requirements.append(entry)
    # Stable order and de-duplication make the marker idempotent.
    return tuple(dict.fromkeys(requirements))


def _parent_site_paths() -> tuple[str, ...]:
    """Import roots of the running Orbit interpreter (SDK source).

    A venv created from another venv only inherits the *base* interpreter's
    global site-packages, and an editable SDK install is itself declared by a
    ``.pth`` that a new interpreter will not process recursively. Listing both
    the site directories and the SDK namespace root makes ``orbit.sdk.host``
    importable in the satellite without copying or reinstalling the SDK.
    """
    candidates = [
        sysconfig.get_paths().get("purelib"),
        sysconfig.get_paths().get("platlib"),
    ]
    try:
        from orbit import sdk as _sdk

        if _sdk.__file__:
            # __file__ = <root>/orbit/sdk/__init__.py → namespace root is <root>.
            candidates.append(str(Path(_sdk.__file__).resolve().parents[2]))
    except ImportError:  # pragma: no cover - SDK always importable in the Core
        pass
    return tuple(dict.fromkeys(path for path in candidates if path))


def _link_sdk(venv_dir: Path) -> None:
    """Write the idempotent ``.pth`` link inside the plugin's venv only."""
    if os.name == "nt":  # pragma: no cover - Windows layout
        site_dir = venv_dir / "Lib" / "site-packages"
    else:
        lib = next((child for child in (venv_dir / "lib").glob("python*")), None)
        site_dir = lib / "site-packages" if lib is not None else venv_dir / "lib"
    site_dir.mkdir(parents=True, exist_ok=True)
    (site_dir / SDK_LINK_FILE).write_text("\n".join(_parent_site_paths()) + "\n", encoding="utf-8")


def _fingerprint(requirements: Sequence[str]) -> str:
    payload = json.dumps(
        {
            "python": sys.version.split()[0],
            "requirements": list(requirements),
            "sdk_paths": list(_parent_site_paths()),
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class SubprocessVenvPreparationStep:
    """Concrete implementation of :class:`VenvPreparationStep`."""

    def __init__(
        self,
        *,
        invoker: VenvInvoker | None = None,
        pip_timeout_seconds: float = DEFAULT_PIP_TIMEOUT_SECONDS,
        system_site_packages: bool = True,
    ) -> None:
        self._invoker: VenvInvoker = invoker if invoker is not None else _PipVenvInvoker()
        self._pip_timeout = pip_timeout_seconds
        self._system_site_packages = system_site_packages

    async def prepare(self, manifest: PluginManifest, folder: Path | None) -> VenvPreparationResult:
        """Create/feed the venv; safe to replay."""
        if folder is None:
            return VenvPreparationResult(
                wired=True,
                ok=False,
                message="Dedicated venv cannot be prepared without a plugin folder",
                cause="missing-plugin-folder",
            )
        return await asyncio.to_thread(self._prepare_sync, manifest, folder)

    def _prepare_sync(self, manifest: PluginManifest, folder: Path) -> VenvPreparationResult:
        orbit_dir = folder / ".orbit"
        venv_dir = orbit_dir / VENV_DIR_NAME
        state_path = orbit_dir / STATE_FILE
        try:
            requirements = _requirements(manifest, folder)
            fingerprint = _fingerprint(requirements)
            python = venv_python(venv_dir)
            if python.is_file() and state_path.is_file():
                state = json.loads(state_path.read_text(encoding="utf-8"))
                if state.get("fingerprint") == fingerprint:
                    return VenvPreparationResult(
                        wired=True,
                        ok=True,
                        venv_path=str(venv_dir),
                        python_path=str(python),
                        message="Dedicated venv unchanged (idempotent replay)",
                        reused=True,
                        fingerprint=fingerprint,
                    )
            orbit_dir.mkdir(parents=True, exist_ok=True)
            if not python.is_file():
                venv.EnvBuilder(
                    system_site_packages=self._system_site_packages,
                    with_pip=True,
                ).create(venv_dir)
                python = venv_python(venv_dir)
                if not python.is_file():  # pragma: no cover - platform failure
                    msg = f"The venv interpreter was not created at {python}"
                    raise RuntimeError(msg)
            # Rewritten whenever the fingerprint changes: an upgraded Orbit
            # environment may expose the SDK from a different site directory.
            _link_sdk(venv_dir)
            if requirements:
                self._invoker.install(python, requirements, self._pip_timeout)
            state_path.write_text(
                json.dumps(
                    {
                        "plugin_id": manifest.id,
                        "mode": manifest.runtime.mode,
                        "fingerprint": fingerprint,
                        "requirements": list(requirements),
                        "python": str(python),
                    },
                    indent=2,
                    sort_keys=True,
                ),
                encoding="utf-8",
            )
            return VenvPreparationResult(
                wired=True,
                ok=True,
                venv_path=str(venv_dir),
                python_path=str(python),
                message=f"Dedicated venv prepared with {len(requirements)} requirement(s)",
                reused=False,
                fingerprint=fingerprint,
            )
        except Exception as error:
            # Never leave a marker claiming a venv that was not fully fed.
            state_path.unlink(missing_ok=True)
            cause = " ".join(str(error).split())
            logger.error(
                "Venv preparation failed for plugin %r: %s",
                getattr(manifest, "id", "<unknown>"),
                cause,
            )
            return VenvPreparationResult(
                wired=True,
                ok=False,
                venv_path=str(venv_dir),
                message=f"Dedicated venv preparation failed: {cause}",
                cause=cause,
            )
