"""Unit tests of the ``orbit.ipc/1`` connection guard (prompt 03-04 §8)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from fixtures.ipc_core import raw_pair
from orbit.ipc import PROTOCOL_ID
from orbit.ipc.messages import RpcError

pytestmark = pytest.mark.unit


def test_invalid_token_is_refused_explicitly_and_closes_channel() -> None:
    connection, peer = raw_pair()
    connection.start()
    peer.send(
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "health/heartbeat",
            "params": {
                "protocol": PROTOCOL_ID,
                "token": "wrong",
                "session": "pair-session",
                "sequence": 1,
            },
        }
    )
    response = peer.read()
    assert response["error"]["canonical"] == "AuthenticationError"
    assert connection.wait_closed(2.0)
    assert connection.last_error is not None
    assert connection.last_error.canonical == "AuthenticationError"


def test_wrong_version_is_refused_without_dispatching() -> None:
    connection, peer = raw_pair()
    connection.start()
    peer.send(
        {
            "jsonrpc": "2.0",
            "id": 8,
            "method": "health/heartbeat",
            "params": {
                "protocol": "orbit.ipc/2",
                "token": "pair-token",
                "session": "pair-session",
                "sequence": 1,
            },
        }
    )
    response = peer.read()
    assert response["error"]["canonical"] == "InvalidRequest"
    assert connection.wait_closed(2.0)
    assert connection.last_error is not None
    assert "Unsupported protocol" in connection.last_error.message


def test_request_deadline_produces_canonical_operation_timeout() -> None:
    connection, peer = raw_pair()
    connection.start()
    with pytest.raises(RpcError) as caught:
        connection.request("health/heartbeat", {"sequence": 1}, timeout_ms=20)
    assert caught.value.canonical == "OperationTimeout"
    # A late response is ignored: the deadline already produced the error.
    peer.send(
        {
            "jsonrpc": "2.0",
            "id": "core-1",
            "params": {"protocol": PROTOCOL_ID, "token": "pair-token", "session": "pair-session"},
            "result": {"ok": True},
        }
    )
    assert not connection.closed
    connection.close()


def test_protocol_layer_does_not_reference_stdio() -> None:
    root = Path(__file__).parents[2] / "sdk" / "src" / "orbit" / "ipc"
    violations: list[str] = []
    for source in sorted(root.rglob("*.py")):
        if source.name == "transport.py":
            continue
        tree = ast.parse(source.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr in {"stdin", "stdout"}:
                violations.append(f"{source.name}:{node.lineno}")
    assert violations == []


def test_stale_token_of_a_restarted_plugin_is_refused_and_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Prompt 11-01 (DEC-P08, arch. 09 §4.1): after a restart the Core holds
    the new identity claim; a process still presenting the old token is
    refused and the incident is journalised."""
    from fixtures.ipc_core import in_memory_pair

    core, host, _sockets = in_memory_pair(core_token="new-claim", host_token="old-claim")
    core.start()
    host.start()
    with caplog.at_level("WARNING", logger="orbit.ipc"), pytest.raises(RpcError) as caught:
        host.request("health/heartbeat", {"sequence": 1}, timeout_ms=2_000)
    assert caught.value.canonical == "AuthenticationError"
    assert any("identity token mismatch" in record.message for record in caplog.records)
    core.close()
    host.close()
