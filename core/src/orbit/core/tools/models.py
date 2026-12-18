"""Value objects of the tool system (prompt 06-01, arch. 14 §2/§3).

A tool is a capability of kind ``tool`` in the three-registry model
(arch. 11): the canonical reference is ``tool:<provider>:<name>@<major>``.
The generic :class:`~orbit.core.permissions.capabilities.CapabilityRegistry`
remains the single truth for the declared contract and the availability;
:class:`ToolMetadata` adds the tool-specific fields of arch. 14 §2 that the
generic capability record does not carry (risk, forced audit, default
timeout).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from orbit.core.permissions.refs import CapabilityRef

__all__ = [
    "ToolMetadata",
    "ToolRecord",
    "ToolRegistryError",
    "ToolRisk",
]


class ToolRisk(StrEnum):
    """Risk level of a tool (arch. 14 §2).

    ``dangerous`` forces the audit (TOOL-002) and an explicit per-consumer
    authorization: the Core never relaxes either.
    """

    SAFE = "safe"
    EFFECTFUL = "effectful"
    DANGEROUS = "dangerous"


class ToolRegistryError(RuntimeError):
    """The tool inventory could not be written or read."""


@dataclass(frozen=True, slots=True)
class ToolMetadata:
    """The tool-specific contract fields stored by the ToolRegistry.

    Attributes:
        ref: The canonical capability reference (kind ``tool``).
        provider_id: The Core-verified provider identity (PERM-004).
        version: Full SemVer of the tool.
        description: Declared, human-readable description.
        input_schema: **Mandatory** declared JSON Schema (TOOL-001).
        output_schema: Declared result schema (possibly empty).
        idempotent: Safety hint for retries.
        risk: The declared risk level.
        audited: Whether every invocation is journalised (always ``True``
            for ``dangerous``, TOOL-002).
        timeout_default: Default wall-clock bound of one invocation.
    """

    ref: CapabilityRef
    provider_id: str
    version: str | None
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    idempotent: bool
    risk: ToolRisk
    audited: bool
    timeout_default: float


@dataclass(frozen=True, slots=True)
class ToolRecord:
    """One inventoried tool: its metadata plus the registration stamps."""

    metadata: ToolMetadata
    registered_at: str
    updated_at: str

    @property
    def ref(self) -> CapabilityRef:
        """The canonical tool reference."""
        return self.metadata.ref

    @property
    def provider_id(self) -> str:
        """The verified provider identity."""
        return self.metadata.provider_id

    @property
    def risk(self) -> ToolRisk:
        """The declared risk level."""
        return self.metadata.risk

    @property
    def audited(self) -> bool:
        """Whether every invocation is journalised."""
        return self.metadata.audited

    @property
    def timeout_default(self) -> float:
        """The default invocation bound."""
        return self.metadata.timeout_default
