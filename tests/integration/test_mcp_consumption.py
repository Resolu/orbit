"""Integration tests of the external MCP consumption (prompt 08-02 §8).

The scenarios run the real stack: StorageManager, AuditLog,
AuthorizationRegistry, PermissionManager, EventBus, SecretsManager and
McpConsumptionManager behind the real ``orbit.sdk`` proxies, with a minimal
fake MCP stdio server (``fake_mcp_server.py``).
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from conftest import build_permission_stack, stop_permission_stack
from orbit.core.events.bus import EventBus
from orbit.core.mcp.consumption import McpConsumptionManager
from orbit.core.permissions.authorization import GrantRequest
from orbit.core.permissions.refs import CapabilityRef
from orbit.core.runtime.model import RuntimeLimits
from orbit.core.sdkhost.providers import SdkSecretsProvider
from orbit.core.secrets.manager import SecretsManager
from orbit.core.storage.manager import StorageManager
from orbit.sdk._host import SdkProviders
from orbit.sdk.context import PluginContext
from orbit.sdk.errors import (
    CapabilityUnavailable,
    OperationTimeout,
    PermissionDenied,
)
from orbit.sdk.mcp import McpServerSpec, McpSessionState

pytestmark = pytest.mark.integration

_FAKE_SERVER = Path(__file__).with_name("fake_mcp_server.py")
_CONSUME_REF = CapabilityRef(kind="mcp", provider="consume", name="external", major=1)


def _dead(pid: int, timeout: float = 5.0) -> bool:
    """Wait until ``pid`` no longer exists (or is a zombie reaped by us)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)
    return False


class ConsumptionStack:
    """The real permission/secret/MCP-consumption stack."""

    def __init__(self, home: Path) -> None:
        self._home = home
        self.storage = StorageManager(home)

    async def start(self) -> None:
        await self.storage.start()
        self.permissions = await build_permission_stack(self.storage)
        self.bus = EventBus()
        await self.bus.start()
        self.secrets = SecretsManager(self.storage)
        await self.secrets.start()
        self.consumption = McpConsumptionManager(
            permission_manager=self.permissions.manager,
            authorization_registry=self.permissions.authorization,
            audit_log=self.permissions.audit,
            event_bus=self.bus,
            storage=self.storage,
            limits=RuntimeLimits(memory_mb=256, max_open_files=64),
            grace=0.3,
        )
        await self.consumption.start()

    async def aclose(self) -> None:
        await self.consumption.stop()
        await self.secrets.stop()
        await self.bus.stop()
        await stop_permission_stack(self.permissions)
        await self.storage.stop()

    def grant(self, consumer: str = "plugin:consumer") -> Any:
        return self.permissions.authorization.grant(
            GrantRequest(
                consumer=consumer,
                capability=_CONSUME_REF,
                granted_by="user",
                reason="08-02 integration test",
            )
        )

    def make_context(self, plugin_id: str = "consumer") -> PluginContext:
        providers = SdkProviders(
            mcp=self.consumption,  # type: ignore[arg-type]
            secrets=SdkSecretsProvider(self.secrets),
        )
        return PluginContext(
            plugin_id=plugin_id,
            plugin_version="1.0.0",
            instance_id=f"{plugin_id}-instance",
            providers=providers,
        )


@pytest.fixture
async def stack(tmp_path: Path) -> Any:
    components = ConsumptionStack(tmp_path / "home")
    await components.start()
    try:
        yield components
    finally:
        await components.aclose()


def _spec(tmp_path: Path, **overrides: Any) -> McpServerSpec:
    env: dict[str, str] = {"FAKE_MODE": "normal"}
    env.update(overrides.pop("env", {}))
    values: dict[str, Any] = {
        "name": "fake",
        "transport": "stdio",
        "command": (sys.executable, str(_FAKE_SERVER)),
        "env": env,
        "connect_timeout": 5.0,
        "call_timeout": 5.0,
        "max_reconnect_attempts": 2,
        "reconnect_backoff": 0.05,
        "memory_mb": 256,
        "max_open_files": 64,
    }
    values.update(overrides)
    return McpServerSpec(**values)


# --------------------------------------------------------------------------
# Connection, discovery and invocation
# --------------------------------------------------------------------------


async def test_connect_list_and_call_after_grant(stack: ConsumptionStack) -> None:
    stack.grant()
    context = stack.make_context()
    session = context.mcp.connect_external(_spec(Path("/tmp")))
    assert await session is session
    assert session.state is McpSessionState.CONNECTED

    tools = await session.list_tools()
    assert [tool["name"] for tool in tools] == ["echo"]

    result = await session.call_tool("echo", {"hello": "world"})
    assert "world" in json.dumps(result)

    session.close()
    assert stack.consumption.active_sessions("consumer") == ()

    entries = stack.permissions.audit.query(principal="plugin:consumer", action="mcp.connection")
    events = [entry.details.get("event") for entry in entries]
    assert "connect" in events
    assert "call_tool" in events
    assert "stop" in events
    assert all("world" not in json.dumps(entry.details) for entry in entries)
    # AC4: the spawn carries the requested rlimits (POSIX mechanisms present
    # in this interpreter; the honest platform note is documented in 17 §5).
    connect = next(entry for entry in entries if entry.details.get("event") == "connect")
    assert "RLIMIT_AS" in connect.details["limits_applied"]
    assert "RLIMIT_NOFILE" in connect.details["limits_applied"]


async def test_refusal_without_permission_happens_before_spawn(
    stack: ConsumptionStack, tmp_path: Path
) -> None:
    pid_file = tmp_path / "pid"
    context = stack.make_context()
    with pytest.raises(PermissionDenied):
        context.mcp.connect_external(_spec(tmp_path, env={"FAKE_PID_FILE": str(pid_file)}))
    # No process was ever spawned (MCP-CONS-001, PERM-001).
    assert not pid_file.exists()
    entries = stack.permissions.audit.query(principal="plugin:consumer")
    assert any(
        entry.result == "denied" and entry.object == "mcp:consume:external@1" for entry in entries
    )
    assert all(entry.details.get("event") != "connect" for entry in entries)


async def test_revocation_mid_use_is_effective_immediately(
    stack: ConsumptionStack,
) -> None:
    grant = stack.grant()
    context = stack.make_context()
    session = context.mcp.connect_external(_spec(Path("/tmp")))
    await session.list_tools()
    stack.permissions.authorization.revoke(grant.grant_id)
    with pytest.raises(PermissionDenied):
        await session.call_tool("echo", {"x": 1})


# --------------------------------------------------------------------------
# Process ownership and termination
# --------------------------------------------------------------------------


async def test_stop_terminates_process_and_children(
    stack: ConsumptionStack, tmp_path: Path
) -> None:
    stack.grant()
    pid_file = tmp_path / "server.pid"
    child_file = tmp_path / "child.pid"
    context = stack.make_context()
    session = context.mcp.connect_external(
        _spec(
            tmp_path,
            env={
                "FAKE_MODE": "spawn_child",
                "FAKE_PID_FILE": str(pid_file),
                "FAKE_CHILD_PID_FILE": str(child_file),
            },
        )
    )
    await session.list_tools()
    server_pid = int(pid_file.read_text(encoding="utf-8"))
    child_pid = int(child_file.read_text(encoding="utf-8"))
    assert not _dead(server_pid, timeout=0.2)
    assert not _dead(child_pid, timeout=0.2)

    await asyncio.to_thread(stack.consumption.stop_plugin, "consumer")

    assert _dead(server_pid), "the external server survived the plugin Stop"
    assert _dead(child_pid), "a child of the external server survived the plugin Stop"
    assert stack.consumption.active_sessions("consumer") == ()

    # A fresh activation gets a brand-new session and a new process.
    restarted = context.mcp.connect_external(_spec(tmp_path))
    assert restarted.session_id != session.session_id
    await restarted.list_tools()
    restarted.close()


async def test_two_plugins_get_two_distinct_processes(stack: ConsumptionStack) -> None:
    stack.grant("plugin:first")
    stack.grant("plugin:second")
    first = stack.make_context("first")
    second = stack.make_context("second")
    first_session = first.mcp.connect_external(_spec(Path("/tmp")))
    second_session = second.mcp.connect_external(_spec(Path("/tmp")))
    first_pid = stack.consumption.pid_of("first", first_session.session_id)
    second_pid = stack.consumption.pid_of("second", second_session.session_id)
    assert first_pid is not None and second_pid is not None
    assert first_pid != second_pid, "MCP-CONS-002: a server is never shared between plugins"

    stack.consumption.stop_plugin("first")
    assert _dead(first_pid)
    assert not _dead(second_pid, timeout=0.2)

    await asyncio.to_thread(stack.consumption.stop_plugin, "second")


async def test_foreign_plugin_cannot_use_another_session(
    stack: ConsumptionStack, tmp_path: Path
) -> None:
    """Prompt 11-01 (PERM-004, MCP-CONS-002): the session is private to its
    owner; a foreign caller is refused and the identity mismatch is audited."""
    stack.grant("plugin:owner")
    owner = stack.make_context("owner")
    session = owner.mcp.connect_external(_spec(tmp_path))
    try:
        with pytest.raises(PermissionDenied):
            stack.consumption.call_tool("intruder", session.session_id, "echo", {})
        entries = stack.permissions.audit.query(
            principal="plugin:intruder", action="mcp.connection"
        )
        assert any(
            entry.result == "denied" and entry.details.get("event") == "identity_mismatch"
            for entry in entries
        )
    finally:
        session.close()


# --------------------------------------------------------------------------
# Failure modes
# --------------------------------------------------------------------------


async def test_invalid_command_fails_cleanly(stack: ConsumptionStack) -> None:
    stack.grant()
    context = stack.make_context()
    with pytest.raises(CapabilityUnavailable):
        context.mcp.connect_external(
            _spec(Path("/tmp"), command=("/nonexistent/orbit-mcp-server",))
        )
    assert stack.consumption.active_sessions("consumer") == ()


async def test_crash_reconnects_are_bounded(stack: ConsumptionStack, tmp_path: Path) -> None:
    stack.grant()
    marker = tmp_path / "crashed"
    context = stack.make_context()
    session = context.mcp.connect_external(
        _spec(
            tmp_path,
            env={"FAKE_MODE": "crash_once", "FAKE_MARKER": str(marker)},
            max_reconnect_attempts=2,
            reconnect_backoff=0.02,
        )
    )
    with pytest.raises(CapabilityUnavailable):
        await session.call_tool("echo", {"x": 1})
    assert session.state is McpSessionState.DISCONNECTED
    entries = stack.permissions.audit.query(principal="plugin:consumer", action="mcp.connection")
    events = [entry.details.get("event") for entry in entries]
    assert events.count("reconnect_failed") == 2  # bounded by max_reconnect_attempts
    assert (
        "reconnect_exhausted" in [entry.details.get("reason") for entry in entries]
        or "crash" in events
    )


async def test_call_timeout_terminates_process(stack: ConsumptionStack, tmp_path: Path) -> None:
    stack.grant()
    pid_file = tmp_path / "server.pid"
    context = stack.make_context()
    session = context.mcp.connect_external(
        _spec(
            tmp_path,
            env={"FAKE_MODE": "hang", "FAKE_PID_FILE": str(pid_file)},
            call_timeout=0.3,
            max_reconnect_attempts=0,
        )
    )
    server_pid = int(pid_file.read_text(encoding="utf-8"))
    with pytest.raises(OperationTimeout):
        await session.call_tool("echo", {"x": 1})
    assert _dead(server_pid), "an unresponsive external server must be terminated"
    assert session.state is McpSessionState.DISCONNECTED


async def test_garbage_output_is_an_error_never_executed(
    stack: ConsumptionStack, tmp_path: Path
) -> None:
    stack.grant()
    context = stack.make_context()
    session = context.mcp.connect_external(
        _spec(
            tmp_path,
            env={"FAKE_MODE": "garbage"},
            max_reconnect_attempts=1,
            reconnect_backoff=0.02,
        )
    )
    with pytest.raises(CapabilityUnavailable):
        await session.call_tool("echo", {"x": 1})
    assert session.state is McpSessionState.DISCONNECTED


# --------------------------------------------------------------------------
# Events and secrets
# --------------------------------------------------------------------------


async def test_state_events_are_published(stack: ConsumptionStack) -> None:
    stack.grant()
    seen: list[dict[str, Any]] = []

    def _collect(event: Any) -> None:
        seen.append(dict(event.data))

    unsubscribe = stack.bus.subscribe(
        "core.mcp.session.state",
        _collect,
        consumer="test",
    )
    try:
        context = stack.make_context()
        session = context.mcp.connect_external(_spec(Path("/tmp")))
        await asyncio.sleep(0.05)
        session.close()
        await asyncio.sleep(0.05)
    finally:
        unsubscribe()
    states = [entry["state"] for entry in seen]
    assert "connected" in states
    assert "disconnected" in states


async def test_secret_value_never_plaintext(
    stack: ConsumptionStack, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    stack.grant()
    sentinel = "super-secret-token-08-02"
    context = stack.make_context()
    context.secrets.set("github_token", sentinel)
    assert context.secrets.get("github_token") == sentinel

    session = context.mcp.connect_external(_spec(tmp_path, env={"GITHUB_TOKEN": sentinel}))
    await session.list_tools()
    session.close()

    # 1. Never in the logs.
    assert sentinel not in caplog.text
    # 2. Never in the encrypted store in clear.
    secrets_file = stack.storage.provision("consumer").secrets_path
    assert sentinel not in secrets_file.read_text(encoding="utf-8")
    # 3. Never in any configuration/manifest-like file of the home.
    for path in stack.storage.paths.home.rglob("*"):
        if path.is_file() and path != secrets_file:
            data = path.read_bytes()
            assert sentinel.encode() not in data, f"secret leaked into {path}"
    # 4. Audited by name only.
    entries = stack.permissions.audit.query(principal="plugin:consumer", action="mcp.connection")
    transmissions = [
        entry for entry in entries if entry.details.get("event") == "secret_transmission"
    ]
    assert transmissions
    assert "GITHUB_TOKEN" in transmissions[0].details["secret_names"]
    assert sentinel not in json.dumps([entry.details for entry in entries])
