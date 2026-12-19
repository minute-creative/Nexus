"""Speech to text on this PC with faster-whisper."""

from __future__ import annotations

import os
import shutil
import threading
from pathlib import Path
from typing import NamedTuple, Optional

from PySide6.QtCore import QThread, Signal

from backend import voice_cleanup

SUPPORTED_EXTS = {".mp3", ".wav", ".m4a", ".ogg", ".webm", ".flac", ".aac", ".opus", ".wma"}

_MODEL_DIR = Path.home() / ".nexus" / "whisper_models"


class SpeechModel(NamedTuple):
    label: str
    repo: str
    size_mb: int


MODELS = {
    "small": SpeechModel("Standard", "Systran/faster-whisper-small", 465),
    "large-v3-turbo": SpeechModel(
        "Most accurate", "mobiuslabsgmbh/faster-whisper-large-v3-turbo", 1550),
}
DEFAULT_MODEL = "small"

LANGUAGES = (
    "af am ar as az ba be bg bn bo br bs ca cs cy da de el en es et eu fa fi fo fr gl gu ha haw he hi "
    "hr ht hu hy id is it ja jw ka kk km kn ko la lb ln lo lt lv mg mi mk ml mn mr ms mt my ne nl nn no "
    "oc pa pl ps pt ro ru sa sd si sk sl sn so sq sr su sv sw ta te tg th tk tl tr tt uk ur uz vi yi yo zh yue"
).split()


def model_folder(name: str) -> Path:
    return _MODEL_DIR / ("models--" + MODELS[name].repo.replace("/", "--"))


def is_downloaded(name: str = DEFAULT_MODEL) -> bool:
    return any(model_folder(name).glob("snapshots/*/model.bin"))


def downloaded_mb(name: str) -> int:
    """Size on disk so far, also while a download is running."""
    return sum(f.stat().st_size for f in model_folder(name).glob("blobs/*")) >> 20 or sum(
        f.stat().st_size for f in model_folder(name).glob("snapshots/*/*")) >> 20


def remove(name: str) -> None:
    shutil.rmtree(model_folder(name), ignore_errors=True)


class WhisperManager:
    """Holds one speech model at a time."""

    def __init__(self):
        self._model = None
        self._name = ""
        self._lock = threading.Lock()

    def load(self, name: str = DEFAULT_MODEL, download: bool = False) -> None:
        """Load the model. It is only fetched from the internet if *download* is set."""
        with self._lock:
            if self._model is not None and self._name == name:
                return
            from faster_whisper import WhisperModel

            self._model = None
            _MODEL_DIR.mkdir(parents=True, exist_ok=True)
            self._model = WhisperModel(
                MODELS[name].repo, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4,
                download_root=str(_MODEL_DIR), local_files_only=not download)
            self._name = name

    def unload(self) -> None:
        with self._lock:
            self._model = None
            self._name = ""

    def is_loaded(self) -> bool:
        return self._model is not None

    def transcribe_file(self, path, language: Optional[str] = None) -> str:
        with self._lock:
            if self._model is None:
                raise RuntimeError("The speech model is not loaded.")
            # Skipping silence and not feeding earlier text back in stops the model from
            # inventing or repeating sentences.
            parts, _ = self._model.transcribe(
                path, language=language, beam_size=5, vad_filter=True,
                condition_on_previous_text=False, temperature=(0.0, 0.4))
            return " ".join(p.text.strip() for p in parts).strip()


class TranscribeWorker(QThread):
    """Turns a recording into text, then lets the chat model tidy it if asked."""

    finished = Signal(str, str)  # the words as heard, the text to use
    error = Signal(str)
    progress = Signal(str)

    def __init__(self, path: str, model: str = DEFAULT_MODEL, language: Optional[str] = None,
                 download: bool = False, tidy_with=None):
        super().__init__()
        self._path = path
        self._model = model
        self._language = language
        self._download = download
        self._tidy_with = tidy_with

    def run(self):
        speech = WhisperManager()
        try:
            self.progress.emit("Downloading the speech model..." if self._download else "Loading the speech model...")
            speech.load(self._model, self._download)
            self.progress.emit("Writing down what was said...")
            heard = speech.transcribe_file(self._path, self._language)
        except Exception as e:
            self.error.emit(str(e))
            return
        finally:
            # It can need over 1 GB, which the chat model should have back.
            speech.unload()
        text = heard
        if heard and self._tidy_with is not None:
            self.progress.emit("Tidying the text with your AI model...")
            try:
                text = voice_cleanup.tidy(self._tidy_with, heard)
            except Exception:
                text = heard
        self.finished.emit(heard, text)
