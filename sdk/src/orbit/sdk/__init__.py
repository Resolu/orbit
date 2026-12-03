"""Orbit SDK — the public, versioned contract between plugins and the Core
(ARCH-002, prompt 03-01, arch. 07).

**The only door.** A plugin imports ``orbit.sdk`` and nothing else: importing
``orbit.core.*`` or ``orbit._*`` is forbidden (ARCH-002) and verified by an
automated non-import test. The Core constructs each :class:`PluginContext`
at the Initialize step and invalidates it at Destroy (SDK-002): afterwards
every service call raises :class:`PluginUnloadedError` — no ghost effect.

**Versioning (SDK-005, DEC-P10, arch. 18 §2.1).** SemVer 2.0.0,
independently of the Core: a backward-compatible addition (a new optional
method, a new optional field) is a MINOR; a removal or a signature change
is a MAJOR, preceded by a deprecation of at least two MINOR versions.
``experimental_*`` symbols carry no guarantee.

**Surfaces deliberately absent from SDK 1.0** (they arrive as
backward-compatible MINORs in phases 05-08 - DEC-P10): ``ctx.api``,
``ctx.tools``, ``ctx.mcp``, ``ctx.capabilities``, ``ctx.permissions`` and
``ctx.secrets``. The absence of ``ctx.secrets`` is a decision (OQ-07 /
DEC-V25: keyring + encrypted files, SDK frontier), not an omission. See
``sdk/CHANGELOG.md`` for the documented trajectory.
"""

from __future__ import annotations

from orbit.sdk.capabilities import (
    ACCESS_REQUESTS_VERSION,
    CAPABILITIES_VERSION,
    AccessRequest,
    AuthorizationState,
    CapabilityAccess,
    CapabilityDefinition,
    CapabilityDescription,
)
from orbit.sdk.config import PluginConfig
from orbit.sdk.context import PluginContext
from orbit.sdk.contracts import (
    ConfigChange,
    Event,
    HealthReport,
    OrbitPlugin,
    StateChange,
    Unsubscribe,
)
from orbit.sdk.errors import (
    CapabilityNotFound,
    CapabilityUnavailable,
    OperationTimeout,
    PermissionDenied,
    PluginUnloadedError,
    QuotaExceeded,
    SdkError,
)
from orbit.sdk.events import EventBusAccess
from orbit.sdk.lifecycle import LifecycleAccess, TaskInventory, ThreadHandle
from orbit.sdk.logger import Logger
from orbit.sdk.permissions import PERMISSIONS_VERSION, GrantView, PermissionAccess
from orbit.sdk.resources import I18n, ResourceReader
from orbit.sdk.storage import BlobStore, Page, PluginStorage, TmpSpace
from orbit.sdk.ui import UI_VERSION, NavigationView, UiAccess, UiRegistrationError
from orbit.sdk.version import SDK_VERSION

__version__ = SDK_VERSION

__all__ = [
    "ACCESS_REQUESTS_VERSION",
    "CAPABILITIES_VERSION",
    "PERMISSIONS_VERSION",
    "SDK_VERSION",
    "UI_VERSION",
    "AccessRequest",
    "AuthorizationState",
    "BlobStore",
    "CapabilityAccess",
    "CapabilityDefinition",
    "CapabilityDescription",
    "CapabilityExposeError",
    "CapabilityNotFound",
    "CapabilityUnavailable",
    "ConfigChange",
    "Event",
    "EventBusAccess",
    "GrantView",
    "HealthReport",
    "I18n",
    "LifecycleAccess",
    "Logger",
    "NavigationView",
    "OperationTimeout",
    "OrbitPlugin",
    "Page",
    "PermissionAccess",
    "PermissionDenied",
    "PluginConfig",
    "PluginContext",
    "PluginStorage",
    "PluginUnloadedError",
    "QuotaExceeded",
    "ResourceReader",
    "SdkError",
    "StateChange",
    "TaskInventory",
    "ThreadHandle",
    "TmpSpace",
    "UiAccess",
    "UiRegistrationError",
    "Unsubscribe",
    "__version__",
]
