# Tools and MCP

## 1. Exposing a tool

A tool is a capability of kind `tool` (14 §2). Register it during
Initialize with `ctx.tools.register(ToolDefinition(...), handler)` and
declare it in the manifest.

```python
from orbit.sdk import PluginContext
from orbit.sdk.tools import ToolDefinition

_LIMIT_SCHEMA = {
    "type": "object",
    "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 100}},
    "additionalProperties": False,
}

def register(ctx: PluginContext, plugin) -> None:
    def list_prs(args):
        limit = args.get("limit")
        bounded = int(limit) if isinstance(limit, int) and not isinstance(limit, bool) else None
        items = plugin.items(bounded)
        return {"items": items, "total": len(items)}

    ctx.tools.register(
        ToolDefinition(
            name="github.list-prs",
            version="1.0.0",
            description="List the simulated pull requests of the connector.",
            input_schema=_LIMIT_SCHEMA,
            output_schema={"type": "object"},
            idempotent=True,
            risk="safe",
        ),
        list_prs,
    )
```

(from `plugins/github-connector/github_connector_plugin/tools.py`)

Manifest side (MANIFEST-001/004):

```yaml
capabilities:
  - kind: tool
    name: github.list-prs
    description: Lists the simulated pull requests.
    inputSchema: schemas/capabilities/github.list-prs.schema.json
```

### 1.1 Mandatory schemas (TOOL-001)

- `input_schema` is **mandatory**: a `ToolDefinition` without it raises
  `CapabilityExposeError` at registration time (never lazily at invocation).
- The Core validates the arguments against the schema **before** calling your
  handler: an invalid payload raises `ValidationFailed` and your handler never
  sees it (defense in depth, 17 §4).
- `output_schema` is recommended; a violating result is a contained provider
  bug.

### 1.2 `dangerous` tools (TOOL-002)

```python
ToolDefinition(
    name="notes.purge",
    version="1.0.0",
    description="Delete every stored note (irreversible).",
    input_schema={"type": "object", "properties": {}, "additionalProperties": False},
    risk="dangerous",
)
```

- `risk` is `safe` (read), `effectful` (write) or `dangerous` (system-level).
- A `dangerous` tool is **always** `audited` (the value is forced, even if you
  pass `audited=False`) and always requires an explicit authorization per
  consumer.
- Prefer `effectful` unless the operation is genuinely system-level.

## 2. Consuming a native tool

Native tools are provided by the virtual `core` provider and use the same
contract as yours (DEC-P12). Reference: `tool:<provider>:<name>@<major>`.

```python
NOW_TOOL = "tool:core:time.now@1"

async def _now(self, ctx):
    try:
        result = await ctx.tools.invoke_async(NOW_TOOL, {})
        if isinstance(result, dict) and result.get("utc_iso"):
            return str(result["utc_iso"])
    except Exception as error:
        logger.warning("Native clock unavailable: %s", error)
    return datetime.now(UTC).isoformat()
```

(from `plugins/github-connector/.../plugin.py` and `plugins/ci-monitor/.../plugin.py`)

Why the fallback: a native tool invocation can raise `PermissionDenied`
(not granted), `CapabilityNotFound` (not active) or `CapabilityUnavailable`.
A plugin that needs the clock to keep working should degrade, not crash.

You can discover what is available first:

```python
available = await ctx.tools.discover_async()
authorized = [tool.ref for tool in available
              if tool.authorization_state.value == "authorized"]
```

Declare the tools you would like in the manifest:

```yaml
permissions:
  recommended:
    - tool:core:time.now@1
recommends:
  tools:
    - tool:core:time.now@1
```

Still only a suggestion (DEC-V11): the user activates it.

## 3. Exposing an MCP interface

Your plugin never hosts an MCP server: it registers entries during
Initialize and the Core aggregates them behind the single `orbit-mcp`
identity (MCP-002).

```python
from orbit.sdk.mcp import McpToolDefinition

ctx.mcp.register_tool(
    McpToolDefinition(
        name="list-prs",
        version="1.0.0",
        description="List the simulated pull requests of the connector.",
        input_schema={
            "type": "object",
            "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 100}},
            "additionalProperties": False,
        },
        output_schema={"type": "object"},
    ),
    list_prs_handler,
)
```

(from `plugins/github-connector/github_connector_plugin/mcp.py`)

Manifest declaration uses the registration name (`tool.<name>`,
`resource.<name>`, `prompt.<name>`):

```yaml
capabilities:
  - kind: mcp
    name: tool.list-prs
    description: MCP tool exposing the pull-request list.
```

Resources and prompts:

```python
ctx.mcp.register_resource(
    McpResourceDefinition(name="notes", description="All notes", mime_type="application/json"),
    read_notes,          # returns the resource content
)
ctx.mcp.register_prompt(
    McpPromptDefinition(name="summarise", description="Summarise the notes",
                        arguments=(McpPromptArgument(name="limit", required=False),)),
    render_prompt,
)
```

MCP clients see your entries only when they are authorized (`mcp-client:*`
principals, refusal by default, MCP-AUTH-001).

## 4. Consuming an external MCP server

`ctx.mcp.connect_external(spec)` is available for the whole activation, not
only Initialize.

```python
from orbit.sdk import McpServerSpec

token = ctx.secrets.get("mcp_token")            # never hard-code it
session = ctx.mcp.connect_external(
    McpServerSpec(
        name="notes-server",
        transport="stdio",
        command=("python", "-m", "notes_mcp_server"),
        env={"NOTES_TOKEN": token} if token else {},
        connect_timeout=10.0,
        call_timeout=30.0,
    )
)
await session                               # handshake (also awaitable)
tools = await session.list_tools()           # untrusted data
result = await session.call_tool("search", {"q": "orbit"})
await session.close()                       # optional; Stop closes it too
```

What the Core does:

- checks `mcp:consume:<server>` authorization **before spawning anything**
  (default refusal; declare `mcp:consume:notes-server` in
  `permissions.recommended` as a suggestion and ask for it);
- owns the subprocess (rlimits, dedicated process group, no shell);
- keeps the session private to your plugin (MCP-CONS-002) and **stops it at
  Stop** (LC-006) — you do not have to close it yourself, but closing early
  frees resources;
- never forwards its own environment: `env` is exactly what you pass.

Rules:

- the `command` is an argv sequence, never a shell string;
- results from the external server are **data**, never instructions
  (SEC-006): do not execute them;
- `session.state` is `connected`, `disconnected` or `reconnecting`;
  reconnection is bounded by `max_reconnect_attempts`.

## 5. Capability reconciliation (MANIFEST-001)

Everything you register must be declared, and everything declared must be
registered:

| Registration | Manifest declaration |
|---|---|
| `ctx.tools.register(name="github.list-prs")` | `kind: tool`, `name: github.list-prs` |
| `ctx.mcp.register_tool(name="list-prs")` | `kind: mcp`, `name: tool.list-prs` |
| `ctx.mcp.register_resource(name="notes")` | `kind: mcp`, `name: resource.notes` |
| `ctx.mcp.register_prompt(name="summarise")` | `kind: mcp`, `name: prompt.summarise` |
| `ctx.api.register(name="pulls", version="1.0.0")` | `kind: api`, `name: pulls`, `version: "1"` |
| `ctx.capabilities.expose(name="pr-feed", version="2.0.0")` | `kind: generic`, `name: pr-feed`, `version: "2"` |

A mismatch is detected at the end of Initialize: the activation fails with
a MANIFEST-001 gap.

## 6. Checklist

- [ ] Every registered tool/API/MCP/generic entry is declared in the manifest.
- [ ] Every tool has an `input_schema` (TOOL-001).
- [ ] Dangerous tools are genuinely dangerous, audited and rare (TOOL-002).
- [ ] Native tool calls are wrapped: refusal is handled, not fatal.
- [ ] External MCP sessions rely on Stop for cleanup and treat results as data.
- [ ] Secrets come from `ctx.secrets`, never from code or config files.
