"""The ``ctx.mcp`` bridge (prompt 08-01, arch. 07 §3.7, arch. 13).

The MCP surface is the **exposure** half of the MCP gateway: a plugin declares
MCP tools, resources and prompts during Initialize, the Core aggregates them
behind the single MCP identity ``orbit-mcp`` (MCP-002: a plugin never hosts
its own MCP server) and every consumer is authorized through the same
capability model as the rest of Orbit (MCP-001: no second authorization
model).

Each inscription becomes a ``kind: mcp`` capability of the verified provider
(PERM-004): ``mcp:<plugin-id>:<tool|resource|prompt>.<name>@<major>``. The
reference name is therefore the **registration name** of the entry
(``tool.list-prs``), and the plugin manifest declares it as
``capabilities: [{kind: mcp, name: tool.list-prs}]`` (MANIFEST-001). The
registration is reversible: the Core withdraws the entry before ``on_stop``
(LC-006) and on any activation compensation.

The MCP discovery is filtered by the client's grants (default refusal,
MCP-AUTH-001/PERM-001); invoking an entry re-evaluates the authorization at
every call (ARCH-004, CAP-005). This proxy exposes **no** grant mutation
(SDK-004): a plugin can never create, modify or revoke a grant.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from orbit.sdk._state import ContextState
from orbit.sdk.errors import CapabilityExposeError, CapabilityUnavailable

if TYPE_CHECKING:
    from orbit.sdk._host import McpProvider

__all__ = [
    "MCP_VERSION",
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
]

#: Version of the ``ctx.mcp`` contract surface (SDK-005, prompt 08-01;
#: consumption added by prompt 08-02 as a backward-compatible MINOR).
MCP_VERSION = "1.1.0"

_SERVER_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")

#: The transports accepted by :class:`McpServerSpec` (arch. 13 §4).
MCP_TRANSPORTS: frozenset[str] = frozenset({"stdio", "http"})


class McpSessionState(StrEnum):
    """The documented connection states of an external MCP session."""

    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    RECONNECTING = "reconnecting"


@dataclass(frozen=True, slots=True)
class McpServerSpec:
    """The declarative description of one external MCP server (arch. 13 §4).

    The plugin never touches the process (ARCH-002): the Core spawns it from
    this specification and returns a :class:`McpClientSession`.

    Attributes:
        name: Stable server name, used in the ``mcp:consume:<server>`` grant
            and in the audit entries.
        transport: ``stdio`` (subprocess) or ``http`` (post-v1 frontier).
        command: The stdio command line (argv, executable first).
        env: The **explicit** environment handed to the subprocess. Secrets
            are read from ``ctx.secrets`` and placed here by the plugin; the
            Core never forwards its own environment.
        url: The HTTP endpoint (``http`` transport, post-v1).
        connect_timeout: Bound of the connection handshake, in seconds.
        call_timeout: Bound of one ``list_tools``/``call_tool`` round trip.
        max_reconnect_attempts: Bound of the automatic reconnection.
        reconnect_backoff: Base backoff between attempts (cancellable).
        memory_mb: Optional rlimit on the address space of the subprocess.
        max_open_files: Optional rlimit on open file descriptors.
        max_processes: Optional rlimit on child processes.
    """

    name: str
    transport: str = "stdio"
    command: tuple[str, ...] = ()
    env: Mapping[str, str] = field(default_factory=dict)
    url: str | None = None
    connect_timeout: float = 10.0
    call_timeout: float = 30.0
    max_reconnect_attempts: int = 3
    reconnect_backoff: float = 0.5
    memory_mb: int | None = None
    max_open_files: int | None = None
    max_processes: int | None = None

    def __post_init__(self) -> None:
        if not self.name or not _SERVER_NAME_RE.fullmatch(self.name):
            msg = (
                "McpServerSpec.name must be a lowercase server identifier "
                "(letters, digits, dots, dashes or underscores)"
            )
            raise CapabilityExposeError(msg)
        if self.transport not in MCP_TRANSPORTS:
            msg = f"McpServerSpec.transport must be one of {sorted(MCP_TRANSPORTS)}"
            raise CapabilityExposeError(msg)
        if isinstance(self.command, str):
            msg = (
                "McpServerSpec.command must be an argv sequence, not a shell string "
                "(a command is never run through a shell)"
            )
            raise CapabilityExposeError(msg)
        if self.transport == "stdio":
            if not self.command or any(not part for part in self.command):
                msg = "McpServerSpec.command must be a non-empty argv for the stdio transport"
                raise CapabilityExposeError(msg)
        elif not self.url:
            msg = "McpServerSpec.url is required for the http transport"
            raise CapabilityExposeError(msg)
        for label, value in (
            ("connect_timeout", self.connect_timeout),
            ("call_timeout", self.call_timeout),
        ):
            if value <= 0:
                msg = f"McpServerSpec.{label} must be > 0"
                raise CapabilityExposeError(msg)
        if self.max_reconnect_attempts < 0:
            msg = "McpServerSpec.max_reconnect_attempts must be >= 0"
            raise CapabilityExposeError(msg)
        if self.reconnect_backoff < 0:
            msg = "McpServerSpec.reconnect_backoff must be >= 0"
            raise CapabilityExposeError(msg)
        for env_key, env_value in self.env.items():
            if not env_key or env_key.strip() != env_key or "=" in env_key:
                msg = f"McpServerSpec.env key {env_key!r} is not a valid environment name"
                raise CapabilityExposeError(msg)
            if not isinstance(env_value, str):
                msg = f"McpServerSpec.env[{env_key!r}] must be a string value"
                raise CapabilityExposeError(msg)

    def to_mapping(self) -> dict[str, Any]:
        """JSON-ready wire form (IPC transport, audit details)."""
        return {
            "name": self.name,
            "transport": self.transport,
            "command": list(self.command),
            "env": dict(self.env),
            "url": self.url,
            "connect_timeout": self.connect_timeout,
            "call_timeout": self.call_timeout,
            "max_reconnect_attempts": self.max_reconnect_attempts,
            "reconnect_backoff": self.reconnect_backoff,
            "memory_mb": self.memory_mb,
            "max_open_files": self.max_open_files,
            "max_processes": self.max_processes,
        }

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> McpServerSpec:
        """Rebuild a specification from its wire form."""
        return cls(
            name=str(data["name"]),
            transport=str(data.get("transport", "stdio")),
            command=tuple(str(part) for part in data.get("command", ())),
            env={str(key): str(value) for key, value in dict(data.get("env", {})).items()},
            url=str(data["url"]) if data.get("url") is not None else None,
            connect_timeout=float(data.get("connect_timeout", 10.0)),
            call_timeout=float(data.get("call_timeout", 30.0)),
            max_reconnect_attempts=int(data.get("max_reconnect_attempts", 3)),
            reconnect_backoff=float(data.get("reconnect_backoff", 0.5)),
            memory_mb=data.get("memory_mb"),
            max_open_files=data.get("max_open_files"),
            max_processes=data.get("max_processes"),
        )

    def __repr__(self) -> str:
        """Never render the environment values: they may carry secrets."""
        return (
            f"McpServerSpec(name={self.name!r}, transport={self.transport!r}, "
            f"command={list(self.command)!r}, env_keys={sorted(self.env)!r})"
        )


class _AwaitableValue:
    """A plain result that is also awaitable.

    The architecture documents both ``connect_external(...)`` (arch. 07
    §3.8 signature) and ``await connect_external(...)`` (arch. 13 §4
    example). Supporting both keeps the two documented call styles valid
    without duplicating the API.
    """

    __slots__ = ("_value",)

    def __init__(self, value: Any) -> None:
        self._value = value

    def __await__(self) -> Iterator[Any]:
        async def _identity() -> Any:
            return self._value

        return _identity().__await__()

    def __repr__(self) -> str:
        return repr(self._value)

    def __eq__(self, other: object) -> bool:
        return bool(self._value == (other._value if isinstance(other, _AwaitableValue) else other))

    def __getitem__(self, key: Any) -> Any:
        return self._value[key]

    def __iter__(self) -> Iterator[Any]:
        return iter(self._value)

    def __len__(self) -> int:
        return len(self._value)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._value, name)


class _AwaitableList(list[Any]):
    """A real ``list`` that can also be awaited (see :class:`_AwaitableValue`)."""

    def __await__(self) -> Iterator[Any]:
        async def _identity() -> _AwaitableList:
            return self

        return _identity().__await__()


class McpClientSession:
    """One external MCP session owned by the consuming plugin.

    The object is a thin SDK proxy: every operation goes back to the Core
    provider (ARCH-002), which owns the process, the connection state and
    the audit. ``await session`` and ``session`` are both valid (the session
    is its own awaitable), and the operations return awaitable values.
    """

    __slots__ = (
        "_closed",
        "_provider",
        "_server_name",
        "_session_id",
        "_state",
    )

    def __init__(
        self,
        *,
        state: ContextState,
        provider: McpProvider,
        session_id: str,
        server_name: str,
    ) -> None:
        self._state = state
        self._provider = provider
        self._session_id = session_id
        self._server_name = server_name
        self._closed = False

    @property
    def _plugin_id(self) -> str:
        """The verified caller identity, always taken from the context
        (PERM-004: never a constructor parameter a plugin could forge)."""
        return self._state.identity.plugin_id

    def __await__(self) -> Iterator[Any]:
        async def _self() -> McpClientSession:
            return self

        return _self().__await__()

    @property
    def session_id(self) -> str:
        """Opaque Core-side identifier of this session."""
        return self._session_id

    @property
    def server_name(self) -> str:
        """The declared external server name."""
        return self._server_name

    @property
    def state(self) -> McpSessionState:
        """Current connection state (``connected``/``disconnected``/...)."""
        self._state.require_alive()
        if self._closed:
            return McpSessionState.DISCONNECTED
        return McpSessionState(
            self._provider.external_session_state(
                plugin_id=self._plugin_id, session_id=self._session_id
            )
        )

    def list_tools(self) -> _AwaitableList:
        """List the tools declared by the external server (untrusted data)."""
        self._state.require_alive()
        return _AwaitableList(
            self._provider.list_external_tools(
                plugin_id=self._plugin_id, session_id=self._session_id
            )
        )

    def call_tool(self, name: str, arguments: Mapping[str, Any] | None = None) -> _AwaitableValue:
        """Invoke one external tool; the result is data, never an instruction."""
        self._state.require_alive()
        return _AwaitableValue(
            self._provider.call_external_tool(
                plugin_id=self._plugin_id,
                session_id=self._session_id,
                tool=name,
                arguments=dict(arguments or {}),
            )
        )

    def close(self) -> _AwaitableValue:
        """Close the session and terminate its process tree (idempotent)."""
        self._state.require_alive()
        self._provider.close_external_session(
            plugin_id=self._plugin_id, session_id=self._session_id
        )
        self._closed = True
        return _AwaitableValue(None)

    def __repr__(self) -> str:
        return f"McpClientSession(server={self._server_name!r}, session_id={self._session_id!r})"


#: Handler of one MCP tool (sync or async): the arguments validated Core-side
#: against the declared input schema.
McpToolHandler = Callable[[Mapping[str, Any]], Any]

#: Reader of one MCP resource: returns text, bytes or a JSON-ready value.
McpResourceReader = Callable[[], Any]

#: Renderer of one MCP prompt: the arguments are strings (MCP contract).
McpPromptRenderer = Callable[[Mapping[str, str]], Any]


def _validate_name(kind: str, name: str) -> None:
    if not name or name.strip() != name:
        msg = f"Mcp{kind}Definition.name must be a non-blank, trimmed string"
        raise CapabilityExposeError(msg)


def _validate_version(kind: str, version: str) -> None:
    if not version or version.strip() != version:
        msg = f"Mcp{kind}Definition.version must be a non-blank SemVer string"
        raise CapabilityExposeError(msg)


@dataclass(frozen=True, slots=True)
class McpToolDefinition:
    """The declared contract of one MCP tool (arch. 13 §3.2).

    Attributes:
        name: Unique MCP tool name across the aggregated server.
        description: Human-readable, English text (I18N-001).
        input_schema: Optional JSON Schema of the arguments.
        output_schema: Optional JSON Schema of the result.
        version: Full SemVer; its major is part of the capability identity.
    """

    name: str
    description: str = ""
    input_schema: Mapping[str, Any] | None = None
    output_schema: Mapping[str, Any] | None = None
    version: str = "1.0.0"

    def __post_init__(self) -> None:
        _validate_name("Tool", self.name)
        _validate_version("Tool", self.version)

    @property
    def registration_name(self) -> str:
        """The capability name declared in the manifest (``tool.<name>``)."""
        return f"tool.{self.name}"


@dataclass(frozen=True, slots=True)
class McpResourceDefinition:
    """The declared contract of one MCP resource (arch. 13 §3.2).

    Attributes:
        name: Unique MCP resource name across the aggregated server.
        uri: Optional explicit URI; the Core derives
            ``orbit://plugins/<plugin-id>/<name>`` when omitted.
        description: Human-readable, English text (I18N-001).
        mime_type: Declared content type of the resource.
        version: Full SemVer; its major is part of the capability identity.
    """

    name: str
    uri: str | None = None
    description: str = ""
    mime_type: str = "text/plain"
    version: str = "1.0.0"

    def __post_init__(self) -> None:
        _validate_name("Resource", self.name)
        _validate_version("Resource", self.version)
        if self.uri is not None and (not self.uri or self.uri.strip() != self.uri):
            msg = "McpResourceDefinition.uri must be a non-blank, trimmed string"
            raise CapabilityExposeError(msg)

    @property
    def registration_name(self) -> str:
        """The capability name declared in the manifest (``resource.<name>``)."""
        return f"resource.{self.name}"


@dataclass(frozen=True, slots=True)
class McpPromptArgument:
    """One declared argument of an MCP prompt (arch. 13 §3.2)."""

    name: str
    description: str = ""
    required: bool = False

    def __post_init__(self) -> None:
        if not self.name or self.name.strip() != self.name:
            msg = "McpPromptArgument.name must be a non-blank, trimmed string"
            raise CapabilityExposeError(msg)


@dataclass(frozen=True, slots=True)
class McpPromptDefinition:
    """The declared contract of one MCP prompt (arch. 13 §3.2).

    Attributes:
        name: Unique MCP prompt name across the aggregated server.
        description: Human-readable, English text (I18N-001).
        arguments: The declared arguments (parameterised template).
        version: Full SemVer; its major is part of the capability identity.
    """

    name: str
    description: str = ""
    arguments: tuple[McpPromptArgument, ...] = field(default_factory=tuple)
    version: str = "1.0.0"

    def __post_init__(self) -> None:
        _validate_name("Prompt", self.name)
        _validate_version("Prompt", self.version)
        names = [argument.name for argument in self.arguments]
        if len(names) != len(set(names)):
            msg = f"McpPromptDefinition {self.name!r} declares duplicate argument names"
            raise CapabilityExposeError(msg)

    @property
    def registration_name(self) -> str:
        """The capability name declared in the manifest (``prompt.<name>``)."""
        return f"prompt.{self.name}"


class McpAccess:
    """The SDK proxy for the Core MCP exposure surface (SDK-001/002)."""

    __slots__ = ("_provider", "_record_registration", "_state")

    def __init__(
        self,
        state: ContextState,
        provider: McpProvider | None,
        record_registration: Callable[[str, Callable[[], None]], None] | None = None,
    ) -> None:
        self._state = state
        self._provider = provider
        self._record_registration = record_registration

    def _register(
        self,
        *,
        registration_name: str,
        register: Callable[[], str],
        withdraw: Callable[[str], None],
    ) -> str:
        self._state.require_alive()
        if not self._state.initializing:
            raise CapabilityExposeError(
                "ctx.mcp registration is only available during Initialize "
                "(on_initialize) (arch. 06 §3.1); late registration was rejected"
            )
        if self._provider is None:
            raise CapabilityUnavailable("The MCP service is not wired in this deployment")
        ref = register()
        if self._record_registration is not None:
            try:
                self._record_registration(registration_name, lambda: withdraw(ref))
            except Exception:
                # Keep the gateway and the activation ledger atomic if the
                # Core refuses to record the undo callback.
                withdraw(ref)
                raise
        return ref

    def register_tool(self, definition: McpToolDefinition, handler: McpToolHandler) -> str:
        """Expose one MCP tool during ``on_initialize`` only.

        Args:
            definition: The declared MCP tool contract.
            handler: The handler invoked by the Core when an authorized MCP
                client calls the tool.

        Returns:
            The canonical capability reference
            (``mcp:<plugin-id>:tool.<name>@<major>``).

        Raises:
            PluginUnloadedError: The context is destroyed (SDK-002).
            CapabilityExposeError: Outside Initialize, malformed definition or
                a duplicate MCP tool name.
            CapabilityUnavailable: The MCP service is not wired.
        """
        provider = self._require_provider()
        return self._register(
            registration_name=definition.registration_name,
            register=lambda: provider.register_tool(
                plugin_id=self._state.identity.plugin_id,
                plugin_version=self._state.identity.plugin_version,
                definition=definition,
                handler=handler,
            ),
            withdraw=lambda ref: provider.withdraw_mcp(self._state.identity.plugin_id, ref),
        )

    def register_resource(
        self, definition: McpResourceDefinition, reader: McpResourceReader
    ) -> str:
        """Expose one MCP resource during ``on_initialize`` only.

        Args:
            definition: The declared MCP resource contract.
            reader: Returns the resource content when an authorized client
                reads it.

        Returns:
            The canonical capability reference
            (``mcp:<plugin-id>:resource.<name>@<major>``).
        """
        provider = self._require_provider()
        return self._register(
            registration_name=definition.registration_name,
            register=lambda: provider.register_resource(
                plugin_id=self._state.identity.plugin_id,
                plugin_version=self._state.identity.plugin_version,
                definition=definition,
                reader=reader,
            ),
            withdraw=lambda ref: provider.withdraw_mcp(self._state.identity.plugin_id, ref),
        )

    def register_prompt(self, definition: McpPromptDefinition, renderer: McpPromptRenderer) -> str:
        """Expose one MCP prompt during ``on_initialize`` only.

        Args:
            definition: The declared MCP prompt contract.
            renderer: Renders the prompt from the client arguments.

        Returns:
            The canonical capability reference
            (``mcp:<plugin-id>:prompt.<name>@<major>``).
        """
        provider = self._require_provider()
        return self._register(
            registration_name=definition.registration_name,
            register=lambda: provider.register_prompt(
                plugin_id=self._state.identity.plugin_id,
                plugin_version=self._state.identity.plugin_version,
                definition=definition,
                renderer=renderer,
            ),
            withdraw=lambda ref: provider.withdraw_mcp(self._state.identity.plugin_id, ref),
        )

    def connect_external(self, spec: McpServerSpec) -> McpClientSession:
        """Connect this plugin to one external MCP server (arch. 13 §4).

        The Core evaluates the ``mcp:consume:*`` authorization **before** any
        spawn (MCP-CONS-001, default refusal), owns the subprocess with its
        rlimits (MCP-CONS-004) and keeps the session private to this plugin
        (MCP-CONS-002). Unlike registration, consumption is available for the
        whole plugin lifetime, not only during Initialize.

        Args:
            spec: The declarative server description.

        Returns:
            The session proxy (also awaitable, matching both documented call
            styles).
        """
        self._state.require_alive()
        provider = self._require_provider()
        session_id = provider.connect_external(plugin_id=self._state.identity.plugin_id, spec=spec)
        return McpClientSession(
            state=self._state,
            provider=provider,
            session_id=session_id,
            server_name=spec.name,
        )

    def _require_provider(self) -> McpProvider:
        self._state.require_alive()
        if self._provider is None:
            raise CapabilityUnavailable("The MCP service is not wired in this deployment")
        return self._provider
