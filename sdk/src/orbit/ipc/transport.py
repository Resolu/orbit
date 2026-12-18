"""Transport abstraction of ``orbit.ipc/1`` (arch. 09 §7).

The protocol layer only knows :class:`Transport`: three synchronous byte
primitives (write, read-some, close). This keeps stdio out of the protocol —
a Unix socket transport can be added later without changing framing, schemas
or the host agent. The stdio implementation lives here, not in the protocol.

``read_some`` may return fewer bytes than requested; it blocks until at least
one byte is available or returns ``b''`` at end of stream.
"""

from __future__ import annotations

import sys
from contextlib import suppress
from typing import BinaryIO, Protocol, runtime_checkable

__all__ = ["StdioTransport", "StreamTransport", "Transport"]


@runtime_checkable
class Transport(Protocol):
    """Abstract byte channel used by :mod:`orbit.ipc` (no stdio assumption)."""

    def write(self, data: bytes) -> None:
        """Write all bytes to the channel."""
        ...

    def read_some(self, size: int) -> bytes:
        """Return 1..``size`` bytes, or ``b''`` when the peer closed."""
        ...

    def close(self) -> None:
        """Close the channel; subsequent reads return ``b''``."""
        ...


class StreamTransport:
    """Transport over any pair of binary streams (pipes, socket files).

    ``SocketTransport`` is therefore just ``StreamTransport`` built from
    ``socket.makefile()`` — no new protocol code is needed for a later Unix
    socket migration.
    """

    def __init__(self, reader: BinaryIO, writer: BinaryIO) -> None:
        self._reader = reader
        self._writer = writer

    def write(self, data: bytes) -> None:
        """Write and flush one complete frame."""
        self._writer.write(data)
        self._writer.flush()

    def read_some(self, size: int) -> bytes:
        """Read up to ``size`` bytes without waiting to fill the buffer."""
        read1 = getattr(self._reader, "read1", None)
        if callable(read1):
            return bytes(read1(size))
        return bytes(self._reader.read(size))

    def close(self) -> None:
        """Close both streams; errors on close are deliberately ignored."""
        for stream in (self._reader, self._writer):
            with suppress(OSError):
                stream.close()


class StdioTransport(StreamTransport):
    """The v1 transport: JSON-RPC frames on the process' stdin/stdout."""

    @classmethod
    def from_stdio(cls) -> StdioTransport:
        """Build the transport of a ``python -m orbit.sdk.host`` process."""
        return cls(sys.stdin.buffer, sys.stdout.buffer)
