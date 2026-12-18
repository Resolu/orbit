"""Content-Length framing of ``orbit.ipc/1`` messages (LSP-style, DEC-P07).

A frame is one ASCII header line ``Content-Length: <n>\\r\\n\\r\\n`` followed
by exactly ``n`` UTF-8 bytes of JSON. The decoder is incremental: transports
may deliver arbitrary chunks.

A malformed header, an impossible length or an oversized payload marks the
decoder as broken. The caller must then close the channel: trying to resynchronise
on an unknown header would silently swallow messages, which the prompt forbids.
"""

from __future__ import annotations

import re

from orbit.ipc._constants import MAX_PAYLOAD_BYTES

__all__ = ["ContentLengthFramer", "FramingError", "encode_frame"]

_HEADER_RE = re.compile(rb"^Content-Length: ([0-9]+)\r\n$")
_HEADER_END = b"\r\n\r\n"


class FramingError(ValueError):
    """The byte stream is not a valid ``orbit.ipc/1`` frame sequence."""


def encode_frame(payload: bytes, *, max_payload: int = MAX_PAYLOAD_BYTES) -> bytes:
    """Wrap one UTF-8 JSON payload in a Content-Length frame.

    Raises:
        FramingError: The payload is empty or exceeds ``max_payload``.
    """
    if not payload:
        msg = "An orbit.ipc frame cannot carry an empty payload"
        raise FramingError(msg)
    if len(payload) > max_payload:
        msg = f"IPC payload of {len(payload)} bytes exceeds the {max_payload}-byte bound"
        raise FramingError(msg)
    return f"Content-Length: {len(payload)}\r\n\r\n".encode("ascii") + payload


class ContentLengthFramer:
    """Incremental decoder of Content-Length framed messages.

    Instances are single-use after a framing error (``broken`` becomes true).
    """

    def __init__(self, max_payload: int = MAX_PAYLOAD_BYTES) -> None:
        if max_payload <= 0:
            msg = f"The payload bound must be > 0, got {max_payload}"
            raise ValueError(msg)
        self._max_payload = max_payload
        self._buffer = bytearray()
        self._broken = False

    @property
    def max_payload(self) -> int:
        """Maximum number of bytes accepted in one frame body."""
        return self._max_payload

    @property
    def broken(self) -> bool:
        """Whether a previous chunk made the channel unusable."""
        return self._broken

    def feed(self, chunk: bytes) -> list[bytes]:
        """Consume one chunk and return the complete JSON payloads it contains.

        Raises:
            FramingError: The header is invalid, the length is zero/oversized,
                or the decoder was already broken.
        """
        if self._broken:
            msg = "The framing decoder is broken: the channel must be closed"
            raise FramingError(msg)
        self._buffer.extend(chunk)
        payloads: list[bytes] = []
        while True:
            end = self._buffer.find(_HEADER_END)
            if end < 0:
                if len(self._buffer) > 128:
                    self._broken = True
                    msg = "Invalid Content-Length header: no header terminator within 128 bytes"
                    raise FramingError(msg)
                break
            header = bytes(self._buffer[:end]) + b"\r\n"
            match = _HEADER_RE.fullmatch(header)
            if match is None:
                self._broken = True
                msg = "Invalid Content-Length header: expected 'Content-Length: <n>\\r\\n'"
                raise FramingError(msg)
            length = int(match.group(1))
            if length == 0:
                self._broken = True
                msg = "Invalid Content-Length header: an empty payload is not an orbit.ipc message"
                raise FramingError(msg)
            if length > self._max_payload:
                self._broken = True
                msg = (
                    f"Content-Length {length} exceeds the {self._max_payload}-byte bound; "
                    "the channel is closed"
                )
                raise FramingError(msg)
            body_start = end + len(_HEADER_END)
            total = body_start + length
            if len(self._buffer) < total:
                break
            payloads.append(bytes(self._buffer[body_start:total]))
            del self._buffer[:total]
        return payloads
