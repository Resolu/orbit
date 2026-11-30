"""Unit tests of ``orbit.ipc`` framing and transport (prompt 03-04 §8)."""

from __future__ import annotations

import pytest

from orbit.ipc import MAX_PAYLOAD_BYTES, ContentLengthFramer, FramingError, encode_frame

pytestmark = pytest.mark.unit


def test_encode_and_chunked_decode_are_robust() -> None:
    payload = b'{"jsonrpc":"2.0","method":"health/heartbeat"}'
    frame = encode_frame(payload)
    assert frame.startswith(b"Content-Length: ")
    framer = ContentLengthFramer()
    first = framer.feed(frame[:10])
    second = framer.feed(frame[10:])
    assert first == []
    assert second == [payload]
    assert framer.broken is False


def test_two_frames_in_one_chunk_are_decoded_in_order() -> None:
    frame = encode_frame(b"one") + encode_frame(b"two")
    assert ContentLengthFramer().feed(frame) == [b"one", b"two"]


@pytest.mark.parametrize(
    "frame",
    [
        b"Content-Length: x\r\n\r\nbody",
        b"Content-Type: application/json\r\n\r\nbody",
        b"Content-Length: 0\r\n\r\n",
        b"Content-Length: 999999999\r\n\r\nbody",
        b"not a header at all, but very long" * 5,
    ],
)
def test_invalid_frames_break_the_decoder(frame: bytes) -> None:
    framer = ContentLengthFramer()
    with pytest.raises(FramingError):
        framer.feed(frame)
    assert framer.broken is True
    with pytest.raises(FramingError):
        framer.feed(b"anything")


def test_payload_bound_is_enforced_on_encode_and_decode() -> None:
    with pytest.raises(FramingError, match="exceeds"):
        encode_frame(b"x" * (MAX_PAYLOAD_BYTES + 1))
    frame = f"Content-Length: {MAX_PAYLOAD_BYTES + 1}\r\n\r\n".encode("ascii")
    with pytest.raises(FramingError, match="bound"):
        ContentLengthFramer().feed(frame)
