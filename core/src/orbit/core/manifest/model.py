"""Typed model of the validated plugin manifest (prompt 02-01, arch. 05).

:class:`PluginManifest` is instantiated **after** the JSON Schema validation
succeeded (DEC-P03) and is immutable (frozen pydantic model). Versions are
exposed as :class:`SemVer` objects implementing the precedence rules of
SemVer 2.0.0 (DEC-P10): prerelease identifiers, numeric-before-alphanumeric
comparison, build metadata ignored by precedence.

Field names follow the snake_case conversion of the manifest keys; nested
declarations (dependencies, capabilities, UI, runtime) are small frozen
models documented against arch. 05 §3.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import total_ordering
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, model_validator

__all__ = [
    "CapabilityDeclaration",
    "NavigationItem",
    "NotificationDeclaration",
    "PackageDependency",
    "PluginManifest",
    "RuntimeOptions",
    "SemVer",
    "SystemDependency",
    "UiDeclaration",
    "WebViewDeclaration",
]

# --- SemVer 2.0.0 (DEC-P10, arch. 18 §1) ------------------------------------

_SEMVER_RE = re.compile(
    r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-((?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
    r"(?:\.(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*))*))?"
    r"(?:\+([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$"
)


@total_ordering
@dataclass(frozen=True, eq=False)
class SemVer:
    """Immutable SemVer 2.0.0 version with spec-compliant precedence.

    Precedence (SemVer 2.0.0 §11): major/minor/patch numerically, then a
    version without prerelease is **greater** than one with a prerelease,
    prerelease identifiers compare left to right with numeric identifiers
    lower than alphanumeric ones, and build metadata is ignored.
    """

    major: int
    minor: int
    patch: int
    prerelease: tuple[str | int, ...] = ()
    build: str | None = None

    @classmethod
    def parse(cls, text: str) -> SemVer:
        """Parse a strict SemVer 2.0.0 string.

        Raises:
            ValueError: ``text`` is not a valid SemVer 2.0.0 version.
        """
        match = _SEMVER_RE.match(text)
        if match is None:
            msg = f"Invalid SemVer 2.0.0 version: {text!r}"
            raise ValueError(msg)
        major, minor, patch, prerelease, build = match.groups()
        pre: tuple[str | int, ...] = ()
        if prerelease:
            pre = tuple(
                int(identifier) if identifier.isdigit() else identifier
                for identifier in prerelease.split(".")
            )
        return cls(int(major), int(minor), int(patch), pre, build)

    @property
    def _precedence_key(self) -> tuple[int, int, int, int, tuple[tuple[int, int, str], ...]]:
        """Total-order key implementing SemVer precedence (build ignored)."""
        identifiers: list[tuple[int, int, str]] = []
        for identifier in self.prerelease:
            if isinstance(identifier, int):
                # Numeric identifiers compare numerically and are lower.
                identifiers.append((0, identifier, ""))
            else:
                identifiers.append((1, 0, str(identifier)))
        release_rank = 1 if not self.prerelease else 0
        return (self.major, self.minor, self.patch, release_rank, tuple(identifiers))

    def __str__(self) -> str:
        version = f"{self.major}.{self.minor}.{self.patch}"
        if self.prerelease:
            version += "-" + ".".join(str(part) for part in self.prerelease)
        if self.build is not None:
            version += f"+{self.build}"
        return version

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, SemVer):
            return NotImplemented
        return self._precedence_key == other._precedence_key

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, SemVer):
            return NotImplemented
        return self._precedence_key < other._precedence_key

    def __hash__(self) -> int:
        return hash(self._precedence_key)


# --- Manifest model (arch. 05 §3) -------------------------------------------


class _FrozenModel(BaseModel):
    """Common configuration: immutable, no extra field (schema already
    enforced ``additionalProperties: false``)."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class PackageDependency(_FrozenModel):
    """A pip package declared under ``dependencies.packages``."""

    name: str
    version: str | None = None
    optional: bool = False


class SystemDependency(_FrozenModel):
    """An external binary declared under ``dependencies.system``
    (informational, not verified automatically in v1 — arch. 19)."""

    name: str
    reason: str | None = None


class RuntimeOptions(_FrozenModel):
    """Execution options (``runtime``, arch. 09)."""

    mode: Literal["in-process", "subprocess"] = "in-process"
    cpu_heavy: bool = False
    python: str | None = None
    dependencies: str | None = None


class CapabilityDeclaration(_FrozenModel):
    """A capability declared in ``capabilities[]`` (arch. 04 §5, arch. 11 §2)."""

    kind: Literal["api", "tool", "mcp", "generic"]
    name: str
    version: str | None = None
    description: str | None = None
    input_schema: str | None = None  # manifest key: inputSchema
    contract: str | None = None


class WebViewDeclaration(_FrozenModel):
    """Web-mode parameters of one navigation entry (15-01 §3.2, 15-02).

    ``entry`` is relative to ``assets``, itself relative to the plugin
    directory. Metadata only: no asset content, ticket or token.
    """

    entry: str
    assets: str = "web"
    bridge: tuple[str, ...] = ()
    bridge_version: str = "1"
    title: str | None = None


class NavigationItem(_FrozenModel):
    """A view navigation entry (``ui.navigation[]``, UI-EVOL-03).

    ``renderer`` selects the rendering mode (15-02, WEB-001): ``declarative``
    (default, ``orbit.view/N`` descriptor) or ``web`` (plugin-owned assets in
    a sandboxed iframe). ``web`` is required exactly when ``renderer`` is
    ``web`` and forbidden otherwise (WEB-005).
    """

    id: str
    label: str
    icon: str | None = None
    section: str | None = None
    route: str
    permission: str | None = None
    title: str | None = None
    description: str | None = None
    shortcuts: tuple[str, ...] = ()
    renderer: Literal["declarative", "web"] = "declarative"
    web: WebViewDeclaration | None = None

    @model_validator(mode="after")
    def _check_renderer_declaration(self) -> NavigationItem:
        if self.renderer == "web" and self.web is None:
            raise ValueError(
                f"View {self.id!r}: renderer is 'web' but no web declaration is present (WEB-005)"
            )
        if self.renderer != "web" and self.web is not None:
            raise ValueError(
                f"View {self.id!r}: a web declaration is only allowed when renderer "
                "is 'web' (WEB-005)"
            )
        return self


class NotificationDeclaration(_FrozenModel):
    """A notification declaration (``ui.notifications[]``, UI-EVOL-03): its
    ``targets`` are the only routes its notifications may open (CUI-1317)."""

    id: str
    targets: tuple[str, ...]


class UiDeclaration(_FrozenModel):
    """The ``ui`` section: views exposed by the plugin to the Core UI."""

    version: SemVer | None = None
    entry: str | None = None
    navigation: tuple[NavigationItem, ...] = ()
    notifications: tuple[NotificationDeclaration, ...] = ()


class PluginManifest(_FrozenModel):
    """Immutable, normalised view of a validated ``orbit.plugin.yaml``.

    Instantiate only through :meth:`from_dict` after the manifest passed the
    five validation controls; the JSON Schema guarantees the shape and the
    formats, this model guarantees the types (versions as :class:`SemVer`).
    """

    # Identity
    api_version: int  # manifest key: apiVersion
    id: str
    name: str
    version: SemVer
    description: str
    author: str | None = None
    homepage: str | None = None
    license: str | None = None

    # Compatibility
    orbit_min: SemVer  # manifest key: orbit.min
    orbit_max: SemVer | None = None  # manifest key: orbit.max (exclusive)
    sdk_min: SemVer  # manifest key: sdk.min

    # Entry point
    entry_module: str  # manifest key: entry.module
    entry_factory: str  # manifest key: entry.factory

    # Execution
    runtime: RuntimeOptions = RuntimeOptions()

    # Dependencies
    dependencies_python: str | None = None  # manifest key: dependencies.python
    dependencies_packages: tuple[PackageDependency, ...] = ()
    dependencies_system: tuple[SystemDependency, ...] = ()

    # Permissions (facultative, non-restrictive — DEC-V11)
    recommended_permissions: tuple[str, ...] = ()  # permissions.recommended

    # Exposed capabilities
    capabilities: tuple[CapabilityDeclaration, ...] = ()

    # UI
    ui: UiDeclaration | None = None

    # Configuration
    config_schema_path: str | None = None  # manifest key: config.schema
    config_defaults: dict[str, Any] | None = None  # manifest key: config.defaults

    # Recommended tools (informational)
    recommended_tools: tuple[str, ...] = ()  # recommends.tools

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> PluginManifest:
        """Build a manifest from schema-validated, normalised manifest data.

        Raises:
            ValueError: A version string is not a valid SemVer 2.0.0 version
                (should not happen after the schema validation).
        """
        orbit = data.get("orbit", {})
        sdk = data.get("sdk", {})
        entry = data.get("entry", {})
        runtime = data.get("runtime") or {}
        dependencies = data.get("dependencies") or {}
        permissions = data.get("permissions") or {}
        ui = data.get("ui") or {}
        config = data.get("config") or {}
        recommends = data.get("recommends") or {}

        capabilities = tuple(
            CapabilityDeclaration(
                kind=capability["kind"],
                name=capability["name"],
                version=capability.get("version"),
                description=capability.get("description"),
                input_schema=capability.get("inputSchema"),
                contract=capability.get("contract"),
            )
            for capability in data.get("capabilities", [])
        )

        navigation = tuple(
            NavigationItem(
                id=item["id"],
                label=item["label"],
                icon=item.get("icon"),
                section=item.get("section"),
                route=item["route"],
                permission=item.get("permission"),
                title=item.get("title"),
                description=item.get("description"),
                shortcuts=tuple(item.get("shortcuts", ())),
                renderer=item.get("renderer", "declarative"),
                web=(
                    WebViewDeclaration(
                        entry=item["web"]["entry"],
                        assets=item["web"].get("assets", "web"),
                        bridge=tuple(item["web"].get("bridge", ())),
                        bridge_version=str(item["web"].get("bridge_version", "1")),
                        title=item["web"].get("title"),
                    )
                    if item.get("web") is not None
                    else None
                ),
            )
            for item in ui.get("navigation", [])
        )
        notifications = tuple(
            NotificationDeclaration(id=note["id"], targets=tuple(note["targets"]))
            for note in ui.get("notifications", [])
        )

        return cls(
            api_version=data["apiVersion"],
            id=data["id"],
            name=data["name"],
            version=SemVer.parse(data["version"]),
            description=data["description"],
            author=data.get("author"),
            homepage=data.get("homepage"),
            license=data.get("license"),
            orbit_min=SemVer.parse(orbit["min"]),
            orbit_max=(SemVer.parse(orbit["max"]) if orbit.get("max") is not None else None),
            sdk_min=SemVer.parse(sdk["min"]),
            entry_module=entry["module"],
            entry_factory=entry["factory"],
            runtime=RuntimeOptions(
                mode=runtime.get("mode", "in-process"),
                cpu_heavy=runtime.get("cpu_heavy", False),
                python=runtime.get("python"),
                dependencies=runtime.get("dependencies"),
            ),
            dependencies_python=dependencies.get("python"),
            dependencies_packages=tuple(
                PackageDependency(
                    name=package["name"],
                    version=package.get("version"),
                    optional=package.get("optional", False),
                )
                for package in dependencies.get("packages", [])
            ),
            dependencies_system=tuple(
                SystemDependency(name=binary["name"], reason=binary.get("reason"))
                for binary in dependencies.get("system", [])
            ),
            recommended_permissions=tuple(permissions.get("recommended", [])),
            capabilities=capabilities,
            ui=UiDeclaration(
                version=SemVer.parse(ui["version"]) if ui.get("version") else None,
                entry=ui.get("entry"),
                navigation=navigation,
                notifications=notifications,
            )
            if ui
            else None,
            config_schema_path=config.get("schema"),
            config_defaults=config.get("defaults"),
            recommended_tools=tuple(recommends.get("tools", [])),
        )
