"""Voice activity detection — silence filtering for microphone transcription."""

from __future__ import annotations

import struct


class VadDetector:
    """Lightweight energy-based VAD with optional silero-vad upgrade.

    Falls back to RMS energy threshold when silero is unavailable,
    which covers the Windows target hardware adequately for push-to-talk use.
    """

    def __init__(self, threshold: float = 0.02, sample_rate: int = 16000):
        self._threshold = threshold
        self._sample_rate = sample_rate
        self._silero = None
        self._torch = None
        self._silero_ready = False
        import threading
        self._load_lock = threading.Event()
        # Only attempt silero load if torch is importable — avoids hanging
        # threads in CI environments where torch is not installed.
        try:
            import importlib
            importlib.util.find_spec("torch")
            _has_torch = True
        except Exception:
            _has_torch = False
        if _has_torch:
            t = threading.Thread(target=self._load_silero, daemon=True)
            t.start()
        else:
            self._load_lock.set()  # unblock any waiter immediately

    def _load_silero(self):
        try:
            import torch
            model, utils = torch.hub.load(
                repo_or_dir="snakers4/silero-vad",
                model="silero_vad",
                force_reload=False,
                onnx=False,
                verbose=False,
            )
            self._silero = model
            self._torch = torch
            self._silero_ready = True
        except Exception:
            pass  # fall back to RMS
        finally:
            self._load_lock.set()

    def is_speech(self, audio_chunk: bytes, sample_rate: int | None = None) -> bool:
        """Return True if the chunk likely contains speech.

        audio_chunk: raw 16-bit PCM bytes, mono.
        """
        sr = sample_rate or self._sample_rate
        if self._silero_ready and self._silero is not None and self._torch is not None:
            return self._silero_vad(audio_chunk, sr)
        return self._rms_vad(audio_chunk)

    def set_threshold(self, threshold: float):
        self._threshold = max(0.001, min(1.0, threshold))

    # ── Backends ─────────────────────────────────────────────────────────────

    def _rms_vad(self, audio_chunk: bytes) -> bool:
        """Root-mean-square energy threshold."""
        if len(audio_chunk) < 2:
            return False
        n = len(audio_chunk) // 2
        samples = struct.unpack(f"<{n}h", audio_chunk[:n * 2])
        rms = (sum(s * s for s in samples) / n) ** 0.5 / 32768.0
        return rms > self._threshold

    def _silero_vad(self, audio_chunk: bytes, sample_rate: int) -> bool:
        try:
            import io
            torch = self._torch
            n = len(audio_chunk) // 2
            samples = struct.unpack(f"<{n}h", audio_chunk[:n * 2])
            tensor = torch.tensor(samples, dtype=torch.float32) / 32768.0
            tensor = tensor.unsqueeze(0)
            confidence = self._silero(tensor, sample_rate).item()
            return confidence > 0.5
        except Exception:
            return self._rms_vad(audio_chunk)
