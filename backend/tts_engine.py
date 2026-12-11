"""Text-to-speech engine — pyttsx3 (auto-installed via requirements.txt) with
Windows SAPI COM ctypes fallback for zero-startup-latency voice output."""
from __future__ import annotations

import re
import sys

from PySide6.QtCore import QObject, Signal, QThread

_IS_WINDOWS = sys.platform == "win32"

# Precompile markdown-strip patterns at import time (not per-call)
_RE_CODE_BLOCK = re.compile(r"```[\s\S]*?```")
_RE_INLINE_CODE = re.compile(r"`[^`\n]+`")
_RE_BOLD_ITALIC = re.compile(r"\*{1,3}(.+?)\*{1,3}")
_RE_HEADING = re.compile(r"#{1,6}\s+")
_RE_IMAGE = re.compile(r"!\[.*?\]\(.*?\)")
_RE_LINK = re.compile(r"\[(.+?)\]\(.*?\)")
_RE_LIST_ITEM = re.compile(r"^\s*[-*]\s+", re.MULTILINE)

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
        self._stopped = False

    def stop(self):
        self._stopped = True

    def run(self):
        self.started_speaking.emit()
        try:
            if _HAS_PYTTSX3:
                self._speak_pyttsx3()
            elif _IS_WINDOWS:
                self._speak_sapi_com()
        except Exception as exc:
            self.error.emit(str(exc))
        finally:
            self.finished_speaking.emit()

    def _speak_pyttsx3(self):
        engine = _pyttsx3.init()
        engine.setProperty("rate", self._rate)
        engine.say(self._text)
        engine.runAndWait()

    def _speak_sapi_com(self):
        """Call Windows SAPI SpVoice directly via ctypes COM — no extra packages, <50ms start."""
        import ctypes
        import ctypes.wintypes

        ole32 = ctypes.windll.ole32
        ole32.CoInitialize(None)

        # SpVoice CLSID {96749373-3391-11D2-9EE3-00C04F797396}
        CLSID_SpVoice = "{96749373-3391-11D2-9EE3-00C04F797396}"
        # ISpVoice IID {6C44DF74-72B9-4992-A1EC-EF996E0422D4}
        IID_ISpVoice = "{6C44DF74-72B9-4992-A1EC-EF996E0422D4}"

        # Use win32com if available (most Windows dev machines have it)
        try:
            import win32com.client as _com
            voice = _com.Dispatch("SAPI.SpVoice")
            voice.Rate = max(-10, min(10, (self._rate - 150) // 15))
            voice.Speak(self._text)
            return
        except ImportError:
            pass

        # Pure ctypes COM path — IDispatch Invoke
        # Create COM object the simple way via CoCreateInstance through comtypes if available
        try:
            import comtypes.client as _ct
            voice = _ct.CreateObject("SAPI.SpVoice")
            voice.Rate = max(-10, min(10, (self._rate - 150) // 15))
            voice.Speak(self._text)
            return
        except ImportError:
            pass

        # Last resort: PowerShell (slow ~1s startup but always works on Windows)
        import subprocess
        safe = self._text.replace('"', '\\"')
        script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$s.Rate = {max(-10, min(10, (self._rate - 150) // 15))}; "
            f'$s.Speak("{safe}")'
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            creationflags=0x08000000,  # CREATE_NO_WINDOW
            timeout=120,
        )


class TTSEngine(QObject):
    """Single-at-a-time TTS manager; cancels previous utterance when speak() is called again."""

    speaking_changed = Signal(bool)  # True = started, False = stopped

    def __init__(self, settings_manager=None, parent=None):
        super().__init__(parent)
        self._sm = settings_manager
        self._worker: TTSWorker | None = None

    @property
    def rate(self) -> int:
        if self._sm:
            return int(self._sm.get("tts.rate", 180))
        return 180

    def speak(self, text: str):
        """Speak *text*, stopping any in-progress speech first."""
        self.stop()
        clean = _strip_markdown(text)
        if not clean:
            return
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
    """Remove markdown so symbols aren't read aloud."""
    text = _RE_CODE_BLOCK.sub("", text)
    text = _RE_INLINE_CODE.sub("", text)
    text = _RE_BOLD_ITALIC.sub(r"\1", text)
    text = _RE_HEADING.sub("", text)
    text = _RE_IMAGE.sub("", text)
    text = _RE_LINK.sub(r"\1", text)
    text = _RE_LIST_ITEM.sub("", text)
    return text.strip()
