"""Speech to text on this PC: Whisper, run by OpenVINO.

The encoder takes most of the time and is 10 to 40 times faster on an Intel graphics chip, so it
goes there when there is one. The decoder stays on the processor, because the graphics
driver needs half a minute to prepare it.
"""

from __future__ import annotations

import json
import shutil
import threading
from pathlib import Path
from typing import NamedTuple, Optional

import numpy as np
from PySide6.QtCore import QThread, Signal

from backend import voice_cleanup

SUPPORTED_EXTS = {".mp3", ".wav", ".m4a", ".ogg", ".webm", ".flac", ".aac", ".opus", ".wma"}

_MODEL_DIR = Path.home() / ".nexus" / "whisper_models"


class SpeechModel(NamedTuple):
    label: str
    repo: str
    size_mb: int


MODELS = {
    "turbo": SpeechModel("Most accurate", "OpenVINO/whisper-large-v3-turbo-int8-ov", 789),
    "small": SpeechModel("Small", "OpenVINO/whisper-small-int8-ov", 244),
}
DEFAULT_MODEL = "turbo"

_FILES = ("openvino_encoder_model.*", "openvino_decoder_model.*", "openvino_detokenizer.*",
          "generation_config.json", "preprocessor_config.json")
_RATE = 16000
_WINDOW_S = 30

LANGUAGES = (
    "af am ar as az ba be bg bn bo br bs ca cs cy da de el en es et eu fa fi fo fr gl gu ha haw he hi "
    "hr ht hu hy id is it ja jw ka kk km kn ko la lb ln lo lt lv mg mi mk ml mn mr ms mt my ne nl nn no "
    "oc pa pl ps pt ro ru sa sd si sk sl sn so sq sr su sv sw ta te tg th tk tl tr tt uk ur uz vi yi yo zh yue"
).split()


def model_folder(name: str) -> Path:
    return _MODEL_DIR / ("models--" + MODELS[name].repo.replace("/", "--"))


def _snapshot(name: str) -> Optional[Path]:
    """Folder with the complete model, or None."""
    for folder in model_folder(name).glob("snapshots/*"):
        if all(any(folder.glob(pattern)) for pattern in _FILES):
            return folder
    return None


def is_downloaded(name: str = DEFAULT_MODEL) -> bool:
    return _snapshot(name) is not None


def downloaded_mb(name: str) -> int:
    """Size on disk so far, also while a download is running."""
    files = [f for f in model_folder(name).rglob("*") if f.is_file() and not f.is_symlink()]
    return sum(f.stat().st_size for f in files) >> 20


def download(name: str) -> None:
    from huggingface_hub import snapshot_download

    snapshot_download(MODELS[name].repo, cache_dir=str(_MODEL_DIR), allow_patterns=list(_FILES))


def remove(name: str) -> None:
    shutil.rmtree(model_folder(name), ignore_errors=True)


def _trim_loop(tokens: list[int]) -> bool:
    """Cut a phrase the model keeps repeating. True if it was stuck."""
    for n in range(1, 13):
        times = max(3, 8 // n)
        if len(tokens) >= n * times and tokens[-n * times:] == tokens[-n:] * times:
            del tokens[len(tokens) - n * (times - 1):]
            return True
    return False


def _windows(audio: np.ndarray) -> list[np.ndarray]:
    """Cut the recording at pauses into pieces that fit the model, without the silence."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    options = VadOptions(max_speech_duration_s=_WINDOW_S - 2, min_silence_duration_ms=500)
    pieces, start, end = [], None, 0
    for span in get_speech_timestamps(audio, options):
        if start is not None and span["end"] - start > _WINDOW_S * _RATE:
            pieces.append(audio[start:end])
            start = None
        if start is None:
            start = span["start"]
        end = span["end"]
    if start is not None:
        pieces.append(audio[start:end])
    return pieces


class SpeechToText:
    """One loaded speech model. Create it off the UI thread: loading takes seconds."""

    def __init__(self, name: str = DEFAULT_MODEL):
        import openvino
        import openvino_tokenizers  # noqa: F401  adds the text step to OpenVINO
        from faster_whisper.feature_extractor import FeatureExtractor

        folder = _snapshot(name)
        if folder is None:
            raise RuntimeError("The speech model is not downloaded.")
        core = openvino.Core()
        core.set_property({"CACHE_DIR": str(_MODEL_DIR / "prepared")})
        encoder = str(folder / "openvino_encoder_model.xml")
        self.device = "GPU" if "GPU" in core.available_devices else "CPU"
        try:
            self._encoder = core.compile_model(encoder, self.device)
        except RuntimeError:
            self.device = "CPU"
            self._encoder = core.compile_model(encoder, "CPU")
        self._decoder = core.compile_model(
            str(folder / "openvino_decoder_model.xml"), "CPU", {"PERFORMANCE_HINT": "LATENCY"}
        ).create_infer_request()
        self._to_text = core.compile_model(str(folder / "openvino_detokenizer.xml"), "CPU")
        self._rules = json.loads((folder / "generation_config.json").read_text(encoding="utf-8"))
        bands = json.loads((folder / "preprocessor_config.json").read_text(encoding="utf-8"))["feature_size"]
        self._features = FeatureExtractor(feature_size=bands)

    def transcribe(self, recording, language: Optional[str] = None) -> str:
        """Return the words in an audio file or a 16 kHz array."""
        if not isinstance(recording, np.ndarray):
            from faster_whisper.audio import decode_audio

            recording = decode_audio(str(recording), sampling_rate=_RATE)
        texts = []
        for piece in _windows(recording):
            heard = self._hear(piece)
            language = language or self._language(heard)
            texts.append(self._write(heard, language))
        return " ".join(t for t in texts if t)

    def detect_language(self, recording: np.ndarray) -> str:
        return self._language(self._hear(recording[:_WINDOW_S * _RATE]))

    def _hear(self, piece: np.ndarray) -> np.ndarray:
        frames = _WINDOW_S * 100
        padded = np.pad(piece[:_WINDOW_S * _RATE], (0, max(0, _WINDOW_S * _RATE - len(piece))))
        features = self._features(padded.astype(np.float32))[None, :, :frames]
        return self._encoder(features.astype(np.float32))[0].copy()

    def _next(self, tokens: list[int], heard: np.ndarray) -> np.ndarray:
        result = self._decoder.infer({
            "input_ids": np.array([tokens], np.int64), "encoder_hidden_states": heard,
            "beam_idx": np.zeros(1, np.int32)})
        return result[0][0, -1].copy()

    def _language(self, heard: np.ndarray) -> str:
        self._decoder.reset_state()
        scores = self._next([self._rules["decoder_start_token_id"]], heard)
        return max(self._rules["lang_to_id"].items(), key=lambda item: scores[item[1]])[0].strip("<|>")

    def _write(self, heard: np.ndarray, language: str) -> str:
        rules = self._rules
        self._decoder.reset_state()
        step = [rules["decoder_start_token_id"], rules["lang_to_id"][f"<|{language}|>"],
                rules["task_to_id"]["transcribe"], rules["no_timestamps_token_id"]]
        written: list[int] = []
        while len(written) < 440:
            scores = self._next(step, heard)
            scores[rules["suppress_tokens"]] = -np.inf
            if not written:
                scores[rules["begin_suppress_tokens"]] = -np.inf
            token = int(scores.argmax())
            if token == rules["eos_token_id"]:
                break
            written.append(token)
            if _trim_loop(written):
                break
            step = [token]
        return self._to_text(np.array([written], np.int64))[0][0].strip() if written else ""


class TranscribeWorker(QThread):
    """Turns one recording into text.

    Start it when recording starts: the model then loads while the user speaks.
    """

    heard = Signal(str)   # the words as spoken
    tidied = Signal(str)  # the same text after the chat model tidied it, if that was asked for
    error = Signal(str)
    progress = Signal(str)

    def __init__(self, model: str = DEFAULT_MODEL, language: Optional[str] = None, tidy_with=None):
        super().__init__()
        self._model = model
        self._language = language
        self._tidy_with = tidy_with
        self._recording: Optional[str] = None
        self._ready = threading.Event()

    def give(self, recording: Optional[str]) -> None:
        """Hand over the finished recording, or None to stop without text."""
        self._recording = recording
        self._ready.set()

    def run(self):
        try:
            if not is_downloaded(self._model):
                self.progress.emit(f"Downloading the speech model ({MODELS[self._model].size_mb} MB)...")
                download(self._model)
            speech = SpeechToText(self._model)
            self._ready.wait()
            if self._recording is None:
                return
            self.progress.emit("Writing down what was said...")
            text = speech.transcribe(self._recording, self._language)
            # It can need over 1 GB, which the chat model should have back.
            del speech
        except Exception as e:
            self._ready.wait()
            self.error.emit(str(e))
            return
        self.heard.emit(text)
        if text and self._tidy_with is not None:
            try:
                self.tidied.emit(voice_cleanup.tidy(self._tidy_with, text))
            except Exception:
                self.tidied.emit(text)
