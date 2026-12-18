"""Unit tests for the installation-pipeline dependency verification (prompt
02-05 §8, arch. 08 §5, arch. 09 §5/RT-005, arch. 17 §6/SEC-005).

Scenarios: version-spec evaluation (PEP 440 subset, invalid spec refused),
RT-005 report on the shared environment (missing package, version
incompatible, optional package non-blocking, no declaration), and the
SEC-005 extension points (SharedEnvPackageInstaller refuses everything,
NullVenvPreparationStep reports explicitly).
"""

from __future__ import annotations

from typing import Any

import pytest

from orbit.core.manifest.model import PackageDependency, PluginManifest
from orbit.core.plugins.installation.dependencies import (
    DependencyConflict,
    DependencyReport,
    ImportlibMetadataIndex,
    NullVenvPreparationStep,
    SharedEnvDependencyChecker,
    SharedEnvPackageInstaller,
    evaluate_version_spec,
)


def _manifest_dict(**dependencies: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "apiVersion": 1,
        "id": "demo-plugin",
        "name": "Demo Plugin",
        "version": "1.0.0",
        "description": "Fake plugin for the dependency tests.",
        "orbit": {"min": "0.1.0"},
        "sdk": {"min": "0.1.0"},
        "entry": {"module": "plugin", "factory": "create_plugin"},
    }
    data.update(dependencies)
    return data


def _manifest(**dependencies: Any) -> PluginManifest:
    return PluginManifest.from_dict(_manifest_dict(**dependencies))


class FakeIndex:
    """In-memory PackageIndex (test double)."""

    def __init__(self, **versions: str | None) -> None:
        self._versions = versions

    def installed_version(self, package_name: str) -> str | None:
        return self._versions.get(package_name)


class TestEvaluateVersionSpec:
    @pytest.mark.parametrize(
        ("version", "spec", "expected"),
        [
            ("1.2.3", ">=1.0", True),
            ("1.2.3", ">=1.2.3", True),
            ("1.2.3", ">1.2.3", False),
            ("1.2.3", "<2.0", True),
            ("1.2.3", "<=1.2.3", True),
            ("1.2.3", "==1.2.3", True),
            ("1.2.3", "=1.2.3", True),
            ("1.2.3", "!=1.2.3", False),
            ("1.2.3", "~=1.0", True),
            ("1.2.3", ">=1.0,<2.0", True),
            ("1.2.3", ">=1.3,<2.0", False),
            ("1.2.3", "1.2.3", True),
            ("1.2.3", "", True),
            ("1.0", ">=1.0.1", False),
            ("1.10.0", ">=1.9", True),
            ("1.2", ">=1.10", False),
        ],
    )
    def test_satisfaction(self, version: str, spec: str, expected: bool) -> None:
        assert evaluate_version_spec(version, spec) is expected

    @pytest.mark.parametrize("spec", ["~>1.0", "===1.0", "1.0 +", ">= ", "=>1.0"])
    def test_invalid_spec_raises(self, spec: str) -> None:
        with pytest.raises(ValueError, match="Unsupported version requirement"):
            evaluate_version_spec("1.0.0", spec)


class TestSharedEnvDependencyChecker:
    def test_no_declaration_is_ok(self) -> None:
        report = SharedEnvDependencyChecker(FakeIndex()).check(_manifest())
        assert isinstance(report, DependencyReport)
        assert report.ok is True
        assert report.conflicts == ()
        assert report.packages_checked == ()
        assert report.warning == ""

    def test_satisfied_requirement_is_ok(self) -> None:
        manifest = _manifest(dependencies={"packages": [{"name": "pydantic", "version": ">=2.0"}]})
        report = SharedEnvDependencyChecker(FakeIndex(pydantic="2.10.0")).check(manifest)
        assert report.ok is True
        assert report.conflicts == ()
        assert report.packages_checked == ("pydantic",)

    def test_missing_package_blocks_with_an_explicit_report(self) -> None:
        manifest = _manifest(dependencies={"packages": [{"name": "left-pad", "version": ">=1.0"}]})
        report = SharedEnvDependencyChecker(FakeIndex()).check(manifest)
        assert report.ok is False
        conflict = report.conflicts[0]
        assert isinstance(conflict, DependencyConflict)
        assert conflict.kind == "missing"
        assert conflict.package == "left-pad"
        assert conflict.requirement == ">=1.0"
        assert conflict.installed_version is None
        assert conflict.plugin_id == "demo-plugin"
        assert conflict.blocking is True
        assert "RT-005" in report.warning
        assert "left-pad" in report.warning

    def test_incompatible_version_blocks_with_the_full_report(self) -> None:
        manifest = _manifest(dependencies={"packages": [{"name": "pydantic", "version": ">=999"}]})
        report = SharedEnvDependencyChecker(FakeIndex(pydantic="2.10.0")).check(manifest)
        assert report.ok is False
        conflict = report.conflicts[0]
        assert conflict.kind == "incompatible"
        assert conflict.package == "pydantic"
        assert conflict.requirement == ">=999"
        assert conflict.installed_version == "2.10.0"
        assert "version conflict" in report.warning
        assert "2.10.0" in report.warning

    def test_optional_missing_package_is_reported_without_blocking(self) -> None:
        manifest = _manifest(
            dependencies={
                "packages": [{"name": "nice-extra", "version": ">=1.0", "optional": True}]
            }
        )
        report = SharedEnvDependencyChecker(FakeIndex()).check(manifest)
        assert report.ok is True
        assert len(report.conflicts) == 1
        assert report.conflicts[0].kind == "missing"
        assert report.conflicts[0].blocking is False

    def test_optional_incompatible_package_does_not_block(self) -> None:
        manifest = _manifest(
            dependencies={"packages": [{"name": "pydantic", "version": ">=999", "optional": True}]}
        )
        report = SharedEnvDependencyChecker(FakeIndex(pydantic="2.10.0")).check(manifest)
        assert report.ok is True
        assert report.conflicts[0].blocking is False

    def test_invalid_spec_is_treated_as_unsatisfied_not_a_crash(self) -> None:
        manifest = _manifest(dependencies={"packages": [{"name": "pydantic", "version": "~>2.0"}]})
        report = SharedEnvDependencyChecker(FakeIndex(pydantic="2.10.0")).check(manifest)
        assert report.ok is False
        assert report.conflicts[0].kind == "incompatible"


class TestRealEnvironmentIntrospection:
    def test_importlib_index_reads_the_shared_environment(self) -> None:
        # pytest is installed in the environment running these tests.
        version = ImportlibMetadataIndex().installed_version("pytest")
        assert version is not None
        assert version != ""

    def test_importlib_index_unknown_package_is_none(self) -> None:
        assert ImportlibMetadataIndex().installed_version("definitely-not-installed") is None


class TestSec005ExtensionPoints:
    async def test_package_installer_refuses_everything(self) -> None:
        installer = SharedEnvPackageInstaller()
        installed, message = await installer.install(
            (PackageDependency(name="pydantic", version=">=2.0"),), plugin_id="demo-plugin"
        )
        assert installed is False
        assert "SEC-005" in message
        assert "phase 04" in message

    async def test_null_venv_step_reports_not_wired(self) -> None:
        result = await NullVenvPreparationStep().prepare(_manifest(), folder=None)
        assert result.wired is False
        assert result.venv_path is None
        assert "03-05" in result.message
