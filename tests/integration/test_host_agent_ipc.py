"""End-to-end tests of ``python -m orbit.sdk.host`` over ``orbit.ipc/1``.

Covers prompt 03-04 §8: a complete lifecycle dialogue with a real subprocess,
the bounded timeout plus incident, token refusal/close, invalid import, and
post-Destroy invalidation. The fixture plugin is distinct from the shipped
``hello-world`` example; the Core is represented by an in-memory test double.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from fixtures.ipc_core import FakeCoreHost
from orbit.ipc.connection import IpcConnection
from orbit.ipc.messages import RpcError
from orbit.ipc.transport import StreamTransport

pytestmark = pytest.mark.integration

_FIXTURE = Path(__file__).parents[1] / "fixtures" / "ipc_hello"
_TIMEOUT_MS = 5_000


@contextmanager
def _running_agent(
    tmp_path: Path,
    *,
    token: str = "valid-token",
    core_token: str | None = None,
    fixture: Path = _FIXTURE,
    plugin_id: str = "ipc-hello",
) -> Iterator[tuple[subprocess.Popen[bytes], FakeCoreHost, dict[str, Any]]]:
    session = f"session-{uuid.uuid4().hex}"
    effective_token = core_token if core_token is not None else token
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "orbit.sdk.host",
            "--manifest",
            str(fixture / "orbit.plugin.yaml"),
            "--data-dir",
            str(tmp_path / "data"),
            "--token",
            token,
            "--session",
            session,
            "--timeout-ms",
            "2000",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
        env={**os.environ, "PYTHONUNBUFFERED": "1"},
    )
    assert process.stdin is not None and process.stdout is not None
    connection = IpcConnection(
        StreamTransport(process.stdout, process.stdin),
        role="core",
        token=effective_token,
        session=session,
    )
    core = FakeCoreHost(token=effective_token, session=session, config={"greeting": "IPC hello"})
    core.connection = connection
    core.start()
    try:
        yield (
            process,
            core,
            {
                "session": session,
                "token": effective_token,
                "identity": {
                    "plugin_id": plugin_id,
                    "plugin_version": "0.1.0",
                    "instance_id": "instance-1",
                    "manifest": str(fixture / "orbit.plugin.yaml"),
                    "data_dir": str(tmp_path / "data"),
                    "sdk_min": "1.0.0",
                },
            },
        )
    finally:
        core.close()
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def test_full_subprocess_dialogue(tmp_path: Path) -> None:
    with _running_agent(tmp_path) as (process, core, info):
        initialized = core.connection.request(
            "lifecycle/initialize", info["identity"], timeout_ms=_TIMEOUT_MS
        )
        assert initialized["plugin_id"] == "ipc-hello"
        assert initialized["sdk_version"]
        core.wait_for(lambda: any(r["kind"] == "view" for r in core.registrations))

        assert core.connection.request("lifecycle/start", {}, timeout_ms=_TIMEOUT_MS) == {
            "started": True
        }
        core.wait_for(lambda: ("state", "last") in core.storage)
        assert core.storage[("state", "last")]["greeting"] == "IPC hello"
        core.wait_for(lambda: len(core.events) == 1)
        core.wait_for(lambda: len(core.logs) == 1)
        assert core.events[0]["type"] == "plugin.ipc_hello.started"
        assert core.logs[0]["message"] == "ipc plugin started"
        assert core.logs[0]["fields"]["plugin_id"] == "ipc-hello"
        assert "invocation_id" in core.logs[0]["fields"]

        result = core.connection.request(
            "invoke/call",
            {"capability": "ipc_hello.ping", "arguments": {"value": 42}, "timeout_ms": 2000},
            timeout_ms=_TIMEOUT_MS,
        )
        assert result == {"result": {"echo": 42, "plugin": "ipc-hello"}}
        configured = core.connection.request(
            "invoke/call",
            {"capability": "ipc_hello.config", "arguments": {}, "timeout_ms": 2000},
            timeout_ms=_TIMEOUT_MS,
        )
        assert configured["result"]["greeting"] == "IPC hello"
        saved = core.connection.request(
            "invoke/call",
            {
                "capability": "ipc_hello.config_save",
                "arguments": {},
                "timeout_ms": 2000,
            },
            timeout_ms=_TIMEOUT_MS,
        )
        assert saved["result"]["saved"]["config"]["greeting"] == "IPC saved"
        assert core.config["greeting"] == "IPC saved"
        assert core.connection.request(
            "health/heartbeat", {"sequence": 1}, timeout_ms=_TIMEOUT_MS
        ) == {"ok": True}

        assert core.connection.request("lifecycle/stop", {}, timeout_ms=_TIMEOUT_MS) == {
            "graceful": True
        }
        assert all("view" not in r["kind"] for r in core.registrations)  # LC-006
        assert core.connection.request("lifecycle/destroy", {}, timeout_ms=_TIMEOUT_MS) == {
            "destroyed": True
        }

        with pytest.raises(RpcError) as caught:
            core.connection.request("lifecycle/start", {}, timeout_ms=_TIMEOUT_MS)
        assert caught.value.canonical == "PluginUnloadedError"
        with pytest.raises(RpcError) as caught_sdk:
            core.connection.request(
                "sdk/storage.get",
                {"collection": "state", "key": "last", "timeout_ms": 1000},
                timeout_ms=_TIMEOUT_MS,
            )
        assert caught_sdk.value.canonical == "PluginUnloadedError"
        assert process.poll() is None  # still alive until stdin closes


def test_view_action_handler_runs_in_the_plugin_process(tmp_path: Path) -> None:
    """15-06: registration crosses IPC, the handler stays here.

    The Core-side registry would hold the remote stub; the test plays that
    role by invoking ``invoke/call`` on the registration id, exactly like
    the dispatcher's subprocess stub. The answered pid proves the handler
    ran in the Host Agent process, never in the Core.
    """
    fixture = Path(__file__).parents[1] / "fixtures" / "ipc_action"
    with _running_agent(tmp_path, fixture=fixture, plugin_id="ipc-action") as (
        _process,
        core,
        info,
    ):
        core.connection.request("lifecycle/initialize", info["identity"], timeout_ms=_TIMEOUT_MS)
        core.wait_for(lambda: any(r["kind"] == "action" for r in core.registrations))
        registration = next(r for r in core.registrations if r["kind"] == "action")
        registration_id = registration["registration_id"]
        core.connection.request("lifecycle/start", {}, timeout_ms=_TIMEOUT_MS)

        result = core.connection.request(
            "invoke/call",
            {
                "capability": registration_id,
                "arguments": {
                    "args": {"value": 42},
                    "invocation_id": "9c3f1b2a-4d6e-4a2f-9b41-8f0c2f1e7a55",
                },
                "timeout_ms": _TIMEOUT_MS,
            },
            timeout_ms=_TIMEOUT_MS,
        )
        answer = result["result"]
        assert answer["echo"] == 42
        assert answer["pid"] == _process.pid

        core.connection.request("lifecycle/stop", {}, timeout_ms=_TIMEOUT_MS)
        assert all(r["kind"] != "action" for r in core.registrations)  # LC-006


def test_view_publication_over_ipc(tmp_path: Path) -> None:
    """15-07: ``ctx.ui.publish_view`` crosses ``orbit.ipc/1`` from a satellite.

    The small descriptor is relayed; the oversize one is refused locally by
    the SDK (never sent), which the fixture reports through an event.
    """
    fixture = Path(__file__).parents[1] / "fixtures" / "ipc_publish"
    with _running_agent(tmp_path, fixture=fixture, plugin_id="ipc-publish") as (
        _process,
        core,
        info,
    ):
        core.connection.request("lifecycle/initialize", info["identity"], timeout_ms=_TIMEOUT_MS)
        core.wait_for(lambda: any(r["kind"] == "view" for r in core.registrations))
        core.connection.request("lifecycle/start", {}, timeout_ms=_TIMEOUT_MS)
        core.wait_for(lambda: bool(core.events))
        report = core.events[0]["payload"]
        assert report["published"] == {"view_id": "ipc-publish.main", "revision": 1}
        assert report["huge_refused"] is True
        assert len(core.published_views) == 1
        assert core.published_views[0]["format"] == "orbit.view/1"


def test_timeout_reports_structured_error_and_incident(tmp_path: Path) -> None:
    with _running_agent(tmp_path) as (_process, core, info):
        core.connection.request("lifecycle/initialize", info["identity"], timeout_ms=_TIMEOUT_MS)
        core.connection.request("lifecycle/start", {}, timeout_ms=_TIMEOUT_MS)
        with pytest.raises(RpcError) as caught:
            core.connection.request(
                "invoke/call",
                {
                    "capability": "ipc_hello.slow",
                    "arguments": {},
                    "timeout_ms": 150,
                },
                timeout_ms=_TIMEOUT_MS,
            )
        assert caught.value.canonical == "OperationTimeout"
        assert "exceeded 150 ms" in caught.value.message
        core.wait_for(lambda: bool(core.incidents))
        assert core.incidents[0]["incident"] is True
        assert core.incidents[0]["status"] == "unhealthy"
        assert "ipc_hello.slow" in core.incidents[0]["message"]


def test_wrong_token_is_refused_and_closes_subprocess(tmp_path: Path) -> None:
    with _running_agent(tmp_path, token="right-token", core_token="wrong-token") as (
        process,
        core,
        info,
    ):
        with pytest.raises(RpcError) as caught:
            core.connection.request(
                "lifecycle/initialize", info["identity"], timeout_ms=_TIMEOUT_MS
            )
        assert caught.value.canonical == "AuthenticationError"
        assert core.connection.wait_closed(2.0)
        assert process.wait(timeout=5) == 1  # explicit refusal, not a clean exit


def test_import_failure_is_structured_without_traceback(tmp_path: Path) -> None:
    plugin_dir = tmp_path / "broken"
    plugin_dir.mkdir()
    (plugin_dir / "plugin.py").write_text(
        "raise RuntimeError('deliberate import failure')\n", encoding="utf-8"
    )
    (plugin_dir / "orbit.plugin.yaml").write_text(
        "apiVersion: 1\nid: broken-ipc\nversion: 0.1.0\n"
        "entry:\n  module: plugin\n  factory: create_plugin\n",
        encoding="utf-8",
    )
    session = f"session-{uuid.uuid4().hex}"
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "orbit.sdk.host",
            "--manifest",
            str(plugin_dir / "orbit.plugin.yaml"),
            "--data-dir",
            str(tmp_path / "data"),
            "--token",
            "valid-token",
            "--session",
            session,
            "--timeout-ms",
            "2000",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
    )
    assert process.stdin is not None and process.stdout is not None
    connection = IpcConnection(
        StreamTransport(process.stdout, process.stdin),
        role="core",
        token="valid-token",
        session=session,
    )
    connection.start()
    try:
        with pytest.raises(RpcError) as caught:
            connection.request(
                "lifecycle/initialize",
                {
                    "plugin_id": "broken-ipc",
                    "plugin_version": "0.1.0",
                    "instance_id": "instance-broken",
                    "manifest": str(plugin_dir / "orbit.plugin.yaml"),
                    "data_dir": str(tmp_path / "data"),
                },
                timeout_ms=_TIMEOUT_MS,
            )
        error = caught.value
        assert error.canonical == "PluginImportFailed"
        assert "RuntimeError" in error.message
        assert "deliberate import failure" in str(error.data["cause"])
        assert "Traceback" not in str(error.data)
        assert str(plugin_dir) not in str(error.data)
    finally:
        connection.close()
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=5)
