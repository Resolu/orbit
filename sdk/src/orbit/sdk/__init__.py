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
``ctx.secrets``. ``ctx.capabilities`` (1.1/1.2), ``ctx.permissions`` (1.2),
``ctx.tools`` (1.3, prompt 06-01), ``ctx.api`` (1.4, prompt 07-01) and
``ctx.mcp`` (1.5, prompt 08-01) have since landed; ``ctx.secrets`` and the
MCP consumption surface arrive in 1.6 (prompt 08-02, OQ-07 / DEC-V25:
keyring + Core-encrypted files). See ``sdk/CHANGELOG.md`` for the documented
trajectory.
"""

from __future__ import annotations

from orbit.sdk.api import (
    API_VERSION,
    ApiAccess,
    ApiHandler,
    ApiRequest,
    ApiResponse,
)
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
    RouteError,
    SdkError,
    ToolError,
    ValidationFailed,
)
from orbit.sdk.events import EventBusAccess
from orbit.sdk.lifecycle import LifecycleAccess, TaskInventory, ThreadHandle
from orbit.sdk.logger import Logger
from orbit.sdk.mcp import (
    MCP_VERSION,
    McpAccess,
    McpClientSession,
    McpPromptArgument,
    McpPromptDefinition,
    McpPromptRenderer,
    McpResourceDefinition,
    McpResourceReader,
    McpServerSpec,
    McpSessionState,
    McpToolDefinition,
    McpToolHandler,
)
from orbit.sdk.permissions import PERMISSIONS_VERSION, GrantView, PermissionAccess
from orbit.sdk.resources import I18n, ResourceReader
from orbit.sdk.secrets import SECRETS_VERSION, SecretsAccess, SecretValue
from orbit.sdk.storage import BlobStore, Page, PluginStorage, TmpSpace
from orbit.sdk.tools import (
    TOOLS_VERSION,
    ToolAccess,
    ToolDefinition,
    ToolDescription,
    ToolHandler,
    ToolResult,
)
from orbit.sdk.ui import (
    ACTION_STYLES,
    UI_VERSION,
    NavigationView,
    UiAccess,
    UiRegistrationError,
    WebView,
)
from orbit.sdk.version import SDK_VERSION

__version__ = SDK_VERSION

__all__ = [
    "ACCESS_REQUESTS_VERSION",
    "ACTION_STYLES",
    "API_VERSION",
    "CAPABILITIES_VERSION",
    "MCP_VERSION",
    "PERMISSIONS_VERSION",
    "SDK_VERSION",
    "SECRETS_VERSION",
    "TOOLS_VERSION",
    "UI_VERSION",
    "AccessRequest",
    "ApiAccess",
    "ApiHandler",
    "ApiRequest",
    "ApiResponse",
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
    "McpAccess",
    "McpClientSession",
    "McpPromptArgument",
    "McpPromptDefinition",
    "McpPromptRenderer",
    "McpResourceDefinition",
    "McpResourceReader",
    "McpServerSpec",
    "McpSessionState",
    "McpToolDefinition",
    "McpToolHandler",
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
    "RouteError",
    "SdkError",
    "SecretValue",
    "SecretsAccess",
    "StateChange",
    "TaskInventory",
    "ThreadHandle",
    "TmpSpace",
    "ToolAccess",
    "ToolDefinition",
    "ToolDescription",
    "ToolError",
    "ToolHandler",
    "ToolResult",
    "UiAccess",
    "UiRegistrationError",
    "Unsubscribe",
    "ValidationFailed",
    "WebView",
    "__version__",
]
