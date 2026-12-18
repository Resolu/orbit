"""Unit tests of the native tool catalog and its configuration
(prompt 06-02 §5 tasks 2, 4 and 7).

- the exact inventory matches the declared v1 perimeter (OQ-09/DEC-V27:
  **ni plus, ni moins** — the catalog guard raises on any drift);
- every tool: canonical ``tool:core:<name>@1`` reference shape, a
  mandatory input schema (TOOL-001), a declared risk, honest descriptions
  (the file tools state the ARCH-007 limit);
- the ``[tools]`` configuration section: defaults, safe-list validation,
  absolute-path validation, retrocompatibility of the TOML writer
  (prompt 04-11 — the atomic writer must round-trip the new section).
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from orbit.core.config.schema import (
    DEFAULT_SAFE_NATIVE_TOOLS,
    ToolsConfig,
)
from orbit.core.config.writer import config_to_toml
from orbit.core.storage.manager import StorageManager
from orbit.core.tools.native.catalog import (
    NATIVE_TOOL_NAMES,
    build_native_catalog,
    build_native_sandbox,
)
from orbit.core.tools.native.system_tools import SYSTEM_INFO_FIELDS
from orbit.core.tools.registry import ToolRegistry

pytestmark = pytest.mark.unit


@pytest.fixture(name="catalog")
def _catalog() -> list[Any]:
    return build_native_catalog(build_native_sandbox(data_root=Path("/tmp/orbit-data")))


def test_the_catalog_matches_the_declared_v1_inventory(catalog: list[Any]) -> None:
    """OQ-09/DEC-V27: the exact perimeter is pinned — adding or removing a
    tool without updating ``NATIVE_TOOL_NAMES`` (and the decisions journal)
    fails here."""
    names = tuple(tool.definition.name for tool in catalog)
    assert names == NATIVE_TOOL_NAMES
    # No command execution, nothing outside the tranching.
    assert "command.exec" not in names
    assert all(not name.startswith(("email.", "search.", "llm.")) for name in names)


def test_every_tool_declares_the_standard_contract(catalog: list[Any]) -> None:
    for tool in catalog:
        definition = tool.definition
        assert definition.input_schema, f"{definition.name} lacks its input schema (TOOL-001)"
        assert definition.risk in ("safe", "effectful", "dangerous")
        assert definition.description.strip()
        assert definition.timeout_default > 0
        assert callable(tool.handler)


def test_effectful_native_tools_are_audited_safe_tools_are_not(catalog: list[Any]) -> None:
    """TOOL-002 applied at declaration time: every effectful native tool is
    audited; the safe data/time/system tools are not (a read-only transform
    journals nothing in the tool ledger — its authorization decision is
    still audited by the PermissionManager)."""
    for tool in catalog:
        if tool.definition.risk == "effectful":
            assert tool.definition.audited is True, tool.definition.name
        else:
            assert tool.definition.audited is False, tool.definition.name


def test_no_native_tool_is_dangerous_in_v1(catalog: list[Any]) -> None:
    """DEC-V27: no command execution in v1 — and no file/archive operation
    writes outside the sandbox, so no ``dangerous`` tool exists at all
    (``dangerous`` is reserved for system-level operations)."""
    assert all(tool.definition.risk != "dangerous" for tool in catalog)


def test_file_tool_descriptions_state_the_honest_limit(catalog: list[Any]) -> None:
    """ARCH-007 vigilance (prompt §12): the descriptions shown in the
    authorization screens must not promise an OS sandbox."""
    for tool in catalog:
        if tool.definition.name.startswith(("file.", "archive.")):
            assert "ARCH-007" in tool.definition.description, tool.definition.name
            assert "confines" in tool.definition.description, tool.definition.name


def test_the_catalog_declares_the_default_safe_list_of_the_journal_orientation() -> None:
    """The default safe list follows the documented orientation (arch. 12
    §3 "ex. horloge, JSON"): clock and JSON only — CSV, XML and
    system.info deliberately require a per-consumer activation."""
    assert set(DEFAULT_SAFE_NATIVE_TOOLS) == {
        "time.now",
        "time.convert",
        "json.parse",
        "json.serialize",
        "json.query",
    }
    assert "csv.parse" not in DEFAULT_SAFE_NATIVE_TOOLS
    assert "system.info" not in DEFAULT_SAFE_NATIVE_TOOLS


def test_system_info_exposes_exactly_the_declared_fields() -> None:
    """Arch. 17 §4: the field list is the disclosure contract — no
    hostname, no environment, no paths."""
    assert SYSTEM_INFO_FIELDS == (
        "python_version",
        "python_implementation",
        "platform_system",
        "platform_release",
        "platform_machine",
        "cpu_count",
        "orbit_core_version",
        "orbit_sdk_version",
    )


# ------------------------------------------------------------- [tools] ---


def test_tools_section_defaults() -> None:
    config = ToolsConfig()
    assert config.safe_native_tools == list(DEFAULT_SAFE_NATIVE_TOOLS)
    assert config.allowed_extra_dirs == []


def test_safe_native_tools_entries_are_validated() -> None:
    with pytest.raises(ValidationError, match="safe_native_tools"):
        ToolsConfig.model_validate({"safe_native_tools": ["Not A Name"]})


def test_allowed_extra_dirs_must_be_absolute() -> None:
    with pytest.raises(ValidationError, match="absolute"):
        ToolsConfig.model_validate({"allowed_extra_dirs": ["relative/dir"]})
    config = ToolsConfig.model_validate({"allowed_extra_dirs": ["/srv/exports"]})
    assert config.allowed_extra_dirs == ["/srv/exports"]


def test_unknown_tools_field_is_refused() -> None:
    with pytest.raises(ValidationError, match="extra_forbidden"):
        ToolsConfig.model_validate({"http_proxy": "http://127.0.0.1:3128"})


def test_the_toml_writer_round_trips_the_tools_section() -> None:
    """Prompt 04-11 compatibility: the atomic TOML writer serialises the
    new section and ``tomllib`` reads it back identically (the settings
    save path PUTs what GET gave it)."""
    from orbit.core.config.schema import OrbitConfig

    config = OrbitConfig.model_validate(
        {
            "tools": {
                "safe_native_tools": ["time.now"],
                "allowed_extra_dirs": ["/srv/exports", "/srv/other"],
            }
        }
    )
    text = config_to_toml(config)
    parsed = tomllib.loads(text)
    assert parsed["tools"]["safe_native_tools"] == ["time.now"]
    assert parsed["tools"]["allowed_extra_dirs"] == ["/srv/exports", "/srv/other"]
    assert OrbitConfig.model_validate(parsed) == config


def test_a_config_file_without_the_tools_section_stays_valid() -> None:
    """Retrocompatibility: every existing ``orbit.toml`` (no ``[tools]``)
    keeps loading with the schema defaults."""
    from orbit.core.config.schema import OrbitConfig

    config = OrbitConfig.model_validate(
        {"schema_version": 1, "server": {"port": 8420}, "logs": {"level": "info"}}
    )
    assert config.tools.safe_native_tools == list(DEFAULT_SAFE_NATIVE_TOOLS)
    assert config.tools.allowed_extra_dirs == []


async def test_tool_registry_rejects_a_native_definition_without_schema(tmp_path: Path) -> None:
    """TOOL-001 at the storage boundary: the registry (06-01) already
    refuses a tool without an input schema — pinned here for the native
    path too (defense in depth)."""
    from orbit.core.permissions.refs import CapabilityRef
    from orbit.core.tools.models import ToolMetadata, ToolRegistryError, ToolRisk

    storage = StorageManager(tmp_path)
    await storage.start()
    try:
        metadata = ToolMetadata(
            ref=CapabilityRef.from_parts("tool", "core", "broken", 1),
            provider_id="core",
            version="1.0.0",
            description="broken",
            input_schema={},
            output_schema={},
            idempotent=False,
            risk=ToolRisk.SAFE,
            audited=False,
            timeout_default=10.0,
        )
        registry = ToolRegistry(storage)
        with pytest.raises(ToolRegistryError, match="TOOL-001"):
            registry.register(metadata)
    finally:
        await storage.stop()
