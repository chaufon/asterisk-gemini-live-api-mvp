import pytest

from gateway.gemini_session import GeminiVoiceSession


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
    def __init__(self, model_turn: _FakeModelTurn | None) -> None:
        self.model_turn = model_turn


class _FakeResponse:
    def __init__(self, server_content: _FakeServerContent) -> None:
        self.server_content = server_content


class _FakeSessionClosed(Exception):
    """Mimics the real google-genai SDK raising once the Live session's
    WebSocket has actually closed, rather than `receive()` ending cleanly."""


class _FakeSession:
    """Models the real SDK's per-turn `receive()`: each call yields one
    turn's responses then ends (mimicking `turn_complete` ending that
    generator). Once all turns are exhausted, a further call raises,
    mimicking the real SDK raising on a closed WebSocket rather than
    ending cleanly.
    """

    def __init__(self, turns: list[list["_FakeResponse"]]) -> None:
        self._turns = turns
        self._turn_index = 0
        self.sent: list = []

    async def send_realtime_input(self, *, audio) -> None:
        self.sent.append(audio)

    async def receive(self):
        if self._turn_index >= len(self._turns):
            raise _FakeSessionClosed()
        turn = self._turns[self._turn_index]
        self._turn_index += 1
        for response in turn:
            yield response


class _FakeSessionContextManager:
    def __init__(self, session: _FakeSession) -> None:
        self._session = session

    async def __aenter__(self) -> _FakeSession:
        return self._session

    async def __aexit__(self, *exc_info: object) -> bool:
        return False


@pytest.mark.asyncio
async def test_audio_frames_yields_inline_data_bytes_from_model_turns():
    turn = [
        _FakeResponse(_FakeServerContent(_FakeModelTurn([_FakePart(b"chunk-one")]))),
        _FakeResponse(_FakeServerContent(None)),
        _FakeResponse(_FakeServerContent(_FakeModelTurn([_FakePart(b"chunk-two")]))),
    ]
    fake_session = _FakeSession([turn])

    async with GeminiVoiceSession(
        lambda: _FakeSessionContextManager(fake_session)
    ) as voice_session:
        frames = []
        with pytest.raises(_FakeSessionClosed):
            async for frame in voice_session.audio_frames():
                frames.append(frame)

    assert frames == [b"chunk-one", b"chunk-two"]


@pytest.mark.asyncio
async def test_audio_frames_continues_past_one_turn_completing():
    # Regression test: session.receive() is a per-turn iterator in the real
    # SDK, ending at turn_complete. audio_frames() must keep looping across
    # turns instead of stopping after the first one (this is the bug the
    # whole-branch review found: without the loop, a call died after
    # Gemini's first reply).
    turn_one = [_FakeResponse(_FakeServerContent(_FakeModelTurn([_FakePart(b"turn-one")])))]
    turn_two = [_FakeResponse(_FakeServerContent(_FakeModelTurn([_FakePart(b"turn-two")])))]
    fake_session = _FakeSession([turn_one, turn_two])

    async with GeminiVoiceSession(
        lambda: _FakeSessionContextManager(fake_session)
    ) as voice_session:
        frames = []
        with pytest.raises(_FakeSessionClosed):
            async for frame in voice_session.audio_frames():
                frames.append(frame)

    assert frames == [b"turn-one", b"turn-two"]


@pytest.mark.asyncio
async def test_send_audio_wraps_pcm_in_a_16khz_blob():
    fake_session = _FakeSession(turns=[])

    async with GeminiVoiceSession(
        lambda: _FakeSessionContextManager(fake_session)
    ) as voice_session:
        await voice_session.send_audio(b"\x00\x01")

    assert len(fake_session.sent) == 1
    blob = fake_session.sent[0]
    assert blob.data == b"\x00\x01"
    assert blob.mime_type == "audio/pcm;rate=16000"


@pytest.mark.asyncio
async def test_aexit_propagates_the_inner_context_managers_suppression_decision():
    class _SuppressingContextManager:
        async def __aenter__(self):
            return _FakeSession(turns=[])

        async def __aexit__(self, *exc_info):
            return True  # suppress any exception

    voice_session = GeminiVoiceSession(lambda: _SuppressingContextManager())
    async with voice_session:
        raise RuntimeError("boom")
    # If __aexit__ correctly relays True, the RuntimeError above is
    # suppressed and execution reaches this line without pytest reporting
    # an error.
