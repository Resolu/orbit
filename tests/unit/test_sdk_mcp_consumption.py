"""Unit tests of the SDK MCP consumption surface (prompt 08-02).

The Core provider is replaced by an in-memory double: these tests assert
the SDK contract only (spec validation, dual sync/await call style, secret
hiding in ``repr``), never the Core process management.
"""

from __future__ import annotations

from typing import Any

import pytest

from orbit.sdk._state import ContextState, Identity
from orbit.sdk.errors import CapabilityExposeError
from orbit.sdk.mcp import McpAccess, McpServerSpec, McpSessionState

pytestmark = pytest.mark.unit


class _FakeMcpProvider:
    def __init__(self) -> None:
        self.closed: list[str] = []

    def connect_external(self, *, plugin_id: str, spec: McpServerSpec) -> str:
        assert plugin_id == "fake-plugin"
        assert spec.name == "fake"
        return "session-1"

    def list_external_tools(self, *, plugin_id: str, session_id: str) -> list[dict[str, Any]]:
        assert session_id == "session-1"
        return [{"name": "echo"}]

    def call_external_tool(
        self, *, plugin_id: str, session_id: str, tool: str, arguments: Any
    ) -> Any:
        return {"tool": tool, "arguments": dict(arguments)}

    def external_session_state(self, *, plugin_id: str, session_id: str) -> str:
        return McpSessionState.CONNECTED.value

    def close_external_session(self, *, plugin_id: str, session_id: str) -> None:
        self.closed.append(session_id)


def _access() -> tuple[McpAccess, _FakeMcpProvider]:
    state = ContextState(
        Identity(
            plugin_id="fake-plugin",
            plugin_version="1.0.0",
            instance_id="instance-1",
            sdk_version="1.6.0",
        )
    )
    provider = _FakeMcpProvider()
    return McpAccess(state, provider), provider  # type: ignore[arg-type]


def _spec() -> McpServerSpec:
    return McpServerSpec(name="fake", command=("fake-server",))


def test_connect_is_both_sync_and_awaitable() -> None:
    access, _ = _access()
    session = access.connect_external(_spec())
    assert session.session_id == "session-1"
    assert session.state is McpSessionState.CONNECTED


async def test_awaitable_style_and_operations() -> None:
    access, provider = _access()
    session = await access.connect_external(_spec())
    tools = await session.list_tools()
    assert tools == [{"name": "echo"}]
    result = await session.call_tool("echo", {"x": 1})
    assert result == {"tool": "echo", "arguments": {"x": 1}}
    # The non-awaited form stays list/dict-like (both documented styles).
    assert session.list_tools()[0]["name"] == "echo"
    await session.close()
    assert provider.closed == ["session-1"]


def test_spec_repr_never_shows_environment_values() -> None:
    spec = McpServerSpec(
        name="fake",
        command=("fake-server",),
        env={"GITHUB_TOKEN": "super-secret"},
    )
    assert "super-secret" not in repr(spec)
    assert "GITHUB_TOKEN" in repr(spec)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"name": "Fake", "command": ("server",)},
        {"name": "fake", "transport": "carrier-pigeon", "command": ("server",)},
        {"name": "fake", "command": ()},
        {"name": "fake", "command": "npx server"},
        {"name": "fake", "command": ("server",), "env": {"TOKEN": 1}},
        {"name": "fake", "command": ("server",), "connect_timeout": 0},
    ],
)
def test_invalid_spec_is_refused(kwargs: dict[str, Any]) -> None:
    with pytest.raises(CapabilityExposeError):
        McpServerSpec(**kwargs)
