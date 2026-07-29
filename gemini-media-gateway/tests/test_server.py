"""Integration test for one full AudioSocket <-> Gemini round trip."""
import asyncio
import uuid

import numpy as np
import pytest

from gateway.protocol import KIND_AUDIO, KIND_HANGUP, KIND_UUID, encode_frame, read_frame
from gateway.server import make_connection_handler


class _FakeInlineData:
    def __init__(self, data: bytes) -> None:
        self.data = data


class _FakePart:
    def __init__(self, data: bytes) -> None:
        self.inline_data = _FakeInlineData(data)


class _FakeModelTurn:
    def __init__(self, parts: list[_FakePart]) -> None:
        self.parts = parts


class _FakeServerContent:
    def __init__(self, model_turn: _FakeModelTurn) -> None:
        self.model_turn = model_turn


class _FakeResponse:
    def __init__(self, server_content: _FakeServerContent) -> None:
        self.server_content = server_content


class _FakeSession:
    def __init__(self, gemini_audio_chunks: list[bytes]) -> None:
        self._chunks = gemini_audio_chunks
        self.received_audio: list[bytes] = []

    async def send_realtime_input(self, *, audio) -> None:
        self.received_audio.append(audio.data)

    async def receive(self):
        for chunk in self._chunks:
            yield _FakeResponse(_FakeServerContent(_FakeModelTurn([_FakePart(chunk)])))
        await asyncio.Event().wait()  # mimic the real session staying open


class _FakeSessionContextManager:
    def __init__(self, session: _FakeSession) -> None:
        self._session = session

    async def __aenter__(self) -> _FakeSession:
        return self._session

    async def __aexit__(self, *exc_info: object) -> bool:
        return False


@pytest.mark.asyncio
async def test_full_call_round_trip_through_the_gateway():
    # 480 samples at 24kHz -> 160 samples at 8kHz -> exactly one 320-byte
    # AudioSocket frame. All samples equal so the average is exact.
    gemini_audio_24k = np.full(480, 42, dtype="<i2").tobytes()
    fake_session = _FakeSession([gemini_audio_24k])
    handler = make_connection_handler(lambda: _FakeSessionContextManager(fake_session))

    server = await asyncio.start_server(handler, "127.0.0.1", 0)
    host, port = server.sockets[0].getsockname()

    async with server:
        reader, writer = await asyncio.open_connection(host, port)
        try:
            call_id = uuid.uuid4()
            writer.write(encode_frame(KIND_UUID, call_id.bytes))
            caller_audio_8k = np.zeros(160, dtype="<i2").tobytes()
            writer.write(encode_frame(KIND_AUDIO, caller_audio_8k))
            await writer.drain()

            kind, payload = await asyncio.wait_for(read_frame(reader), timeout=2)

            assert kind == KIND_AUDIO
            assert np.frombuffer(payload, dtype="<i2").tolist() == [42] * 160

            await asyncio.sleep(0.05)  # let the caller-audio task run
            assert fake_session.received_audio, "caller audio should have reached Gemini"

            writer.write(encode_frame(KIND_HANGUP))
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()
