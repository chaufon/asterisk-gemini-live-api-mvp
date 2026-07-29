import asyncio
import struct
import uuid

import pytest

from gateway.protocol import (
    KIND_AUDIO,
    KIND_HANGUP,
    decode_uuid,
    encode_frame,
    read_frame,
)


def test_encode_frame_builds_three_byte_header_plus_payload():
    frame = encode_frame(KIND_AUDIO, b"\x01\x02\x03\x04")
    assert frame == bytes([KIND_AUDIO]) + struct.pack(">H", 4) + b"\x01\x02\x03\x04"


def test_encode_frame_with_empty_payload():
    frame = encode_frame(KIND_HANGUP)
    assert frame == bytes([KIND_HANGUP, 0x00, 0x00])


@pytest.mark.asyncio
async def test_read_frame_parses_kind_and_payload():
    reader = asyncio.StreamReader()
    reader.feed_data(encode_frame(KIND_AUDIO, b"\x00" * 320))
    reader.feed_eof()

    kind, payload = await read_frame(reader)

    assert kind == KIND_AUDIO
    assert payload == b"\x00" * 320


@pytest.mark.asyncio
async def test_read_frame_handles_zero_length_payload():
    reader = asyncio.StreamReader()
    reader.feed_data(encode_frame(KIND_HANGUP))
    reader.feed_eof()

    kind, payload = await read_frame(reader)

    assert kind == KIND_HANGUP
    assert payload == b""


def test_decode_uuid_roundtrip():
    original = uuid.uuid4()
    assert decode_uuid(original.bytes) == original
