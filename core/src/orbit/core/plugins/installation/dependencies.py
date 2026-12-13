"""Dependency verification of the installation pipeline (prompt 02-05,
arch. 08 §5, arch. 09 §5, arch. 17 §6).

The dependency management is a **pipeline step**, not a Core component
(DEC-V05). This module implements the *in-process* half of arch. 08 §5:

- **verification only** (introspection, never installation): every package of
  ``dependencies.packages`` must be present in the shared environment with a
  version satisfying the manifest requirement;
- **RT-005**: an unsatisfied requirement — package absent, or version
  incompatible with what the environment already provides to the Core or to
  another plugin — **blocks the installation** with an explicit report
  (package, required version, installed version, concerned plugin);
- **SEC-005 / arch. 17 §6**: the effective installation of packages into the
  shared environment is a *user action* preceded by an explicit report; it
  belongs to the administration UI (phase 04). :class:`SharedEnvPackageInstaller`
  is the clearly identified extension point — it refuses everything in v1 and
  is **never called automatically** by the pipeline.

The *subprocess* half of the table (dedicated ``.orbit/venv/`` created and fed
from ``requirements.txt``/``dependencies.packages``) is implemented by
:class:`~orbit.core.plugins.installation.venv.SubprocessVenvPreparationStep`
and called by the installation pipeline for subprocess-mode plugins (prompt
03-05). :class:`NullVenvPreparationStep` remains the inert anchor used by
callers that deliberately wire no venv step; it reports the absence instead of
crashing.

Note on cross-plugin conflicts (RT-005 scope in v1): arch. 08 §5/§9 and
arch. 09 §5 read "conflict of versions with the Core *or another plugin*".
In v1 the verification compares the candidate's requirements against the
*effective content* of the shared environment (which already reflects what
the Core and the installed in-process plugins use): an incompatible version
present there blocks the installation. A forward-declaration check against
the manifests of the *other installed plugins* (two plugins demanding
incompatible versions of a package none of them uses yet) would require
reading the other folders' manifests — out of this prompt's scope, reported
as a documented limitation.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from importlib import metadata
from typing import Final, Protocol

from orbit.core.manifest.model import PackageDependency, PluginManifest, SemVer

__all__ = [
    "DependencyConflict",
    "DependencyReport",
    "ImportlibMetadataIndex",
    "NullVenvPreparationStep",
    "PackageIndex",
    "SharedEnvDependencyChecker",
    "SharedEnvPackageInstaller",
    "VenvPreparationResult",
    "VenvPreparationStep",
    "evaluate_version_spec",
]

logger = logging.getLogger("orbit.core.plugins.installation.dependencies")

#: Supported requirement operators of the manifest ``dependencies.packages``
#: ``version`` field (PEP 440 subset; the manifest examples use simple range
#: specs like ``">=2.5"``). ``~=``, a compatible-release spec, is treated as a
#: lower bound ``>=`` — documented simplification, adequate for the v1 checks.
_SPEC_OPERATORS: Final[re.Pattern[str]] = re.compile(r"^(==|!=|>=|<=|>|<|~=|=)\s*(.+)$")

#: Version operand shape: numeric segments, optionally followed by a
#: prerelease/build suffix (``1.0``, ``2.10.33``, ``1.0.0-alpha+001``).
_OPERAND_PATTERN: Final[re.Pattern[str]] = re.compile(r"^\d+(?:\.\d+)*(?:[-+].*)?$")

_KIND_MISSING: Final[str] = "missing"
_KIND_INCOMPATIBLE: Final[str] = "incompatible"


# --- Version spec evaluation (PEP 440 subset, documented) ----------------------


def _version_key(version: str) -> tuple[object, ...]:
    """Comparison key of a version string: numeric segments numerically,
    non-numeric segments after them, so ``1.0`` < ``1.0.1`` without a full
    PEP 440 implementation."""
    parts: list[object] = []
    for segment in version.strip().split("."):
        numeric = re.match(r"^(\d+)(.*)$", segment)
        if numeric is None:
            parts.append((1, segment))
        else:
            parts.append((0, int(numeric.group(1)), numeric.group(2)))
    return tuple(parts)


def _compare(left: str, right: str) -> int:
    left_key, right_key = _version_key(left), _version_key(right)
    return (left_key > right_key) - (left_key < right_key)


def evaluate_version_spec(version: str, spec: str) -> bool:
    """Whether ``version`` satisfies the requirement ``spec``.

    ``spec`` accepts a comma-separated list of ``==, !=, >=, <=, >, <, ~=``
    (and ``=`` as ``==``) constraints, or a bare version meaning equality.

    Raises:
        ValueError: ``spec`` is not a supported requirement expression.
    """
    text = spec.strip()
    if not text:
        return True
    for clause in text.split(","):
        clause = clause.strip()
        if not clause:
            continue
        match = _SPEC_OPERATORS.match(clause)
        if match is not None:
            operator, required = match.group(1), match.group(2).strip()
            if not required or _OPERAND_PATTERN.match(required) is None:
                msg = (
                    f"Unsupported version requirement {spec!r}: {required!r} is not "
                    "a valid version operand"
                )
                raise ValueError(msg)
        elif any(character in clause for character in "<>=!~"):
            # Contains comparison characters but no supported operator form.
            msg = (
                f"Unsupported version requirement {spec!r} (supported operators: "
                "==, !=, >=, <=, >, <, ~=; a bare version means equality)"
            )
            raise ValueError(msg)
        else:
            # Bare version: equality with a valid SemVer operand.
            try:
                SemVer.parse(clause)
            except ValueError as error:
                msg = (
                    f"Unsupported version requirement {spec!r}: {clause!r} is not "
                    "a valid version (supported operators: ==, !=, >=, <=, >, <, ~=; "
                    "a bare version means equality)"
                )
                raise ValueError(msg) from error
            operator, required = "==", clause
        order = _compare(version, required)
        if operator in ("==", "="):
            satisfied = order == 0
        elif operator == "!=":
            satisfied = order != 0
        elif operator == ">=":
            satisfied = order >= 0
        elif operator == "<=":
            satisfied = order <= 0
        elif operator == ">":
            satisfied = order > 0
        elif operator == "<":
            satisfied = order < 0
        else:  # "~=" — compatible release, treated as its lower bound
            satisfied = order >= 0
        if not satisfied:
            return False
    return True


# --- Environment introspection (verification only, never installation) --------


class PackageIndex(Protocol):
    """Read-only view of the shared environment (injection point for tests)."""

    def installed_version(self, package_name: str) -> str | None:
        """The installed version of ``package_name``, or ``None``."""
        ...


class ImportlibMetadataIndex:
    """Default :class:`PackageIndex` over :mod:`importlib.metadata` (stdlib
    introspection of the shared environment — read-only)."""

    def installed_version(self, package_name: str) -> str | None:
        try:
            return metadata.version(package_name)
        except metadata.PackageNotFoundError:
            return None


@dataclass(frozen=True)
class DependencyConflict:
    """One unsatisfied requirement of the RT-005 report (arch. 08 §5, §8).

    Attributes:
        package: The required package name.
        requirement: The manifest requirement (``None`` = any version).
        installed_version: Version present in the shared environment
            (``None`` = absent).
        plugin_id: The concerned plugin (the candidate installation).
        kind: ``missing`` (package absent) or ``incompatible`` (version
            conflict with the environment shared with the Core/other plugins).
        blocking: ``True`` for a required package; an *optional* package
            absence is reported but does not block (arch. 05 §3
            ``dependencies.packages[].optional``).
    """

    package: str
    requirement: str | None
    installed_version: str | None
    plugin_id: str
    kind: str
    blocking: bool

    def message(self) -> str:
        """Explicit, displayable conflict report (RT-005, I18N-001)."""
        if self.kind == _KIND_MISSING:
            return (
                f"Dependency verification failed (RT-005) for plugin "
                f"{self.plugin_id!r}: package {self.package!r} is missing from "
                f"the shared environment (required: {self.requirement or 'any'})"
            )
        return (
            f"Dependency verification failed (RT-005) for plugin "
            f"{self.plugin_id!r}: package {self.package!r} version conflict — "
            f"required {self.requirement!r}, installed {self.installed_version!r} "
            "in the shared environment (shared with the Core and the other "
            "in-process plugins)"
        )


@dataclass(frozen=True)
class DependencyReport:
    """Result of the shared-environment verification (arch. 08 §5).

    Attributes:
        ok: ``True`` when every blocking requirement is satisfied — the
            installation may proceed.
        conflicts: The unsatisfied requirements (blocking ones included).
        packages_checked: Names of the verified packages, sorted.
        warning: Human-readable summary for the installation report
            (empty when everything is satisfied).
    """

    ok: bool
    conflicts: tuple[DependencyConflict, ...] = ()
    packages_checked: tuple[str, ...] = ()
    warning: str = ""


class SharedEnvDependencyChecker:
    """Verify ``dependencies.packages`` against the shared environment
    (arch. 08 §5 in-process row, RT-005).

    The checker **never installs or modifies** anything: it introspects the
    environment through a :class:`PackageIndex` and reports. A required
    package absent or at an incompatible version blocks the installation;
    an absent *optional* package is reported without blocking.
    """

    def __init__(self, index: PackageIndex | None = None) -> None:
        self._index: PackageIndex = index if index is not None else ImportlibMetadataIndex()

    def check(self, manifest: PluginManifest) -> DependencyReport:
        """Verify every declared package of the manifest.

        Returns:
            The report; ``ok`` is ``False`` when at least one *required*
            package is missing or incompatible (RT-005 — the installation is
            blocked with this report).
        """
        conflicts: list[DependencyConflict] = []
        checked: list[str] = []
        for package in manifest.dependencies_packages:
            checked.append(package.name)
            requirement = package.version if package.version else None
            installed = self._index.installed_version(package.name)
            blocking = not package.optional
            if installed is None:
                conflicts.append(
                    DependencyConflict(
                        package=package.name,
                        requirement=requirement,
                        installed_version=None,
                        plugin_id=manifest.id,
                        kind=_KIND_MISSING,
                        blocking=blocking,
                    )
                )
                continue
            try:
                satisfied = (
                    True if requirement is None else evaluate_version_spec(installed, requirement)
                )
            except ValueError as error:
                logger.error("Plugin %r: %s", manifest.id, error)
                satisfied = False
            if not satisfied:
                conflicts.append(
                    DependencyConflict(
                        package=package.name,
                        requirement=requirement,
                        installed_version=installed,
                        plugin_id=manifest.id,
                        kind=_KIND_INCOMPATIBLE,
                        blocking=blocking,
                    )
                )
        blocking_conflicts = [conflict for conflict in conflicts if conflict.blocking]
        warning = "; ".join(conflict.message() for conflict in conflicts)
        return DependencyReport(
            ok=not blocking_conflicts,
            conflicts=tuple(conflicts),
            packages_checked=tuple(sorted(checked)),
            warning=warning,
        )


# --- SEC-005 extension point: package installation is a user action ----------


class SharedEnvPackageInstaller:
    """Extension point for installing packages into the shared environment
    (arch. 08 §5 in-process row, SEC-005, arch. 17 §6).

    Installing packages is an **explicit user action**, preceded by an
    explicit report of the packages to install and journaled in the audit
    log — it arrives with the administration UI (phase 04). Until then this
    step *refuses everything*: the pipeline never calls it automatically and
    an unsatisfied requirement simply blocks the installation (RT-005).
    """

    NOT_WIRED: Final[str] = (
        "Installing packages into the shared environment requires the explicit "
        "acceptation of the user after a prior report (SEC-005, arch. 17 §6): "
        "it is deferred to the administration UI (phase 04). The installation "
        "of the plugin is blocked instead (RT-005)."
    )

    async def install(
        self, packages: tuple[PackageDependency, ...], *, plugin_id: str
    ) -> tuple[bool, str]:
        """Refuse in v1 (never called automatically by the pipeline).

        Returns:
            ``(False, NOT_WIRED)`` — the caller keeps the installation blocked.
        """
        logger.warning(
            "Package installation refused for plugin %r (SEC-005): %s", plugin_id, self.NOT_WIRED
        )
        return False, self.NOT_WIRED


# --- Venv step anchor (subprocess mode — wired by prompt 03-05) ---------------


@dataclass(frozen=True)
class VenvPreparationResult:
    """Result of the venv preparation step (arch. 08 §5 subprocess row).

    Attributes:
        wired: ``False`` for the legacy anchor; ``True`` for the concrete
            :class:`~orbit.core.plugins.installation.venv.
            SubprocessVenvPreparationStep` wired by prompt 03-05.
        ok: Whether the venv is coherent and usable (``False`` is an explicit
            runtime failure the pipeline turns into ``InstalledInvalid``).
        venv_path: The prepared ``.orbit/venv/`` path.
        python_path: Interpreter of that venv, when prepared.
        message: Readable outcome (explicit cause on failure).
        cause: Structured cause of a failed preparation.
        reused: ``True`` when an idempotent replay changed nothing.
        fingerprint: SHA-256 of the requirements set the venv was fed with
            (OQ-04(b)/DEC-V22 installation traceability; ``None`` when the
            step does not compute one).
    """

    wired: bool
    ok: bool = True
    venv_path: str | None = None
    python_path: str | None = None
    message: str = ""
    cause: str | None = None
    reused: bool = False
    fingerprint: str | None = None


class VenvPreparationStep(Protocol):
    """The interfacing point of the venv creation step (arch. 08 §5).

    The pipeline calls it for subprocess-mode plugins only; the default is
    :class:`~orbit.core.plugins.installation.venv.SubprocessVenvPreparationStep`,
    with :class:`NullVenvPreparationStep` as the inert test anchor. The step
    must be idempotent and replayable."""

    async def prepare(self, manifest: PluginManifest, folder: object) -> VenvPreparationResult:
        """Prepare (create/feed) the dedicated venv of the plugin."""
        ...


class NullVenvPreparationStep:
    """Inert anchor for callers wiring no venv step: it reports the absence
    explicitly instead of crashing (kept for loader/pipeline diagnostics)."""

    NOT_WIRED: Final[str] = (
        "No dedicated-venv step is wired in this deployment (the default is "
        "the SubprocessVenvPreparationStep of prompt 03-05): the subprocess "
        "plugin cannot be activated without a prepared .orbit/venv/."
    )

    async def prepare(self, manifest: PluginManifest, folder: object) -> VenvPreparationResult:
        """Report the absence of a step (idempotent, no-op)."""
        logger.info(
            "Venv preparation skipped for plugin %r (no step wired)",
            manifest.id,
        )
        return VenvPreparationResult(
            wired=False,
            ok=False,
            venv_path=None,
            message=self.NOT_WIRED,
            cause="venv-step-not-wired",
        )
