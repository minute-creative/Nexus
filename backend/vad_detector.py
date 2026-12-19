"""Voice activity detection — silence filtering for microphone transcription."""

from __future__ import annotations

import struct


class VadDetector:
    """Tells speech from silence by loudness."""

    def __init__(self, threshold: float = 0.02):
        self._threshold = threshold

    def is_speech(self, audio_chunk: bytes) -> bool:
        """Return True if the raw 16-bit mono chunk is louder than the threshold."""
        if len(audio_chunk) < 2:
            return False
        n = len(audio_chunk) // 2
        samples = struct.unpack(f"<{n}h", audio_chunk[:n * 2])
        rms = (sum(s * s for s in samples) / n) ** 0.5 / 32768.0
        return rms > self._threshold

    def set_threshold(self, threshold: float):
        self._threshold = max(0.001, min(1.0, threshold))
