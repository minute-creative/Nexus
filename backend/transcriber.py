"""Local Whisper transcription via faster-whisper (runs on CPU, no cloud)."""
import os
from pathlib import Path

from PySide6.QtCore import QThread, Signal

SUPPORTED_EXTS = {".mp3", ".wav", ".m4a", ".ogg", ".webm", ".flac", ".aac", ".opus", ".wma"}

# Whisper model size: tiny is fast (~30s), base is more accurate (~60s)
_DEFAULT_MODEL = "tiny"
_model_cache = {}


def _get_model(size: str = _DEFAULT_MODEL):
    if size not in _model_cache:
        from faster_whisper import WhisperModel
        _model_cache[size] = WhisperModel(size, device="cpu", compute_type="int8")
    return _model_cache[size]


def transcribe(audio_path: str, model_size: str = _DEFAULT_MODEL) -> str:
    model = _get_model(model_size)
    segments, _ = model.transcribe(audio_path, beam_size=5)
    return " ".join(seg.text.strip() for seg in segments).strip()


class TranscribeWorker(QThread):
    finished = Signal(str)   # transcribed text
    error = Signal(str)
    progress = Signal(str)   # status updates

    def __init__(self, path: str, model_size: str = _DEFAULT_MODEL):
        super().__init__()
        self._path = path
        self._model_size = model_size

    def run(self):
        try:
            self.progress.emit("Loading Whisper model…")
            model = _get_model(self._model_size)
            self.progress.emit(f"Transcribing {Path(self._path).name}…")
            segments, info = model.transcribe(self._path, beam_size=5)
            text = " ".join(seg.text.strip() for seg in segments).strip()
            self.finished.emit(text)
        except ImportError:
            self.error.emit(
                "faster-whisper not installed.\n"
                "Run: pip install faster-whisper"
            )
        except Exception as e:
            self.error.emit(str(e))
