"""Local Whisper transcription via faster-whisper (bundled in .exe, no separate install)."""
from pathlib import Path

from PySide6.QtCore import QThread, Signal

SUPPORTED_EXTS = {".mp3", ".wav", ".m4a", ".ogg", ".webm", ".flac", ".aac", ".opus", ".wma"}

# Models stored in ~/.nexus/whisper_models/ — downloaded once on first use (~75 MB for tiny)
_MODEL_DIR = Path.home() / ".nexus" / "whisper_models"
_DEFAULT_MODEL = "tiny"
_model_cache = {}


def _get_model(size: str = _DEFAULT_MODEL):
    if size not in _model_cache:
        from faster_whisper import WhisperModel
        _MODEL_DIR.mkdir(parents=True, exist_ok=True)
        _model_cache[size] = WhisperModel(
            size,
            device="cpu",
            compute_type="int8",
            download_root=str(_MODEL_DIR),
        )
    return _model_cache[size]


class TranscribeWorker(QThread):
    finished = Signal(str)
    error = Signal(str)
    progress = Signal(str)

    def __init__(self, path: str, model_size: str = _DEFAULT_MODEL):
        super().__init__()
        self._path = path
        self._model_size = model_size

    def run(self):
        try:
            first_run = not any((_MODEL_DIR / self._model_size).glob("*.bin")
                                 if (_MODEL_DIR / self._model_size).exists() else [])
            if first_run:
                self.progress.emit("Downloading Whisper model (~75 MB, one time)…")
            else:
                self.progress.emit("Loading Whisper…")

            model = _get_model(self._model_size)
            self.progress.emit(f"Transcribing {Path(self._path).name}…")
            segments, _ = model.transcribe(self._path, beam_size=5)
            text = " ".join(seg.text.strip() for seg in segments).strip()
            self.finished.emit(text)
        except Exception as e:
            self.error.emit(str(e))
