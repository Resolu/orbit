"""The ``orbit-mcp`` server adapter (prompt 08-01, arch. 13 §3).

Built on the official MCP Python SDK (``mcp``), this module is the thin MCP
face of the :class:`~orbit.core.mcp.gateway.McpGateway`: it declares the
``orbit-mcp`` identity (MCP-002), wires the ``tools`` / ``resources`` /
``prompts`` handlers onto the gateway and translates every failure through
the arch. 13 §7 mapping.

Transport (arch. 13 §3.1): **stdio v1** recommended by the prompt and applied
here. The Streamable HTTP transport is a documented post-v1 frontier
(:func:`mount_streamable_http`): it is deliberately not implemented, and the
two transports must never share an authentication path (stdio = loopback
trust, HTTP = revocable per-client token, arch. 13 §6).
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator, Iterable, Mapping
from contextlib import asynccontextmanager
from typing import Any

from mcp.server import Server
from mcp.server.lowlevel.helper_types import ReadResourceContents
from mcp.server.stdio import stdio_server
from mcp.types import (
    GetPromptResult,
    Prompt,
    PromptArgument,
    PromptMessage,
    Resource,
    TextContent,
    Tool,
)
from pydantic import AnyUrl

from orbit.core.mcp.errors import McpPrincipalError, to_mcp_error
from orbit.core.mcp.gateway import McpGateway
from orbit.sdk.errors import SdkError

__all__ = ["create_mcp_server", "mount_streamable_http", "run_stdio"]

logger = logging.getLogger("orbit.core.mcp.server")

#: The single MCP identity of the aggregated server (MCP-002).
MCP_SERVER_NAME = "orbit-mcp"


def _as_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return json.dumps(value, ensure_ascii=False)


def create_mcp_server(gateway: McpGateway, *, principal: str) -> Server[Any]:
    """Build the MCP server bound to one resolved client principal.

    Args:
        gateway: The Core MCP gateway (discovery, routing, audit).
        principal: The resolved client principal (``mcp-client:<name>``).

    Returns:
        The configured low-level MCP server.
    """
    gateway.connect(principal)
    server: Server[Any] = Server(MCP_SERVER_NAME)

    @server.list_tools()  # type: ignore[untyped-decorator, no-untyped-call]
    async def _list_tools() -> list[Tool]:
        return [
            Tool(
                name=entry.name,
                description=entry.description,
                inputSchema=entry.input_schema or {"type": "object", "properties": {}},
            )
            for entry in gateway.list_tools(principal)
        ]

    # The SDK's own pre-validation is disabled: the Orbit pipeline validates
    # the payload against the declared schema (arch. 17 §4) and its
    # ValidationFailed maps to the documented INVALID_PARAMS (arch. 13 §7).
    @server.call_tool(validate_input=False)  # type: ignore[untyped-decorator]
    async def _call_tool(name: str, arguments: dict[str, Any] | None) -> list[TextContent]:
        try:
            result = gateway.call_tool(principal, name, arguments)
        except (SdkError, McpPrincipalError) as error:
            logger.info("MCP tools/call %r refused or failed: %s", name, type(error).__name__)
            raise to_mcp_error(error) from error
        return [TextContent(type="text", text=_as_text(result))]

    @server.list_resources()  # type: ignore[untyped-decorator, no-untyped-call]
    async def _list_resources() -> list[Resource]:
        return [
            Resource(
                uri=AnyUrl(entry.uri),
                name=entry.name,
                description=entry.description,
                mimeType=entry.mime_type or "text/plain",
            )
            for entry in gateway.list_resources(principal)
        ]

    @server.read_resource()  # type: ignore[untyped-decorator, no-untyped-call]
    async def _read_resource(uri: AnyUrl) -> Iterable[ReadResourceContents]:
        try:
            entry = gateway.resolve_resource(principal, str(uri))
            content = gateway.read_resource(principal, str(uri))
        except (SdkError, McpPrincipalError) as error:
            logger.info("MCP resources/read refused or failed: %s", type(error).__name__)
            raise to_mcp_error(error) from error
        mime_type = entry.mime_type or "text/plain"
        if isinstance(content, bytes):
            return [ReadResourceContents(content=content, mime_type=mime_type)]
        return [ReadResourceContents(content=_as_text(content), mime_type=mime_type)]

    @server.list_prompts()  # type: ignore[untyped-decorator, no-untyped-call]
    async def _list_prompts() -> list[Prompt]:
        return [
            Prompt(
                name=entry.name,
                description=entry.description,
                arguments=[
                    PromptArgument(
                        name=str(argument["name"]),
                        description=str(argument.get("description", "")),
                        required=bool(argument.get("required", False)),
                    )
                    for argument in entry.arguments
                ],
            )
            for entry in gateway.list_prompts(principal)
        ]

    @server.get_prompt()  # type: ignore[untyped-decorator, no-untyped-call]
    async def _get_prompt(name: str, arguments: dict[str, str] | None) -> GetPromptResult:
        try:
            result = gateway.get_prompt(principal, name, arguments)
        except (SdkError, McpPrincipalError) as error:
            logger.info("MCP prompts/get refused or failed: %s", type(error).__name__)
            raise to_mcp_error(error) from error
        return _as_prompt_result(result)

    return server


def _as_prompt_result(result: Any) -> GetPromptResult:
    """Normalize one renderer result into the MCP prompt result."""
    if isinstance(result, GetPromptResult):
        return result
    if isinstance(result, Mapping) and "messages" in result:
        messages = [
            PromptMessage(
                role=str(message.get("role", "user")),  # type: ignore[arg-type]
                content=TextContent(type="text", text=_as_text(message.get("content", ""))),
            )
            for message in result["messages"]
        ]
        return GetPromptResult(
            description=str(result.get("description", "")),
            messages=messages,
        )
    return GetPromptResult(
        messages=[
            PromptMessage(
                role="user",
                content=TextContent(type="text", text=_as_text(result)),
            )
        ]
    )


@asynccontextmanager
async def _stdio_streams() -> AsyncIterator[tuple[Any, Any]]:
    async with stdio_server() as (read_stream, write_stream):
        yield read_stream, write_stream


async def run_stdio(gateway: McpGateway, *, principal: str) -> None:
    """Serve ``orbit-mcp`` over stdio until the client closes the session.

    This is the v1 transport (arch. 13 §3.1): the client launches the process;
    no port is opened (GLOB-001).
    """
    server = create_mcp_server(gateway, principal=principal)
    async with _stdio_streams() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(),
        )


def mount_streamable_http(app: Any, gateway: McpGateway) -> None:
    """Mount the Streamable HTTP transport on the central ASGI app.

    **Post-v1 frontier** (arch. 13 §3.1, OQ-05): the remote transport needs a
    revocable per-client token that this phase does not implement
    (:meth:`McpGateway.resolve_http_principal`). The function exists so the
    boundary is explicit and testable: it refuses instead of silently
    falling back to the stdio loopback trust.

    Raises:
        McpPrincipalError: Always, in v1.
    """
    raise McpPrincipalError(
        "The Streamable HTTP transport of orbit-mcp is not implemented in v1 "
        "(arch. 13 §3.1); the central ASGI app is unchanged (GLOB-001)"
    )
