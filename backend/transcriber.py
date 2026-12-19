"""Audio transcription via faster-whisper — file-based and real-time microphone modes."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal

SUPPORTED_EXTS = {".mp3", ".wav", ".m4a", ".ogg", ".webm", ".flac", ".aac", ".opus", ".wma"}

_MODEL_DIR = Path.home() / ".nexus" / "whisper_models"
_DEFAULT_MODEL = "tiny"

def is_downloaded(size: str = _DEFAULT_MODEL) -> bool:
    return any(_MODEL_DIR.glob(f"models--*whisper-{size}/snapshots/*/model.bin"))


# ── WhisperManager ────────────────────────────────────────────────────────────


class WhisperManager:
    """Lazy-load/unload Whisper models. Only one model loaded at a time (saves 1-2 GB RAM)."""

    def __init__(self):
        self._model = None
        self._model_size: str = ""
        self._lock = threading.Lock()

    def load(self, size: str = _DEFAULT_MODEL, device: str = "cpu", download: bool = False) -> bool:
        """Load the model. It is only fetched from the internet if *download* is set."""
        with self._lock:
            if self._model is not None and self._model_size == size:
                return True
            try:
                from faster_whisper import WhisperModel
                _MODEL_DIR.mkdir(parents=True, exist_ok=True)
                self._model = WhisperModel(
                    size,
                    device=device,
                    compute_type="int8",
                    download_root=str(_MODEL_DIR),
                    local_files_only=not download,
                )
                self._model_size = size
                return True
            except Exception:
                self._model = None
                return False

    def unload(self):
        with self._lock:
            self._model = None
            self._model_size = ""

    def is_loaded(self) -> bool:
        return self._model is not None

    def transcribe_file(self, path: str, beam_size: int = 5) -> str:
        """Transcribe an audio file. Loads model first if not loaded."""
        if not self.is_loaded():
            self.load()
        with self._lock:
            if self._model is None:
                raise RuntimeError("The speech model is missing or could not be loaded.")
            segments, _ = self._model.transcribe(path, beam_size=beam_size)
            return " ".join(seg.text.strip() for seg in segments).strip()

    def transcribe_chunk(self, audio_bytes: bytes, sample_rate: int = 16000) -> str:
        """Transcribe a raw 16-bit mono PCM chunk. Used for real-time streaming."""
        import io
        import wave
        if not self.is_loaded():
            self.load()
        with self._lock:
            if self._model is None:
                return ""
            # Write to in-memory WAV then transcribe
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sample_rate)
                wf.writeframes(audio_bytes)
            buf.seek(0)
            try:
                segments, _ = self._model.transcribe(buf, beam_size=1)
                return " ".join(seg.text.strip() for seg in segments).strip()
            except Exception:
                return ""


# Shared manager instance — avoids loading the model multiple times
_manager = WhisperManager()


def get_manager() -> WhisperManager:
    return _manager


# ── TranscribeWorker — file-based ─────────────────────────────────────────────


class TranscribeWorker(QThread):
    """Background worker for transcribing an audio file."""

    finished = Signal(str)
    error = Signal(str)
    progress = Signal(str)

    def __init__(self, path: str, model_size: str = _DEFAULT_MODEL, download: bool = False):
        super().__init__()
        self._path = path
        self._download = download
        self._model_size = model_size

    def run(self):
        try:
            mgr = get_manager()
            if not mgr.is_loaded() or mgr._model_size != self._model_size:
                self.progress.emit("Downloading the speech model..." if self._download else "Loading the speech model...")
                mgr.load(self._model_size, download=self._download)
            self.progress.emit(f"Transcribing {Path(self._path).name}…")
            text = mgr.transcribe_file(self._path)
            self.finished.emit(text)
        except Exception as e:
            self.error.emit(str(e))


# ── MicRecorderWorker — real-time microphone ──────────────────────────────────


class MicRecorderWorker(QThread):
    """Records from the microphone and emits partial transcripts in 3-second chunks.

    Requires pyaudio. Uses VadDetector to skip silence chunks.
    """

    partial_transcript = Signal(str)   # emitted for each transcribed chunk
    finished = Signal(str)             # full accumulated transcript on stop
    error = Signal(str)
    level = Signal(float)              # 0.0–1.0 amplitude for visualiser

    _CHUNK_SIZE = 1024
    _SAMPLE_RATE = 16000
    _CHANNELS = 1
    _CHUNK_SECONDS = 3

    def __init__(self, model_size: str = _DEFAULT_MODEL):
        super().__init__()
        self._model_size = model_size
        self._stop_flag = False
        self._parts: list[str] = []

    def stop(self):
        self._stop_flag = True

    def run(self):
        try:
            import pyaudio
            from backend.vad_detector import VadDetector

            vad = VadDetector()
            mgr = get_manager()
            if not mgr.is_loaded():
                mgr.load(self._model_size)

            pa = pyaudio.PyAudio()
            stream = pa.open(
                format=pyaudio.paInt16,
                channels=self._CHANNELS,
                rate=self._SAMPLE_RATE,
                input=True,
                frames_per_buffer=self._CHUNK_SIZE,
            )

            frames_per_chunk = self._SAMPLE_RATE * self._CHUNK_SECONDS
            buf: list[bytes] = []
            frames_collected = 0

            while not self._stop_flag:
                data = stream.read(self._CHUNK_SIZE, exception_on_overflow=False)
                buf.append(data)
                frames_collected += self._CHUNK_SIZE

                # Emit amplitude level for visualiser
                import struct as _struct
                samples = _struct.unpack(f"<{len(data)//2}h", data)
                rms = (sum(s * s for s in samples) / len(samples)) ** 0.5 / 32768.0
                self.level.emit(min(1.0, rms * 8))

                if frames_collected >= frames_per_chunk:
                    chunk_bytes = b"".join(buf)
                    buf.clear()
                    frames_collected = 0
                    if vad.is_speech(chunk_bytes):
                        text = mgr.transcribe_chunk(chunk_bytes, self._SAMPLE_RATE)
                        if text:
                            self._parts.append(text)
                            self.partial_transcript.emit(text)

            stream.stop_stream()
            stream.close()
            pa.terminate()
            self.finished.emit(" ".join(self._parts))

        except ImportError:
            self.error.emit("pyaudio not installed. Install it to enable microphone input.")
        except Exception as e:
            self.error.emit(str(e))
