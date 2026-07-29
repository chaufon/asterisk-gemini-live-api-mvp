import numpy as np

from gateway.resample import Downsampler24kTo8k, FrameChunker, Upsampler8kTo16k


def test_upsample_doubles_sample_count():
    silence = np.zeros(160, dtype="<i2").tobytes()
    upsampler = Upsampler8kTo16k()
    result = upsampler.process(silence)
    assert len(result) == 160 * 2 * 2  # 320 samples, 2 bytes each


def test_upsample_first_chunk_interpolates_between_known_values():
    samples = np.array([0, 100, 200], dtype="<i2").tobytes()
    upsampler = Upsampler8kTo16k()
    result = np.frombuffer(upsampler.process(samples), dtype="<i2")
    # No prior context yet: the leading half-sample duplicates the first
    # real sample (0), so the first pair is [0, 0] rather than interpolated.
    assert list(result) == [0, 0, 50, 100, 150, 200]


def test_upsample_carries_phase_across_calls():
    upsampler = Upsampler8kTo16k()
    upsampler.process(np.array([0, 100], dtype="<i2").tobytes())

    result = np.frombuffer(
        upsampler.process(np.array([200], dtype="<i2").tobytes()), dtype="<i2"
    )

    # Midpoint between the previous chunk's last sample (100) and this
    # chunk's first sample (200), then the sample itself — phase-continuous
    # across the call boundary instead of re-anchored.
    assert list(result) == [150, 200]


def test_upsample_empty_input_returns_empty_bytes():
    assert Upsampler8kTo16k().process(b"") == b""


def test_downsampler_averages_groups_of_three_samples():
    samples = np.array([0, 3, 6, 90, 90, 90], dtype="<i2").tobytes()
    downsampler = Downsampler24kTo8k()

    result = np.frombuffer(downsampler.process(samples), dtype="<i2")

    assert list(result) == [3, 90]


def test_downsampler_carries_over_remainder_across_calls():
    downsampler = Downsampler24kTo8k()
    first = np.array([10, 20], dtype="<i2").tobytes()
    second = np.array([30], dtype="<i2").tobytes()

    first_result = downsampler.process(first)
    second_result = np.frombuffer(downsampler.process(second), dtype="<i2")

    assert first_result == b""
    assert list(second_result) == [20]  # mean(10, 20, 30) == 20


def test_frame_chunker_splits_arbitrary_chunks_into_fixed_frames():
    chunker = FrameChunker(frame_size=4)

    assert chunker.push(b"\x01\x02\x03") == []
    assert chunker.push(b"\x04\x05\x06\x07\x08") == [
        b"\x01\x02\x03\x04",
        b"\x05\x06\x07\x08",
    ]


def test_frame_chunker_retains_partial_trailing_bytes():
    chunker = FrameChunker(frame_size=4)
    frames = chunker.push(b"\x01\x02\x03\x04\x05")
    assert frames == [b"\x01\x02\x03\x04"]
