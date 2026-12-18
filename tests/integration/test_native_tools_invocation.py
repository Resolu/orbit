"""Integration scenarios of the native tools (prompt 06-02 §8).

The scenarios run the **real** stack — StorageManager, AuditLog,
CapabilityRegistry, AuthorizationRegistry, PermissionManager (with the
configured safe list), ToolRegistry, ToolManager, EventBus — behind the
real SDK proxies, with the native tools registered through the exact
bootstrap entry point (:func:`register_native_tools`) on the ``core``
virtual provider:

1. nominal invocation of one tool of every category (dates, data, system,
   HTTP, files, archives) with the schema respected and the audit
   produced for the ``effectful`` tools (12 §7);
2. sandbox failures (§8.2, mandatory): traversal ``..``, absolute path
   outside the roots, symlink escape (direct and intermediate), zip-slip
   at extraction — each refused with a typed error and journaled;
3. default refusal (§8.3): a consumer without activation is
   ``PermissionDenied`` on a non-listed tool; the configured safe list
   auto-authorizes **only** its own tools;
4. neutrality (§8.4, DEC-P12): a ``core``-registered handler that exceeds
   the timeout receives ``OperationTimeout`` like a plugin tool; a native
   refusal is audited identically; and the invocation chain sources
   carry no ``provider == "core"`` branch at all;
5. outgoing HTTP (§8.6): timeout applied, response bounded, nothing
   outside the tool definition (schemes, methods, headers);
6. quotas (§8 "plus"): the native invocations count in the shared
   per-(consumer, capability) window;
7. compatibility (§8.7): the references are the canonical
   ``tool:core:<name>@1`` and stay stable through discovery.
"""

from __future__ import annotations

import asyncio
import io
import json
import threading
import time
import zipfile
from collections.abc import Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from orbit.core.config.schema import DEFAULT_SAFE_NATIVE_TOOLS
from orbit.core.events.bus import EventBus
from orbit.core.permissions.audit import AuditAction, AuditLog
from orbit.core.permissions.authorization import AuthorizationRegistry, GrantRequest
from orbit.core.permissions.capabilities import CapabilityRegistry
from orbit.core.permissions.manager import PermissionManager, PermissionOptions
from orbit.core.permissions.quotas import QuotaEnforcer, QuotaOptions
from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.sdkhost.capabilities import SdkCapabilitiesProvider
from orbit.core.sdkhost.invocation import InvocationOptions
from orbit.core.storage.manager import StorageManager
from orbit.core.tools.manager import ToolManager
from orbit.core.tools.native import register_native_tools
from orbit.core.tools.registry import ToolRegistry
from orbit.sdk._host import SdkProviders
from orbit.sdk.context import PluginContext
from orbit.sdk.errors import (
    CapabilityNotFound,
    OperationTimeout,
    PermissionDenied,
    QuotaExceeded,
    ToolError,
    ValidationFailed,
)
from orbit.sdk.tools import ToolDefinition

pytestmark = pytest.mark.integration

_TEST_QUOTAS = QuotaOptions(rate_per_minute=200)

#: Oversized answer of the local fixture server (2 MiB — above the 1 MiB
#: response bound of http.fetch, under every other limit).
_BIG_BODY = b"x" * (2 * 1024 * 1024)


class NativeToolsStack:
    """The real tool stack with the native tools registered on ``core``."""

    def __init__(
        self,
        home: Path,
        *,
        safe_native_tools: frozenset[str] = frozenset(DEFAULT_SAFE_NATIVE_TOOLS),
        allowed_extra_dirs: tuple[str, ...] = (),
        quota_options: QuotaOptions | None = None,
    ) -> None:
        self.home = home
        self.storage = StorageManager(home)
        self._safe_native_tools = safe_native_tools
        self._allowed_extra_dirs = allowed_extra_dirs
        self._quota_options = quota_options

    async def start(self) -> None:
        await self.storage.start()
        self.audit = AuditLog(self.storage)
        await self.audit.start()
        self.capabilities = CapabilityRegistry(self.storage)
        await self.capabilities.start()
        self.authorization = AuthorizationRegistry(self.storage, self.audit)
        await self.authorization.start()
        self.manager = PermissionManager(
            capability_registry=self.capabilities,
            authorization_registry=self.authorization,
            audit_log=self.audit,
            options=PermissionOptions(safe_native_tools=self._safe_native_tools),
        )
        await self.manager.start()
        self.bus = EventBus()
        await self.bus.start()
        self.tool_registry = ToolRegistry(self.storage)
        await self.tool_registry.start()
        shared_quota = QuotaEnforcer(self._quota_options or _TEST_QUOTAS)
        self.capabilities_provider = SdkCapabilitiesProvider(
            self.capabilities,
            self.bus,
            permission_manager=self.manager,
            audit_log=self.audit,
            invocation_options=InvocationOptions(handler_timeout_seconds=1.0),
            quota_enforcer=shared_quota,
        )
        self.tool_manager = ToolManager(
            tool_registry=self.tool_registry,
            capability_registry=self.capabilities,
            permission_manager=self.manager,
            audit_log=self.audit,
            event_bus=self.bus,
            quota_enforcer=shared_quota,
        )
        await self.tool_manager.start()
        # The bootstrap wiring of prompt 06-02: the same loop, the same
        # provider, the same registration path as any plugin tool.
        loop = asyncio.get_running_loop()
        self.capabilities_provider.set_host_loop(loop)
        self.tool_manager.set_capabilities_provider(self.capabilities_provider)
        self.tool_manager.set_host_loop(loop)
        self.native_refs = register_native_tools(
            self.tool_manager,
            data_root=self.storage.paths.data_dir,
            allowed_extra_dirs=self._allowed_extra_dirs,
        )

    async def aclose(self) -> None:
        await self.tool_manager.stop()
        await self.tool_registry.stop()
        await self.manager.stop()
        await self.authorization.stop()
        await self.capabilities.stop()
        await self.audit.stop()
        await self.bus.stop()
        await self.storage.stop()

    # ------------------------------------------------------------ helpers ---

    def context(self, plugin_id: str) -> PluginContext:
        providers = SdkProviders(
            capabilities=self.capabilities_provider,  # type: ignore[arg-type]
            tools=self.tool_manager,  # type: ignore[arg-type]
        )
        return PluginContext(
            plugin_id=plugin_id,
            plugin_version="1.0.0",
            instance_id=f"{plugin_id}-instance",
            providers=providers,
        )

    def grant(self, ref: str, consumer: str = "plugin:consumer") -> Any:
        return self.authorization.grant(
            GrantRequest(
                consumer=consumer,
                capability=parse_capability_ref(ref),
                granted_by="user",
                reason="Integration scenario",
            )
        )

    def ref_of(self, name: str) -> str:
        return f"tool:core:{name}@1"

    def tool_entries(self, principal: str) -> list[Any]:
        return [
            entry
            for entry in self.audit.query(principal=principal)
            if entry.action == AuditAction.TOOL_INVOKED.value
        ]


@pytest.fixture(name="native_stack")
async def _native_stack(tmp_path: Path):
    stack = NativeToolsStack(tmp_path / "home")
    await stack.start()
    try:
        yield stack
    finally:
        await stack.aclose()


# ----------------------------------------------------------- 1. nominal ---


async def test_time_tools_answer_in_utc_by_default(native_stack: NativeToolsStack) -> None:
    consumer = native_stack.context("consumer")
    result = consumer.tools.invoke(native_stack.ref_of("time.now"), {})
    assert result["utc_iso"].endswith("+00:00")
    assert result["timezone"] == "UTC"
    assert result["epoch_ms"] > 0
    localised = consumer.tools.invoke(native_stack.ref_of("time.now"), {"tz": "Europe/Paris"})
    assert localised["timezone"] == "Europe/Paris"
    with pytest.raises(ValidationFailed, match=r"[Uu]nknown timezone"):
        consumer.tools.invoke(native_stack.ref_of("time.now"), {"tz": "Mars/Olympus"})


async def test_time_convert_reads_iso_and_epoch(native_stack: NativeToolsStack) -> None:
    consumer = native_stack.context("consumer")
    result = consumer.tools.invoke(
        native_stack.ref_of("time.convert"), {"value": "2026-12-11T10:00:00Z", "tz": "UTC"}
    )
    assert result["utc_iso"] == "2026-12-11T10:00:00+00:00"
    epoch = consumer.tools.invoke(native_stack.ref_of("time.convert"), {"value": 0})
    assert epoch["utc_iso"].startswith("1970-01-01T00:00:00")
    with pytest.raises(ValidationFailed):
        consumer.tools.invoke(native_stack.ref_of("time.convert"), {"value": "not a date"})


async def test_json_tools_round_trip_and_query(native_stack: NativeToolsStack) -> None:
    consumer = native_stack.context("consumer")
    parsed = consumer.tools.invoke(
        native_stack.ref_of("json.parse"), {"text": '{"items": [{"id": 7}, {"id": 8}]}'}
    )
    assert parsed == {"value": {"items": [{"id": 7}, {"id": 8}]}}
    text = consumer.tools.invoke(
        native_stack.ref_of("json.serialize"), {"value": parsed["value"], "indent": 2}
    )
    assert json.loads(text["text"]) == parsed["value"]
    hit = consumer.tools.invoke(
        native_stack.ref_of("json.query"), {"value": parsed["value"], "path": "items.1.id"}
    )
    assert hit == {"found": True, "value": 8}
    miss = consumer.tools.invoke(
        native_stack.ref_of("json.query"), {"value": parsed["value"], "path": "items.9.id"}
    )
    assert miss == {"found": False, "value": None}
    with pytest.raises(ValidationFailed, match="not valid JSON"):
        consumer.tools.invoke(native_stack.ref_of("json.parse"), {"text": "{oops"})


async def test_csv_tools_round_trip(native_stack: NativeToolsStack) -> None:
    native_stack.grant(native_stack.ref_of("csv.parse"))
    native_stack.grant(native_stack.ref_of("csv.serialize"))
    consumer = native_stack.context("consumer")
    parsed = consumer.tools.invoke(
        native_stack.ref_of("csv.parse"), {"text": "name,role\nada,admin\nbob,user\n"}
    )
    assert parsed == {
        "fields": ["name", "role"],
        "rows": [["ada", "admin"], ["bob", "user"]],
    }
    text = consumer.tools.invoke(
        native_stack.ref_of("csv.serialize"), {"fields": ["a"], "rows": [["1"], ["2"]]}
    )
    assert text["text"] == "a\n1\n2\n"


async def test_xml_tools_round_trip_and_dtd_refusal(native_stack: NativeToolsStack) -> None:
    native_stack.grant(native_stack.ref_of("xml.parse"))
    native_stack.grant(native_stack.ref_of("xml.serialize"))
    consumer = native_stack.context("consumer")
    document = '<root a="1"><child>text</child></root>'
    parsed = consumer.tools.invoke(native_stack.ref_of("xml.parse"), {"text": document})
    assert parsed["node"]["tag"] == "root"
    assert parsed["node"]["children"][0]["text"] == "text"
    serialised = consumer.tools.invoke(
        native_stack.ref_of("xml.serialize"), {"node": parsed["node"]}
    )
    assert "child" in serialised["text"]
    # The declared security restriction (XXE / billion laughs, arch. 17 §4).
    with pytest.raises(ValidationFailed, match="DTD"):
        consumer.tools.invoke(
            native_stack.ref_of("xml.parse"),
            {
                "text": '<!DOCTYPE root [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><root>&xxe;</root>'
            },
        )


async def test_system_info_exposes_only_the_declared_fields(
    native_stack: NativeToolsStack,
) -> None:
    native_stack.grant(native_stack.ref_of("system.info"))
    consumer = native_stack.context("consumer")
    result = consumer.tools.invoke(native_stack.ref_of("system.info"), {})
    assert set(result) == {
        "python_version",
        "python_implementation",
        "platform_system",
        "platform_release",
        "platform_machine",
        "cpu_count",
        "orbit_core_version",
        "orbit_sdk_version",
    }
    # Arch. 17 §4: no environment disclosure, no hostname, no paths.
    blob = json.dumps(result)
    assert "HOME" not in blob
    assert "PATH" not in blob
    assert str(native_stack.home) not in blob


async def test_every_effectful_invocation_is_audited(native_stack: NativeToolsStack) -> None:
    native_stack.grant(native_stack.ref_of("file.write"))
    consumer = native_stack.context("consumer")
    # A safe, non-audited tool journals no TOOL_INVOKED entry...
    consumer.tools.invoke(native_stack.ref_of("json.parse"), {"text": "1"})
    assert native_stack.tool_entries("plugin:consumer") == []
    # ... while every effectful one does (12 §7).
    consumer.tools.invoke(
        native_stack.ref_of("file.write"), {"path": "audit-proof.txt", "content": "x"}
    )
    entries = native_stack.tool_entries("plugin:consumer")
    assert [entry.result for entry in entries] == ["success"]
    assert entries[0].object == native_stack.ref_of("file.write")
    assert entries[0].details["risk"] == "effectful"


# ------------------------------------------------- 2. sandbox failures ---


async def test_file_round_trip_inside_the_sandbox(native_stack: NativeToolsStack) -> None:
    native_stack.grant(native_stack.ref_of("file.write"))
    native_stack.grant(native_stack.ref_of("file.read"))
    native_stack.grant(native_stack.ref_of("file.rename"))
    native_stack.grant(native_stack.ref_of("file.list"))
    consumer = native_stack.context("consumer")
    consumer.tools.invoke(
        native_stack.ref_of("file.write"),
        {"path": "notes/deep/hello.txt", "content": "hello orbit", "create_dirs": True},
    )
    read = consumer.tools.invoke(native_stack.ref_of("file.read"), {"path": "notes/deep/hello.txt"})
    assert read == {"content": "hello orbit", "size": 11, "truncated": False}
    consumer.tools.invoke(
        native_stack.ref_of("file.rename"),
        {"path": "notes/deep/hello.txt", "new_path": "notes/renamed.txt"},
    )
    listing = consumer.tools.invoke(native_stack.ref_of("file.list"), {"path": "notes"})
    assert [entry["name"] for entry in listing["entries"]] == ["deep", "renamed.txt"]


async def test_file_list_without_path_answers_the_data_root(native_stack: NativeToolsStack) -> None:
    native_stack.grant(native_stack.ref_of("file.list"))
    native_stack.grant(native_stack.ref_of("file.write"))
    consumer = native_stack.context("consumer")
    consumer.tools.invoke(
        native_stack.ref_of("file.write"), {"path": "root-level.txt", "content": "x"}
    )
    listing = consumer.tools.invoke(native_stack.ref_of("file.list"), {})
    names = [entry["name"] for entry in listing["entries"]]
    assert "root-level.txt" in names
    # Every answered entry stays inside the sandbox by construction.
    assert all(entry["kind"] in ("file", "directory", "other") for entry in listing["entries"])


async def test_traversal_and_outside_paths_are_refused_and_journaled(
    native_stack: NativeToolsStack, caplog: pytest.LogCaptureFixture
) -> None:
    native_stack.grant(native_stack.ref_of("file.read"))
    native_stack.grant(native_stack.ref_of("file.write"))
    consumer = native_stack.context("consumer")
    for tool, args in (
        (native_stack.ref_of("file.read"), {"path": "../../etc/passwd"}),
        (native_stack.ref_of("file.write"), {"path": "../outside.txt", "content": "x"}),
    ):
        with pytest.raises(ValidationFailed, match="sandbox"):
            consumer.tools.invoke(tool, args)
    # Absolute path outside the allowed roots.
    with pytest.raises(ValidationFailed, match="sandbox"):
        consumer.tools.invoke(native_stack.ref_of("file.read"), {"path": "/etc/passwd"})
    # Every refusal is journaled: the audit trail of the audited tool and
    # the Core-side warning of the sandbox.
    entries = native_stack.tool_entries("plugin:consumer")
    assert [entry.result for entry in entries] == ["validation_failed"] * 3
    assert any("File sandbox violation refused" in message for message in caplog.messages)


async def test_symlink_escape_is_refused(native_stack: NativeToolsStack, tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("secret", encoding="utf-8")
    outside_dir = tmp_path / "outside-dir"
    outside_dir.mkdir()
    data = native_stack.storage.paths.data_dir
    (data / "direct-link.txt").symlink_to(secret)
    (data / "via-dir").symlink_to(outside_dir)
    native_stack.grant(native_stack.ref_of("file.read"))
    native_stack.grant(native_stack.ref_of("file.write"))
    consumer = native_stack.context("consumer")
    with pytest.raises(ValidationFailed, match="sandbox"):
        consumer.tools.invoke(native_stack.ref_of("file.read"), {"path": "direct-link.txt"})
    with pytest.raises(ValidationFailed, match="sandbox"):
        consumer.tools.invoke(
            native_stack.ref_of("file.write"), {"path": "via-dir/new.txt", "content": "x"}
        )


async def test_absolute_path_inside_an_allowed_extra_dir_is_accepted(
    tmp_path: Path,
) -> None:
    allowed = tmp_path / "workspace"
    (allowed / "project").mkdir(parents=True)
    (allowed / "project" / "notes.md").write_text("work", encoding="utf-8")
    stack = NativeToolsStack(tmp_path / "home", allowed_extra_dirs=(str(allowed),))
    await stack.start()
    try:
        stack.grant(stack.ref_of("file.read"))
        consumer = stack.context("consumer")
        result = consumer.tools.invoke(
            stack.ref_of("file.read"), {"path": str(allowed / "project" / "notes.md")}
        )
        assert result["content"] == "work"
    finally:
        await stack.aclose()


# --------------------------------------------------- 3. default refusal ---


async def test_a_consumer_without_activation_is_denied(native_stack: NativeToolsStack) -> None:
    consumer = native_stack.context("lonely")
    with pytest.raises(PermissionDenied):
        consumer.tools.invoke(native_stack.ref_of("file.read"), {"path": "x.txt"})
    with pytest.raises(PermissionDenied):
        consumer.tools.invoke(native_stack.ref_of("http.fetch"), {"url": "http://127.0.0.1:1/"})
    # The refusal is audited by the permission engine (PERM-007) and by
    # the audited tool (TOOL_INVOKED "denied").
    entries = [
        entry
        for entry in native_stack.audit.query(principal="plugin:lonely")
        if entry.action == AuditAction.ACCESS_DENIED.value
    ]
    assert len(entries) == 2
    assert [entry.result for entry in native_stack.tool_entries("plugin:lonely")] == [
        "denied",
        "denied",
    ]


async def test_the_safe_list_auto_authorizes_only_its_own_tools(
    native_stack: NativeToolsStack,
) -> None:
    consumer = native_stack.context("consumer")
    # Clock/JSON (the configured default list): allowed without a grant.
    assert consumer.tools.is_authorized(native_stack.ref_of("time.now")) is True
    consumer.tools.invoke(native_stack.ref_of("json.parse"), {"text": "[1]"})
    # A ``safe`` tool outside the list (CSV, XML, system.info): refused.
    with pytest.raises(PermissionDenied):
        consumer.tools.invoke(native_stack.ref_of("csv.parse"), {"text": "a\n"})
    with pytest.raises(PermissionDenied):
        consumer.tools.invoke(native_stack.ref_of("xml.parse"), {"text": "<a/>"})
    with pytest.raises(PermissionDenied):
        consumer.tools.invoke(native_stack.ref_of("system.info"), {})


async def test_an_empty_safe_list_refuses_even_the_trivial_tools(tmp_path: Path) -> None:
    stack = NativeToolsStack(tmp_path / "home", safe_native_tools=frozenset())
    await stack.start()
    try:
        consumer = stack.context("consumer")
        with pytest.raises(PermissionDenied):
            consumer.tools.invoke(stack.ref_of("time.now"), {})
        # ... and a grant restores the access (the safe list is a policy
        # exception, grants stay the human decision path).
        stack.grant(stack.ref_of("time.now"))
        assert consumer.tools.invoke(stack.ref_of("time.now"), {})["timezone"] == "UTC"
    finally:
        await stack.aclose()


async def test_the_safe_list_is_honoured_from_the_configuration(tmp_path: Path) -> None:
    stack = NativeToolsStack(tmp_path / "home", safe_native_tools=frozenset({"csv.parse"}))
    await stack.start()
    try:
        consumer = stack.context("consumer")
        consumer.tools.invoke(stack.ref_of("csv.parse"), {"text": "a,b\n1,2\n"})
        with pytest.raises(PermissionDenied):
            consumer.tools.invoke(stack.ref_of("time.now"), {})
    finally:
        await stack.aclose()


# ------------------------------------------------------- 4. neutrality ---


async def test_a_core_handler_that_exceeds_the_timeout_times_out_like_a_plugin_tool(
    native_stack: NativeToolsStack,
) -> None:
    """DEC-P12: the chain is provider-agnostic — a tool registered on the
    ``core`` provider receives the canonical ``OperationTimeout`` of the
    pipeline, exactly like a plugin tool with the same handler."""

    def slow_handler(args: Mapping[str, Any]) -> dict[str, Any]:
        time.sleep(5.0)
        return {}

    core_definition = ToolDefinition(
        name="test.slow-native",
        version="1.0.0",
        description="A slow core tool for the neutrality scenario.",
        input_schema={"type": "object"},
        risk="effectful",
        audited=True,
    )
    plugin_definition = ToolDefinition(
        name="test.slow-plugin",
        version="1.0.0",
        description="A slow plugin tool for the neutrality scenario.",
        input_schema={"type": "object"},
        risk="effectful",
        audited=True,
    )
    core_ref = native_stack.tool_manager.register_tool(
        plugin_id="core", plugin_version="0.1.0", definition=core_definition, handler=slow_handler
    )
    plugin_ref = native_stack.tool_manager.register_tool(
        plugin_id="provider-a",
        plugin_version="1.0.0",
        definition=plugin_definition,
        handler=slow_handler,
    )
    native_stack.grant(core_ref)
    native_stack.grant(plugin_ref)
    consumer = native_stack.context("consumer")
    started = time.monotonic()
    with pytest.raises(OperationTimeout, match="timed out"):
        consumer.tools.invoke(core_ref, {}, timeout=0.2)
    with pytest.raises(OperationTimeout, match="timed out"):
        consumer.tools.invoke(plugin_ref, {}, timeout=0.2)
    assert time.monotonic() - started < 3.0
    # Both failures are audited identically (result "timeout").
    results = sorted(
        (entry.object, entry.result) for entry in native_stack.tool_entries("plugin:consumer")
    )
    assert results == [(core_ref, "timeout"), (plugin_ref, "timeout")]


async def test_a_withdrawn_native_tool_without_grant_stays_permission_denied(
    native_stack: NativeToolsStack,
) -> None:
    """Error ordering neutrality (arch. 11 §5/§6): the authorization
    decision never leaks the liveness — the withdrawn ``core`` tool is
    ``PermissionDenied`` for an ungranted consumer and
    ``CapabilityNotFound`` for a granted one, like any plugin tool."""
    native_stack.tool_manager.withdraw_tool("core", native_stack.ref_of("file.read"))
    stranger = native_stack.context("stranger")
    with pytest.raises(PermissionDenied):
        stranger.tools.invoke(native_stack.ref_of("file.read"), {"path": "x.txt"})
    native_stack.grant(native_stack.ref_of("file.read"), consumer="plugin:granted")
    granted = native_stack.context("granted")
    with pytest.raises(CapabilityNotFound):
        granted.tools.invoke(native_stack.ref_of("file.read"), {"path": "x.txt"})


def test_the_invocation_chain_has_no_core_branch() -> None:
    """The structural neutrality guard: neither the invocation pipeline,
    the ToolManager, the capabilities provider nor the capability registry
    may branch on ``provider == "core"`` (prompt §6, DEC-P12).

    The safe-list policy of the PermissionManager is excluded on purpose:
    it is the documented default policy of arch. 12 §3, not the
    invocation chain."""
    import inspect

    from orbit.core.permissions import capabilities as capabilities_module
    from orbit.core.sdkhost import capabilities as provider_module
    from orbit.core.sdkhost import invocation as invocation_module
    from orbit.core.tools import manager as manager_module

    guarded = (
        inspect.getsource(invocation_module),
        inspect.getsource(manager_module),
        inspect.getsource(provider_module),
        inspect.getsource(capabilities_module),
    )
    for source in guarded:
        assert '== "core"' not in source
        assert "provider == 'core'" not in source


# ------------------------------------------------------- 5. outgoing HTTP ---


class _FetchHandler(BaseHTTPRequestHandler):
    """A tiny local HTTP server: echo, oversized body, slow endpoint,
    redirect chain — the fixtures of the http.fetch scenarios."""

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def do_GET(self) -> None:
        if self.path == "/big":
            self.send_response(200)
            self.send_header("Content-Length", str(len(_BIG_BODY)))
            self.end_headers()
            self.wfile.write(_BIG_BODY)
        elif self.path == "/slow":
            time.sleep(5.0)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"finally")
        elif self.path == "/status":
            self.send_response(404)
            self.send_header("Content-Length", "9")
            self.end_headers()
            self.wfile.write(b"not found")
        elif self.path == "/hop":
            self.send_response(302)
            self.send_header("Location", "/hop-final")
            self.end_headers()
        elif self.path.startswith("/chain"):
            # An endless redirect chain: the tool must cap it.
            self.send_response(302)
            self.send_header("Location", "/chain-next")
            self.end_headers()
        elif self.path == "/chain-next":
            self.send_response(302)
            self.send_header("Location", "/chain-next")
            self.end_headers()
        elif self.path == "/hop-final":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"landed")
        else:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"echo": body.decode("utf-8", errors="replace")}).encode())


@pytest.fixture(name="http_server")
def _http_server() -> Any:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FetchHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def _url(server: Any, path: str) -> str:
    host, port = server.server_address[:2]
    return f"http://{host}:{port}{path}"


async def test_http_fetch_get_and_echo(native_stack: NativeToolsStack, http_server: Any) -> None:
    native_stack.grant(native_stack.ref_of("http.fetch"))
    consumer = native_stack.context("consumer")
    result = consumer.tools.invoke(
        native_stack.ref_of("http.fetch"), {"url": _url(http_server, "/")}
    )
    assert result["status"] == 200
    assert result["truncated"] is False
    echo = consumer.tools.invoke(
        native_stack.ref_of("http.fetch"),
        {"url": _url(http_server, "/echo"), "method": "POST", "body": "ping"},
    )
    assert json.loads(echo["body"]) == {"echo": "ping"}


async def test_http_fetch_timeout_is_applied(
    native_stack: NativeToolsStack, http_server: Any
) -> None:
    native_stack.grant(native_stack.ref_of("http.fetch"))
    consumer = native_stack.context("consumer")
    started = time.monotonic()
    with pytest.raises(ToolError, match="timed out"):
        consumer.tools.invoke(
            native_stack.ref_of("http.fetch"),
            {"url": _url(http_server, "/slow"), "timeout_seconds": 0.3},
        )
    assert time.monotonic() - started < 3.0


async def test_http_fetch_response_is_bounded(
    native_stack: NativeToolsStack, http_server: Any
) -> None:
    native_stack.grant(native_stack.ref_of("http.fetch"))
    consumer = native_stack.context("consumer")
    result = consumer.tools.invoke(
        native_stack.ref_of("http.fetch"), {"url": _url(http_server, "/big")}
    )
    assert result["truncated"] is True
    assert len(result["body"].encode("utf-8", errors="replace")) == 1_048_576


async def test_http_fetch_answers_non_2xx_with_the_status(
    native_stack: NativeToolsStack, http_server: Any
) -> None:
    native_stack.grant(native_stack.ref_of("http.fetch"))
    consumer = native_stack.context("consumer")
    result = consumer.tools.invoke(
        native_stack.ref_of("http.fetch"), {"url": _url(http_server, "/status")}
    )
    assert result["status"] == 404
    assert result["body"] == "not found"


async def test_http_fetch_never_leaves_its_definition(
    native_stack: NativeToolsStack, http_server: Any
) -> None:
    """§8.6: no request outside the tool definition — schemes, methods and
    managed headers are refused before any connection is opened."""
    native_stack.grant(native_stack.ref_of("http.fetch"))
    consumer = native_stack.context("consumer")
    with pytest.raises(ValidationFailed, match="http and https"):
        consumer.tools.invoke(native_stack.ref_of("http.fetch"), {"url": "file:///etc/passwd"})
    with pytest.raises(ValidationFailed, match="http and https"):
        consumer.tools.invoke(native_stack.ref_of("http.fetch"), {"url": "ftp://example.com/file"})
    with pytest.raises(ValidationFailed, match="method"):
        consumer.tools.invoke(
            native_stack.ref_of("http.fetch"), {"url": _url(http_server, "/"), "method": "TRACE"}
        )
    with pytest.raises(ValidationFailed, match="cannot be set"):
        consumer.tools.invoke(
            native_stack.ref_of("http.fetch"),
            {"url": _url(http_server, "/"), "headers": {"Host": "evil.example"}},
        )
    with pytest.raises(ValidationFailed, match="credentials"):
        consumer.tools.invoke(
            native_stack.ref_of("http.fetch"), {"url": "http://user:pass@127.0.0.1:1/"}
        )


async def test_http_fetch_follows_and_caps_redirects(
    native_stack: NativeToolsStack, http_server: Any
) -> None:
    native_stack.grant(native_stack.ref_of("http.fetch"))
    consumer = native_stack.context("consumer")
    # One hop is followed to the final answer...
    result = consumer.tools.invoke(
        native_stack.ref_of("http.fetch"), {"url": _url(http_server, "/hop")}
    )
    assert result["status"] == 200
    assert result["body"] == "landed"
    # ... an endless chain is capped: the tool refuses past its bound
    # instead of looping (arch. 16 §5 — every bounded operation has an
    # explicit consequence).
    with pytest.raises(ToolError, match="redirect"):
        consumer.tools.invoke(
            native_stack.ref_of("http.fetch"), {"url": _url(http_server, "/chain1")}
        )


# ------------------------------------------------------------- 6. quotas ---


async def test_native_invocations_count_in_the_shared_quota_window(
    tmp_path: Path,
) -> None:
    stack = NativeToolsStack(tmp_path / "home", quota_options=QuotaOptions(rate_per_minute=3))
    await stack.start()
    try:
        consumer = stack.context("consumer")
        for _ in range(3):
            consumer.tools.invoke(stack.ref_of("time.now"), {})
        with pytest.raises(QuotaExceeded):
            consumer.tools.invoke(stack.ref_of("time.now"), {})
        # Another consumer is never penalised (12 §8).
        other = stack.context("other")
        assert other.tools.invoke(stack.ref_of("time.now"), {})["timezone"] == "UTC"
    finally:
        await stack.aclose()


# ----------------------------------------------------------- 7. archives ---


async def test_archive_round_trip_inside_the_sandbox(native_stack: NativeToolsStack) -> None:
    native_stack.grant(native_stack.ref_of("file.write"))
    native_stack.grant(native_stack.ref_of("archive.create"))
    native_stack.grant(native_stack.ref_of("archive.extract"))
    consumer = native_stack.context("consumer")
    consumer.tools.invoke(
        native_stack.ref_of("file.write"),
        {"path": "pack/src/a.txt", "content": "alpha", "create_dirs": True},
    )
    consumer.tools.invoke(
        native_stack.ref_of("file.write"),
        {"path": "pack/src/b.txt", "content": "beta", "create_dirs": True},
    )
    consumer.tools.invoke(
        native_stack.ref_of("archive.create"),
        {"source_dir": "pack/src", "target": "pack/bundle.zip", "format": "zip"},
    )
    extracted = consumer.tools.invoke(
        native_stack.ref_of("archive.extract"),
        {"archive": "pack/bundle.zip", "target_dir": "pack/out", "format": "zip"},
    )
    assert extracted == {"entries": 2}
    assert (native_stack.storage.paths.data_dir / "pack" / "out" / "a.txt").read_text(
        encoding="utf-8"
    ) == "alpha"
    # The tar side of the same contract.
    consumer.tools.invoke(
        native_stack.ref_of("archive.create"),
        {"source_dir": "pack/src", "target": "pack/bundle.tar", "format": "tar"},
    )
    consumer.tools.invoke(
        native_stack.ref_of("archive.extract"),
        {"archive": "pack/bundle.tar", "target_dir": "pack/out-tar", "format": "tar"},
    )
    assert (native_stack.storage.paths.data_dir / "pack" / "out-tar" / "b.txt").read_text(
        encoding="utf-8"
    ) == "beta"


async def test_zip_slip_is_refused_at_extraction(
    native_stack: NativeToolsStack,
) -> None:
    """Mandatory failure case (prompt §12): a crafted archive whose member
    escapes the target directory is refused, nothing is written outside and
    the refusal is journaled."""
    data = native_stack.storage.paths.data_dir
    evil = data / "evil.zip"
    with zipfile.ZipFile(evil, "w") as archive:
        archive.writestr("../escaped.txt", "escaped")
    native_stack.grant(native_stack.ref_of("archive.extract"))
    consumer = native_stack.context("consumer")
    with pytest.raises(ValidationFailed, match="traverses upward"):
        consumer.tools.invoke(
            native_stack.ref_of("archive.extract"),
            {"archive": "evil.zip", "target_dir": "out", "format": "zip"},
        )
    assert not (data / "escaped.txt").exists()
    assert not (data / ".." / "escaped.txt").exists()
    entries = native_stack.tool_entries("plugin:consumer")
    assert [entry.result for entry in entries] == ["validation_failed"]


async def test_absolute_and_link_zip_members_are_refused(native_stack: NativeToolsStack) -> None:
    import tarfile as tar_module

    data = native_stack.storage.paths.data_dir
    # Absolute member name (zip form).
    absolute = data / "absolute.zip"
    with zipfile.ZipFile(absolute, "w") as archive:
        archive.writestr("/tmp/absolute-evil.txt", "x")
    # Link member (tar form): a symlink pointing outside.
    links = data / "links.tar"
    member = tar_module.TarInfo("outside-link")
    member.type = tar_module.SYMTYPE
    member.linkname = "/etc/passwd"
    with tar_module.open(links, "w") as archive:
        archive.addfile(member)
    # Absolute member (tar form).
    absolute_tar = data / "absolute.tar"
    member = tar_module.TarInfo("/tmp/absolute-evil.txt")
    member.size = 1
    with tar_module.open(absolute_tar, "w") as archive:
        archive.addfile(member, io.BytesIO(b"x"))
    native_stack.grant(native_stack.ref_of("archive.extract"))
    consumer = native_stack.context("consumer")
    with pytest.raises(ValidationFailed, match="absolute path"):
        consumer.tools.invoke(
            native_stack.ref_of("archive.extract"),
            {"archive": "absolute.zip", "target_dir": "out", "format": "zip"},
        )
    with pytest.raises(ValidationFailed, match="link member"):
        consumer.tools.invoke(
            native_stack.ref_of("archive.extract"),
            {"archive": "links.tar", "target_dir": "out", "format": "tar"},
        )
    with pytest.raises(ValidationFailed, match="absolute path"):
        consumer.tools.invoke(
            native_stack.ref_of("archive.extract"),
            {"archive": "absolute.tar", "target_dir": "out", "format": "tar"},
        )


async def test_archive_creation_refuses_symlinked_sources(native_stack: NativeToolsStack) -> None:
    """A symlink inside the source would pull outside content into the
    archive — refused before any read (arch. 17 §4)."""
    outside = native_stack.home.parent / "outside-leak.txt"
    outside.write_text("secret", encoding="utf-8")
    data = native_stack.storage.paths.data_dir
    (data / "pack").mkdir()
    (data / "pack" / "leak.txt").symlink_to(outside)
    native_stack.grant(native_stack.ref_of("archive.create"))
    consumer = native_stack.context("consumer")
    with pytest.raises(ValidationFailed, match="symlink"):
        consumer.tools.invoke(
            native_stack.ref_of("archive.create"),
            {"source_dir": "pack", "target": "pack.zip", "format": "zip"},
        )
    assert not (data / "pack.zip").exists()


# ------------------------------------------------------ 7bis. discovery ---


async def test_discovery_lists_the_native_tools_with_the_caller_state(
    native_stack: NativeToolsStack,
) -> None:
    consumer = native_stack.context("consumer")
    rows = {row.ref: row for row in consumer.tools.discover(pattern="file.*")}
    assert set(rows) == {
        native_stack.ref_of("file.read"),
        native_stack.ref_of("file.write"),
        native_stack.ref_of("file.rename"),
        native_stack.ref_of("file.list"),
    }
    assert rows[native_stack.ref_of("file.read")].risk == "effectful"
    assert rows[native_stack.ref_of("file.read")].authorization_state.value == "not_authorized"
    native_stack.grant(native_stack.ref_of("file.read"))
    assert rows[native_stack.ref_of("file.read")].authorization_state.value == "not_authorized"
    fresh = {row.ref: row for row in consumer.tools.discover(pattern="file.read")}
    assert fresh[native_stack.ref_of("file.read")].authorization_state.value == "authorized"
