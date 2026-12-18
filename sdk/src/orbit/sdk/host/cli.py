"""Command line entry point of the SDK Host Agent.

Example (used by the Core RuntimeManager in 03-05)::

    python -m orbit.sdk.host --manifest <dir>/orbit.plugin.yaml \\
        --data-dir <home>/data/plugins/<id> --token <identity-token> \\
        --session <activation-id>

The token may also be provided through an environment variable with
``--token-env NAME``. v1 accepts argv for local operation simplicity; a token
in argv is visible in the process list (arch. 17 §7) — a documented limit,
not a security guarantee (ARCH-007).
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from orbit.ipc.connection import IpcConnection
from orbit.ipc.transport import StdioTransport
from orbit.sdk.host.agent import HostAgent
from orbit.sdk.host.loader import PluginMetadata, load_manifest_metadata

__all__ = ["build_parser", "main"]


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI parser of ``python -m orbit.sdk.host``."""
    parser = argparse.ArgumentParser(
        prog="python -m orbit.sdk.host",
        description="Orbit SDK Host Agent — hosts one subprocess plugin over orbit.ipc/1",
    )
    parser.add_argument("--manifest", required=True, type=Path, help="orbit.plugin.yaml path")
    parser.add_argument("--data-dir", required=True, type=Path, help="plugin data directory")
    parser.add_argument("--token", help="identity token emitted by the Core (DEC-P08)")
    parser.add_argument(
        "--token-env",
        default="ORBIT_IPC_TOKEN",
        help="environment variable to read the token from when --token is absent",
    )
    parser.add_argument("--session", required=True, help="activation session identifier")
    parser.add_argument("--instance-id", help="override the activation instance id")
    parser.add_argument("--plugin-id", help="override the manifest plugin id")
    parser.add_argument("--module", help="override the manifest entry module")
    parser.add_argument("--factory", help="override the manifest entry factory")
    parser.add_argument(
        "--timeout-ms",
        type=int,
        default=30_000,
        help="default bound of one lifecycle/invoke/sdk operation (RT-003)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the agent until stdin closes; return a POSIX exit code."""
    args = build_parser().parse_args(argv)
    token = args.token or os.environ.get(args.token_env)
    if not token:
        print(
            "orbit.sdk.host: an identity token is required (--token or --token-env)",
            file=sys.stderr,
        )
        return 2
    if args.timeout_ms <= 0:
        print("orbit.sdk.host: --timeout-ms must be > 0", file=sys.stderr)
        return 2
    try:
        metadata = load_manifest_metadata(args.manifest)
    except Exception as error:
        from orbit.ipc.messages import RpcError

        message = error.message if isinstance(error, RpcError) else type(error).__name__
        print(f"orbit.sdk.host: {message}", file=sys.stderr)
        return 2
    if args.plugin_id or args.module or args.factory:
        metadata = PluginMetadata(
            plugin_id=args.plugin_id or metadata.plugin_id,
            plugin_version=metadata.plugin_version,
            module=args.module or metadata.module,
            factory=args.factory or metadata.factory,
            mode=metadata.mode,
        )
    connection = IpcConnection(
        StdioTransport.from_stdio(), role="host", token=token, session=args.session
    )
    connection.start()
    agent = HostAgent(
        connection,
        metadata=metadata,
        plugin_dir=args.manifest.parent,
        data_dir=args.data_dir,
        timeout_ms=args.timeout_ms,
        instance_id=args.instance_id or args.session,
    )
    agent.serve()
    return 1 if connection.last_error is not None else 0
