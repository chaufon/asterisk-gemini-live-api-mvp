"""AudioSocket wire protocol.

Every message is a 3-byte header (1-byte kind, 2-byte big-endian length)
followed by `length` bytes of payload. See
https://docs.asterisk.org/Configuration/Channel-Drivers/AudioSocket/
"""
from __future__ import annotations

import asyncio
import struct
import uuid

KIND_HANGUP = 0x00
KIND_UUID = 0x01
KIND_AUDIO = 0x10

_HEADER = struct.Struct(">BH")


def encode_frame(kind: int, payload: bytes = b"") -> bytes:
    return _HEADER.pack(kind, len(payload)) + payload


async def read_frame(reader: asyncio.StreamReader) -> tuple[int, bytes]:
    header = await reader.readexactly(_HEADER.size)
    kind, length = _HEADER.unpack(header)
    payload = await reader.readexactly(length) if length else b""
    return kind, payload


def decode_uuid(payload: bytes) -> uuid.UUID:
    return uuid.UUID(bytes=payload)
