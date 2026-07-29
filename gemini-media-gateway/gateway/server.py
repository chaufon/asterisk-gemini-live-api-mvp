"""AudioSocket TCP server that bridges Asterisk call audio to a Gemini Live
session. One TCP connection == one phone call: two concurrent tasks per
connection carry caller audio into Gemini and Gemini's replies back out.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable

from gateway.gemini_session import GeminiVoiceSession, LiveConnect
from gateway.protocol import (
    KIND_AUDIO,
    KIND_HANGUP,
    KIND_UUID,
    decode_uuid,
    encode_frame,
    read_frame,
)
from gateway.resample import Downsampler24kTo8k, FrameChunker, Upsampler8kTo16k

logger = logging.getLogger(__name__)

AUDIOSOCKET_FRAME_BYTES = 320  # 160 samples * 2 bytes, 20ms @ 8kHz
AUDIOSOCKET_FRAME_SECONDS = 0.02  # 320 bytes @ 8kHz mono 16-bit = 20ms


async def _stream_caller_audio_to_gemini(
    reader: asyncio.StreamReader, voice_session: GeminiVoiceSession
) -> None:
    upsampler = Upsampler8kTo16k()
    while True:
        kind, payload = await read_frame(reader)
        if kind == KIND_HANGUP:
            return
        if kind == KIND_AUDIO:
            await voice_session.send_audio(upsampler.process(payload))


async def _stream_gemini_audio_to_caller(
    writer: asyncio.StreamWriter, voice_session: GeminiVoiceSession
) -> None:
    """Write Gemini's audio back to the caller, paced at one frame per 20ms.

    Gemini can deliver a multi-second reply as a burst of chunks far faster
    than real time. Writing them to the AudioSocket connection as fast as
    they arrive floods Asterisk with a timestamp-spanning burst that its
    jitter buffer can't absorb, producing clipped/garbled audio on the
    softphone. Pacing to real time avoids that; if playback falls behind
    (e.g. a gap between Gemini chunks), the clock resets to now rather than
    bursting to catch up.
    """
    downsampler = Downsampler24kTo8k()
    chunker = FrameChunker(AUDIOSOCKET_FRAME_BYTES)
    loop = asyncio.get_event_loop()
    next_send_time: float | None = None
    async for pcm_24k in voice_session.audio_frames():
        pcm_8k = downsampler.process(pcm_24k)
        for frame in chunker.push(pcm_8k):
            now = loop.time()
            if next_send_time is None or now >= next_send_time:
                next_send_time = now
            else:
                await asyncio.sleep(next_send_time - now)
            writer.write(encode_frame(KIND_AUDIO, frame))
            await writer.drain()
            next_send_time += AUDIOSOCKET_FRAME_SECONDS


def make_connection_handler(
    live_connect: LiveConnect,
) -> Callable[[asyncio.StreamReader, asyncio.StreamWriter], Awaitable[None]]:
    async def handle_connection(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        peer = writer.get_extra_info("peername")
        call_id: uuid.UUID | None = None
        try:
            kind, payload = await read_frame(reader)
            if kind != KIND_UUID:
                logger.warning(
                    "expected UUID frame first, got kind=%s from %s", kind, peer
                )
                return
            call_id = decode_uuid(payload)
            logger.info("call %s connected from %s", call_id, peer)

            async with GeminiVoiceSession(live_connect) as voice_session:
                to_gemini = asyncio.create_task(
                    _stream_caller_audio_to_gemini(reader, voice_session)
                )
                to_caller = asyncio.create_task(
                    _stream_gemini_audio_to_caller(writer, voice_session)
                )
                done, pending = await asyncio.wait(
                    {to_gemini, to_caller}, return_when=asyncio.FIRST_COMPLETED
                )
                for task in pending:
                    task.cancel()
                if pending:
                    await asyncio.gather(*pending, return_exceptions=True)
                for task in done:
                    if task.exception():
                        raise task.exception()
        except (asyncio.IncompleteReadError, ConnectionResetError):
            if call_id is not None:
                logger.info("call %s disconnected", call_id)
            else:
                logger.info("connection from %s disconnected before handshake", peer)
        except Exception:
            logger.exception(
                "call %s failed", call_id if call_id is not None else f"from {peer}"
            )
        finally:
            writer.close()

    return handle_connection


async def run_server(live_connect: LiveConnect, host: str, port: int) -> None:
    handler = make_connection_handler(live_connect)
    server = await asyncio.start_server(handler, host, port)
    logger.info("Gemini Media Gateway listening on %s:%s", host, port)
    async with server:
        await server.serve_forever()
