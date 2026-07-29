"""Thin async wrapper around the Gemini Live API's WebSocket session.

Isolates the google-genai SDK behind a small interface so the AudioSocket
server (server.py) doesn't depend on the SDK's session/response shapes
directly, and so tests can inject a fake session instead of a real one.
"""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

from google import genai
from google.genai import types

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "gemini-3.1-flash-live-preview"
INPUT_MIME_TYPE = "audio/pcm;rate=16000"

LiveConnect = Callable[[], AbstractAsyncContextManager[Any]]


def default_live_connect(api_key: str, model: str = DEFAULT_MODEL) -> LiveConnect:
    client = genai.Client(api_key=api_key)
    config = {"response_modalities": ["AUDIO"]}
    return lambda: client.aio.live.connect(model=model, config=config)


class GeminiVoiceSession:
    """One Gemini Live session, scoped to the lifetime of a single phone call."""

    def __init__(self, live_connect: LiveConnect) -> None:
        self._live_connect = live_connect
        self._session_cm: AbstractAsyncContextManager[Any] | None = None
        self._session: Any = None

    async def __aenter__(self) -> "GeminiVoiceSession":
        self._session_cm = self._live_connect()
        self._session = await self._session_cm.__aenter__()
        logger.info("Gemini Live session opened")
        return self

    async def __aexit__(self, *exc_info: object) -> bool | None:
        logger.info("Gemini Live session closing")
        if self._session_cm is None:
            return None
        return await self._session_cm.__aexit__(*exc_info)

    async def send_audio(self, pcm_16k: bytes) -> None:
        await self._session.send_realtime_input(
            audio=types.Blob(data=pcm_16k, mime_type=INPUT_MIME_TYPE)
        )

    async def audio_frames(self) -> AsyncIterator[bytes]:
        """Yield inline audio bytes from every model turn for the whole session.

        The SDK's `session.receive()` is a *per-turn* iterator: it ends after
        each `turn_complete` response rather than staying open for the whole
        session. Looping here keeps yielding across turns so a multi-turn
        conversation doesn't end after Gemini's first reply. When the
        underlying session actually closes (or errors), `receive()` raises
        rather than ending cleanly — that propagates out of this generator,
        which is intentional: `server.py` logs it as the call's end reason.
        """
        while True:
            async for response in self._session.receive():
                server_content = response.server_content
                if not server_content or not server_content.model_turn:
                    continue
                for part in server_content.model_turn.parts:
                    if part.inline_data:
                        yield part.inline_data.data
