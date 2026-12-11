"""Text-to-speech engine — Windows SAPI via pyttsx3 (preferred) or PowerShell fallback."""
from __future__ import annotations

import sys
import subprocess
import threading
from typing import Callable

from PySide6.QtCore import QObject, Signal, QThread

_IS_WINDOWS = sys.platform == "win32"

try:
    import pyttsx3 as _pyttsx3
    _HAS_PYTTSX3 = True
except ImportError:
    _HAS_PYTTSX3 = False


class TTSWorker(QThread):
    """Background thread that speaks text without blocking the UI."""

    started_speaking = Signal()
    finished_speaking = Signal()
    error = Signal(str)

    def __init__(self, text: str, rate: int = 180, parent=None):
        super().__init__(parent)
        self._text = text
        self._rate = rate
        self._stop_flag = False

    def stop(self):
        self._stop_flag = True

    def run(self):
        self.started_speaking.emit()
        try:
            if _HAS_PYTTSX3:
                self._speak_pyttsx3()
            elif _IS_WINDOWS:
                self._speak_powershell()
        except Exception as exc:
            self.error.emit(str(exc))
        finally:
            self.finished_speaking.emit()

    def _speak_pyttsx3(self):
        engine = _pyttsx3.init()
        engine.setProperty("rate", self._rate)
        engine.say(self._text)
        engine.runAndWait()

    def _speak_powershell(self):
        # Escape single quotes in text
        safe = self._text.replace("'", "\\'")
        script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$s.Rate = {max(-10, min(10, (self._rate - 150) // 15))}; "
            f"$s.Speak('{safe}')"
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            creationflags=0x08000000 if _IS_WINDOWS else 0,  # CREATE_NO_WINDOW
            timeout=120,
        )


class TTSEngine(QObject):
    """Manages a single-at-a-time TTS worker; cancels previous utterance on new speak()."""

    speaking_changed = Signal(bool)  # True = started, False = finished

    def __init__(self, settings_manager=None, parent=None):
        super().__init__(parent)
        self._sm = settings_manager
        self._worker: TTSWorker | None = None

    @property
    def enabled(self) -> bool:
        if self._sm:
            return self._sm.get("tts.enabled", False)
        return False

    @property
    def rate(self) -> int:
        if self._sm:
            return int(self._sm.get("tts.rate", 180))
        return 180

    def speak(self, text: str):
        """Speak *text*, cancelling any in-progress speech first."""
        self.stop()
        if not text.strip():
            return
        # Strip markdown formatting before speaking
        clean = _strip_markdown(text)
        self._worker = TTSWorker(clean, rate=self.rate, parent=self)
        self._worker.started_speaking.connect(lambda: self.speaking_changed.emit(True))
        self._worker.finished_speaking.connect(lambda: self.speaking_changed.emit(False))
        self._worker.start()

    def stop(self):
        if self._worker and self._worker.isRunning():
            self._worker.stop()
            self._worker.quit()
            self._worker.wait(500)
        self._worker = None

    def is_available(self) -> bool:
        return _HAS_PYTTSX3 or _IS_WINDOWS


def _strip_markdown(text: str) -> str:
    """Remove markdown symbols so they aren't read aloud."""
    import re
    text = re.sub(r"```[\s\S]*?```", "", text)       # code blocks
    text = re.sub(r"`[^`\n]+`", "", text)             # inline code
    text = re.sub(r"\*{1,3}(.+?)\*{1,3}", r"\1", text)
    text = re.sub(r"#{1,6}\s+", "", text)
    text = re.sub(r"!\[.*?\]\(.*?\)", "", text)       # images
    text = re.sub(r"\[(.+?)\]\(.*?\)", r"\1", text)  # links
    text = re.sub(r"^\s*[-*]\s+", "", text, flags=re.MULTILINE)
    return text.strip()
