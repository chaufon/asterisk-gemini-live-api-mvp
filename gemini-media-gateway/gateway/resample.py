"""Sample-rate conversion between AudioSocket's 8kHz PCM and the Gemini Live
API's 16kHz input / 24kHz output PCM streams. Both ratios are exact integers
(x2 and /3), so plain numpy arithmetic is used instead of a general-purpose
resampling library.
"""
from __future__ import annotations

import numpy as np


class Upsampler8kTo16k:
    """Stateful 8kHz -> 16kHz upsampler (linear interpolation, 2x samples).

    Each call's leading interpolated sample is the midpoint between the
    previous call's last sample and this call's first sample, so the output
    stays phase-continuous across AudioSocket frame boundaries instead of
    re-anchoring the interpolation at every 20ms frame. The first call ever
    (no prior context) duplicates its own first sample as the missing
    predecessor.
    """

    def __init__(self) -> None:
        self._prev_last: float | None = None

    def process(self, pcm_8k: bytes) -> bytes:
        if not pcm_8k:
            return b""
        samples = np.frombuffer(pcm_8k, dtype="<i2").astype(np.float64)
        context = self._prev_last if self._prev_last is not None else samples[0]
        extended = np.concatenate([[context], samples])
        midpoints = (extended[:-1] + extended[1:]) / 2.0
        out = np.empty(len(samples) * 2, dtype=np.float64)
        out[0::2] = midpoints
        out[1::2] = samples
        self._prev_last = samples[-1]
        return np.round(out).astype("<i2").tobytes()


class Downsampler24kTo8k:
    """Stateful 24kHz -> 8kHz downsampler (averages every 3 samples).

    Gemini's output chunks don't align to multiples of 3 samples, so leftover
    samples are carried over to the next call.
    """

    def __init__(self) -> None:
        self._carry = np.empty(0, dtype=np.float64)

    def process(self, pcm_24k: bytes) -> bytes:
        if not pcm_24k:
            return b""
        samples = np.frombuffer(pcm_24k, dtype="<i2").astype(np.float64)
        samples = np.concatenate([self._carry, samples])
        usable_len = (len(samples) // 3) * 3
        self._carry = samples[usable_len:]
        if usable_len == 0:
            return b""
        grouped = samples[:usable_len].reshape(-1, 3)
        downsampled = grouped.mean(axis=1)
        return np.round(downsampled).astype("<i2").tobytes()


class FrameChunker:
    """Buffers an arbitrary-length byte stream into fixed-size frames."""

    def __init__(self, frame_size: int) -> None:
        self._frame_size = frame_size
        self._buffer = bytearray()

    def push(self, data: bytes) -> list[bytes]:
        self._buffer.extend(data)
        frames = []
        while len(self._buffer) >= self._frame_size:
            frames.append(bytes(self._buffer[: self._frame_size]))
            del self._buffer[: self._frame_size]
        return frames
