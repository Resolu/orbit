"""Versioned ``orbit.ipc/1`` protocol — JSON-RPC 2.0 over an abstract transport.

This package is part of ``orbit-sdk`` (prompt 03-04, DEC-P07). It contains
only protocol mechanics: framing, messages, schemas and a transport
abstraction. It never imports ``orbit.core`` (ARCH-002) and never assumes
stdio outside :mod:`orbit.ipc.transport`.

The protocol identifier is negotiated at ``lifecycle/initialize``. Every
message carries it again in ``params``; a message from another version or
outside the six published families is rejected explicitly.
"""

from __future__ import annotations

from orbit.ipc._constants import (
    DEFAULT_REQUEST_TIMEOUT_MS,
    FAMILIES,
    MAX_PAYLOAD_BYTES,
    MAX_TIMEOUT_MS,
    PROTOCOL_ID,
    PROTOCOL_VERSION,
)
from orbit.ipc.framing import ContentLengthFramer, FramingError, encode_frame
from orbit.ipc.transport import StdioTransport, StreamTransport, Transport

__all__ = [
    "DEFAULT_REQUEST_TIMEOUT_MS",
    "FAMILIES",
    "MAX_PAYLOAD_BYTES",
    "MAX_TIMEOUT_MS",
    "PROTOCOL_ID",
    "PROTOCOL_VERSION",
    "ContentLengthFramer",
    "FramingError",
    "StdioTransport",
    "StreamTransport",
    "Transport",
    "encode_frame",
]
