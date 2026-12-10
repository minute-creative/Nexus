"""Clipboard monitor: watch for interesting patterns and emit signals for toast notifications."""

from __future__ import annotations

import re

from PySide6.QtCore import QObject, QTimer, Signal


# Patterns that suggest actionable content
_PATTERNS = [
    ("traceback",   re.compile(r"Traceback \(most recent call last\)", re.I)),
    ("error",       re.compile(r"(Error|Exception|FATAL|CRITICAL):", re.I)),
    ("url",         re.compile(r"https?://[^\s]{12,}", re.I)),
    ("code",        re.compile(r"(def |class |import |function |const |var |let )\w")),
    ("json",        re.compile(r'^\s*[\[{]')),
]

_MIN_LENGTH = 20
_POLL_MS    = 2000  # check every 2 s


class ClipboardMonitor(QObject):
    """Polls the clipboard and emits *interesting_content* when it changes to something notable."""

    interesting_content = Signal(str, str)  # (pattern_name, text_preview)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._last_text = ""
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._check)
        self._enabled = False

    def start(self):
        self._enabled = True
        self._timer.start(_POLL_MS)

    def stop(self):
        self._enabled = False
        self._timer.stop()

    def is_running(self) -> bool:
        return self._timer.isActive()

    def _check(self):
        try:
            from PySide6.QtWidgets import QApplication
            clip = QApplication.clipboard().text()
        except Exception:
            return

        if clip == self._last_text or len(clip) < _MIN_LENGTH:
            return

        self._last_text = clip
        label = self._classify(clip)
        if label:
            preview = clip[:120].replace("\n", " ").strip()
            self.interesting_content.emit(label, preview)

    def _classify(self, text: str) -> str | None:
        for name, pattern in _PATTERNS:
            if pattern.search(text):
                return name
        return None


# Human-readable labels for each pattern
PATTERN_LABELS = {
    "traceback": "Python traceback",
    "error":     "error message",
    "url":       "URL",
    "code":      "code snippet",
    "json":      "JSON data",
}


def suggest_action(pattern_name: str) -> str:
    return {
        "traceback": "Want me to explain and fix this error?",
        "error":     "Want me to explain this error?",
        "url":       "Want me to summarize this link?",
        "code":      "Want me to explain this code?",
        "json":      "Want me to explain this JSON?",
    }.get(pattern_name, "Want me to help with this?")
