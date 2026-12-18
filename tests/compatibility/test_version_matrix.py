"""Versioning and compatibility matrix (prompt 12-02, arch. 18 §3/§4/§6).

Each row of the cross-compatibility table of arch. 18 §3 has a named test
here (manifest-level) plus the grant-identity invariant COMPAT-003:

- ``orbit.min`` is inclusive, ``orbit.max`` is exclusive (MANIFEST-003);
- a newer/unknown ``apiVersion`` is refused with a readable message;
- ``sdk.min`` above the Core SDK is refused;
- a plugin without ``orbit.max`` stays compatible while ``apiVersion`` is
  recognised (MANIFEST-003);
- a grant for ``@1`` never covers ``@2`` (COMPAT-003): a new major is a new
  authorization.
"""

from __future__ import annotations

import tomllib
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from conftest import PermissionComponents, build_permission_stack, stop_permission_stack
from orbit.core.manifest.model import SemVer
from orbit.core.manifest.validation import ValidationControl, validate_manifest
from orbit.core.permissions.authorization import GrantRequest
from orbit.core.permissions.capabilities import CapabilityDefinition
from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.storage.core_db import LATEST_SCHEMA_VERSION, CoreDatabase
from orbit.core.storage.manager import StorageManager
from orbit.core.version import ORBIT_CORE_VERSION, ORBIT_SDK_VERSION
from orbit.sdk.deprecation import (
    DeprecatedApiRemovedError,
    DeprecationPolicyError,
    check_deprecation_window,
    deprecated,
)
from orbit.sdk.version import SDK_VERSION

pytestmark = [pytest.mark.unit, pytest.mark.compatibility]

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "examples" / "manifests"
MINIMAL_TEXT = (EXAMPLES_DIR / "minimal" / "orbit.plugin.yaml").read_text(encoding="utf-8")
FULL_TEXT = (EXAMPLES_DIR / "full" / "orbit.plugin.yaml").read_text(encoding="utf-8")

CORE_1_X = SemVer.parse("1.2.0")
SDK_1_X = SemVer.parse("1.2.0")


def _plugin_dir(tmp_path: Path, text: str, *, name: str = "plugin") -> Path:
    folder = tmp_path / name
    folder.mkdir()
    (folder / "orbit.plugin.yaml").write_text(text, encoding="utf-8")
    (folder / "plugin.py").write_text("def create_plugin():\n    return None\n", encoding="utf-8")
    return folder


def _validate(folder: Path, *, core: SemVer = CORE_1_X, sdk: SemVer = SDK_1_X) -> Any:
    return validate_manifest(folder, core_version=core, sdk_version=sdk)


def test_orbit_min_bound_is_inclusive(tmp_path: Path) -> None:
    folder = _plugin_dir(tmp_path, MINIMAL_TEXT)  # orbit.min 1.0.0
    result = _validate(folder, core=SemVer.parse("1.0.0"))
    assert result.ok, result.issues


def test_orbit_min_above_the_core_is_refused_with_the_required_version(
    tmp_path: Path,
) -> None:
    folder = _plugin_dir(tmp_path, MINIMAL_TEXT)  # orbit.min 1.0.0
    result = _validate(folder, core=SemVer.parse("0.9.0"))
    assert not result.ok
    issue = result.issues[0]
    assert issue.control is ValidationControl.COMPATIBILITY
    assert issue.field == "orbit.min"
    assert "requires Orbit >= 1.0.0" in issue.message
    assert "0.9.0" in issue.message  # the current version is named (arch. 18 §4)


def test_orbit_max_bound_is_exclusive(tmp_path: Path) -> None:
    bounded = MINIMAL_TEXT.replace('  min: "1.0.0"\n', '  min: "1.0.0"\n  max: "2.0.0"\n', 1)
    folder = _plugin_dir(tmp_path, bounded, name="bounded")
    at_bound = _validate(folder, core=SemVer.parse("2.0.0"))
    assert not at_bound.ok
    assert at_bound.issues[0].field == "orbit.max"
    assert "exclusive" in at_bound.issues[0].message
    assert _validate(folder, core=SemVer.parse("1.9.9")).ok


def test_api_version_newer_than_supported_is_refused_with_a_readable_message(
    tmp_path: Path,
) -> None:
    text = (EXAMPLES_DIR / "invalid" / "api-version-2" / "orbit.plugin.yaml").read_text()
    result = _validate(_plugin_dir(tmp_path, text))
    assert not result.ok
    issue = result.issues[0]
    assert issue.field == "apiVersion"
    assert "newer than the highest version supported" in issue.message
    assert "2" in issue.message and "1" in issue.message


def test_unknown_lower_api_version_is_refused(tmp_path: Path) -> None:
    text = MINIMAL_TEXT.replace("apiVersion: 1", "apiVersion: 0")
    result = _validate(_plugin_dir(tmp_path, text))
    assert not result.ok
    assert result.issues[0].field == "apiVersion"
    assert "Unsupported manifest apiVersion" in result.issues[0].message


def test_sdk_min_above_the_core_sdk_is_refused(tmp_path: Path) -> None:
    folder = _plugin_dir(tmp_path, FULL_TEXT, name="sdk-too-new")  # sdk.min 1.2.0
    result = _validate(folder, sdk=SemVer.parse("1.0.0"))
    assert not result.ok
    issue = result.issues[0]
    assert issue.control is ValidationControl.COMPATIBILITY
    assert issue.field == "sdk.min"
    assert "requires Orbit SDK >= 1.2.0" in issue.message


def test_no_orbit_max_is_compatible_while_api_version_is_recognized(
    tmp_path: Path,
) -> None:
    """MANIFEST-003 / arch. 18 §3: without ``orbit.max`` the plugin is
    compatible on any Core that still reads its ``apiVersion``."""
    folder = _plugin_dir(tmp_path, MINIMAL_TEXT, name="unbounded")
    assert _validate(folder, core=SemVer.parse("9.9.9")).ok


# --- COMPAT-003: a grant is per major version -----------------------------------


@pytest.fixture
async def permissions(tmp_path: Path) -> AsyncIterator[PermissionComponents]:
    storage = StorageManager(tmp_path / "home")
    await storage.start()
    stack = await build_permission_stack(storage)
    try:
        yield stack
    finally:
        await stop_permission_stack(stack)
        await storage.stop()


def test_grant_for_one_major_never_covers_the_next(
    permissions: PermissionComponents,
) -> None:
    """COMPAT-003 (arch. 18 §2.2): moving from ``@1`` to ``@2`` requires a
    new authorization, by design."""
    v1 = parse_capability_ref("generic:github-connector:pr-feed@1")
    v2 = parse_capability_ref("generic:github-connector:pr-feed@2")
    permissions.authorization.grant(
        GrantRequest(consumer="plugin:ci-monitor", capability=v1, granted_by="user")
    )
    assert permissions.authorization.list(capability=str(v1))
    assert permissions.authorization.list(capability=str(v2)) == []
    # The decision follows the same rule: @1 is authorized, @2 is not.
    assert permissions.manager.check("plugin:ci-monitor", v1).allowed is True
    assert permissions.manager.check("plugin:ci-monitor", v2).allowed is False


# --- 12-04: SemVer of every Core-owned artifact --------------------------------


def test_core_and_sdk_versions_are_semver_and_match_the_packaging() -> None:
    """COMPAT-004 (arch. 18 §1): every version is SemVer 2.0.0 and the
    constants are read from the packaging metadata (single source of truth)."""
    root = Path(__file__).resolve().parents[2]
    core_project = tomllib.loads((root / "core" / "pyproject.toml").read_text(encoding="utf-8"))
    sdk_project = tomllib.loads((root / "sdk" / "pyproject.toml").read_text(encoding="utf-8"))

    assert SemVer.parse(ORBIT_CORE_VERSION) == SemVer.parse(core_project["project"]["version"])
    assert SemVer.parse(ORBIT_SDK_VERSION) == SemVer.parse(sdk_project["project"]["version"])
    assert SemVer.parse(SDK_VERSION) == SemVer.parse(ORBIT_SDK_VERSION)


# --- 12-04 §5.2: exact Core <-> plugin matrix (MANIFEST-003) -------------------


def _bounded(tmp_path: Path, *, minimum: str = "1.0.0", maximum: str | None) -> Path:
    text = MINIMAL_TEXT.replace('  min: "1.0.0"\n', f'  min: "{minimum}"\n', 1)
    if maximum is not None:
        text = text.replace(f'  min: "{minimum}"\n', f'  min: "{minimum}"\n  max: "{maximum}"\n', 1)
    return _plugin_dir(tmp_path, text, name=f"bounded-{minimum}-{maximum}")


@pytest.mark.parametrize(
    ("core", "maximum", "compatible"),
    [
        # orbit.max is EXCLUSIVE:  core < max  -> compatible
        ("1.2.0", "1.3.0", True),
        # core == max -> incompatible (the bound is excluded)
        ("1.2.0", "1.2.0", False),
        # core > max -> incompatible
        ("1.2.0", "1.1.0", False),
    ],
)
def test_orbit_max_matrix(tmp_path: Path, core: str, maximum: str, compatible: bool) -> None:
    """The exact bounds established by MANIFEST-003 / arch. 18 §3.

    The prompt's wording contains two contradictory bullets ("max = Core →
    compatible" and "max = Core → incompatible"; "max = Core - 0.1 →
    compatible"). The validated rule is ``orbit.min <= Core < orbit.max``:
    only ``max > Core`` is compatible. The matrix is documented in the
    12-04 report.
    """
    folder = _bounded(tmp_path, maximum=maximum)
    result = _validate(folder, core=SemVer.parse(core))
    assert result.ok is compatible, result.issues
    if not compatible:
        assert result.issues[0].field in {"orbit.max", "orbit.min"}


def test_a_core_update_can_make_a_plugin_compatible(tmp_path: Path) -> None:
    """12-04 §5.6: a plugin requiring a newer Core is refused, then accepted
    once the Core is updated to the required version (``orbit.min`` inclusive)."""
    folder = _bounded(tmp_path, minimum="0.2.0", maximum=None)
    before = _validate(folder, core=SemVer.parse("0.1.0"))
    assert not before.ok
    assert before.issues[0].field == "orbit.min"
    after = _validate(folder, core=SemVer.parse("0.2.0"))
    assert after.ok, after.issues


# --- 12-04 §5.4: capability major versions are distinct identities -------------


async def test_major_versions_coexist_and_are_discovered_separately(
    permissions: PermissionComponents,
) -> None:
    """COMPAT-001/003: ``@1`` and ``@2`` are two entities; a grant on ``@1``
    never authorizes ``@2``."""
    for version in ("1.0.0", "2.0.0"):
        permissions.capabilities.register(
            provider_id="github-connector",
            definition=CapabilityDefinition(
                kind="generic",
                name="pr-feed",
                version=version,
                description=f"PR feed v{version}",
            ),
        )
    records = permissions.capabilities.list(kind="generic", provider="github-connector")
    assert {record.ref.major for record in records} == {1, 2}
    assert {str(record.ref) for record in records} == {
        "generic:github-connector:pr-feed@1",
        "generic:github-connector:pr-feed@2",
    }

    v1 = parse_capability_ref("generic:github-connector:pr-feed@1")
    v2 = parse_capability_ref("generic:github-connector:pr-feed@2")
    permissions.authorization.grant(
        GrantRequest(consumer="plugin:ci-monitor", capability=v1, granted_by="user")
    )
    assert permissions.manager.check("plugin:ci-monitor", v1).allowed is True
    assert permissions.manager.check("plugin:ci-monitor", v2).allowed is False


# --- 12-04 §5.3: SDK deprecation policy (SDK-005) ------------------------------


def test_deprecated_api_warns_and_stays_functional() -> None:
    @deprecated(deprecated_in="1.9.0", removed_in="1.13.0", alternative="new_call")
    def old_call(value: int) -> int:
        return value + 1

    with pytest.warns(DeprecationWarning, match=r"deprecated since SDK 1\.9\.0"):
        assert old_call(1) == 2


def test_deprecation_window_requires_two_minors() -> None:
    check_deprecation_window(deprecated_in="1.0.0", removed_in="1.2.0")
    check_deprecation_window(deprecated_in="1.2.0", removed_in="2.0.0")
    with pytest.raises(DeprecationPolicyError):
        check_deprecation_window(deprecated_in="1.0.0", removed_in="1.1.0")


def test_api_fails_once_its_removal_version_is_reached(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """12-04 §5.6: at the removal version the plugin fails at load instead of
    silently using an API that no longer exists."""
    import orbit.sdk.deprecation as deprecation

    @deprecated(deprecated_in="1.0.0", removed_in="2.0.0")
    def old_call() -> str:
        return "still here"

    monkeypatch.setattr(deprecation, "SDK_VERSION", "2.0.0")
    with pytest.raises(DeprecatedApiRemovedError):
        old_call()


# --- 12-04 §5.5: versioned migrations with a pre-migration backup --------------


def test_internal_database_migrations_are_versioned_and_backed_up(tmp_path: Path) -> None:
    db_path = tmp_path / "data" / "core" / "orbit.db"
    db_path.parent.mkdir(parents=True)
    backups = tmp_path / "backups"
    old = CoreDatabase.open(db_path, backups_dir=backups, target_version=1)
    assert old.schema_version == 1
    old.close()

    migrated = CoreDatabase.open(db_path, backups_dir=backups)
    try:
        assert migrated.schema_version == LATEST_SCHEMA_VERSION
        saved = list((backups / "core").glob("orbit-pre-migration-v1-to-v*.db"))
        assert len(saved) == 1
    finally:
        migrated.close()
