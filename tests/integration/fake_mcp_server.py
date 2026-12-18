"""Minimal fake MCP stdio server used by the 08-02 integration tests.

It speaks newline-delimited JSON-RPC on stdin/stdout and exposes one ``echo``
tool. Behaviour switches through ``FAKE_MODE``:

- ``normal`` (default): well-behaved server;
- ``hang``: never answers ``tools/call``;
- ``garbage``: writes unreadable output on ``tools/call``;
- ``crash_once``: crashes on the first ``tools/call``; a marker file makes
  every later process exit immediately, so the bounded reconnection is
  observable;
- ``spawn_child``: starts a long-lived child and writes both pids to the
  files named by ``FAKE_PID_FILE`` / ``FAKE_CHILD_PID_FILE``.

The script is test data, never production code.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from typing import Any

MODE = os.environ.get("FAKE_MODE", "normal")
PID_FILE = os.environ.get("FAKE_PID_FILE")
CHILD_PID_FILE = os.environ.get("FAKE_CHILD_PID_FILE")
MARKER = os.environ.get("FAKE_MARKER")


def _send(message: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def _record_pid(path: str | None, pid: int) -> None:
    if path:
        with open(path, "w", encoding="utf-8") as stream:
            stream.write(str(pid))


def main() -> int:
    _record_pid(PID_FILE, os.getpid())
    if MODE == "spawn_child":
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(3600)"])
        _record_pid(CHILD_PID_FILE, child.pid)
    if MODE == "crash_once" and MARKER and os.path.exists(MARKER):
        return 3
    for line in sys.stdin:
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(message, dict):
            continue
        method = message.get("method")
        request_id = message.get("id")
        if method == "initialize":
            _send(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "fake-mcp", "version": "1.0.0"},
                    },
                }
            )
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            _send(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "tools": [
                            {
                                "name": "echo",
                                "description": "Echo the arguments",
                                "inputSchema": {"type": "object"},
                            }
                        ]
                    },
                }
            )
        elif method == "tools/call":
            params = message.get("params", {})
            arguments = params.get("arguments", {})
            if MODE == "hang":
                while True:
                    time.sleep(1)
            if MODE == "garbage":
                sys.stdout.write("this is not json\n")
                sys.stdout.flush()
                continue
            if MODE == "crash_once":
                if MARKER:
                    with open(MARKER, "w", encoding="utf-8") as stream:
                        stream.write("crashed")
                os._exit(1)
            _send(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "content": [
                            {"type": "text", "text": json.dumps(arguments, sort_keys=True)}
                        ],
                        "isError": False,
                    },
                }
            )
        elif request_id is not None:
            _send(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32601, "message": "method not found"},
                }
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
