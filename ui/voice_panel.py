"""Settings page for speech to text: model, language and tidying."""

from __future__ import annotations

from PySide6.QtCore import QLocale, QThread, QTimer
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QGroupBox, QHBoxLayout, QLabel, QPushButton, QRadioButton, QVBoxLayout, QWidget,
)

from backend import transcriber

_NAMES = {"jw": "Javanese", "yue": "Cantonese", "zh": "Chinese (Mandarin)", "no": "Norwegian", "tl": "Filipino"}
_DETAILS = {
    "small": "Good for English, Spanish, French, German, Portuguese, Russian and Indonesian.",
    "large-v3-turbo": "Better in almost every language. Slower, and needs about 2 GB of free memory while it listens.",
}


def language_name(code: str) -> str:
    return _NAMES.get(code) or QLocale.languageToString(QLocale(code).language())


class _SpeechDownload(QThread):
    def __init__(self, name: str):
        super().__init__()
        self.name = name
        self.error = ""

    def run(self):
        try:
            from faster_whisper import download_model

            download_model(transcriber.MODELS[self.name].repo, cache_dir=str(transcriber._MODEL_DIR))
        except Exception as e:
            self.error = str(e)


# Kept here so that closing Settings does not stop the download.
_download: _SpeechDownload | None = None


class VoicePanel(QWidget):
    def __init__(self, settings_manager, parent=None):
        super().__init__(parent)
        self._sm = settings_manager
        self._watch = QTimer(self)
        self._watch.setInterval(1000)
        self._watch.timeout.connect(self._show_progress)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        intro = QLabel("Your voice is turned into text on this PC. Recordings never leave it, and they are "
                       "deleted as soon as the text is ready.")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        box = QGroupBox("Speech model")
        rows = QVBoxLayout(box)
        chosen = settings_manager.get("voice.model", transcriber.DEFAULT_MODEL)
        self._buttons: dict[str, QPushButton] = {}
        for name, model in transcriber.MODELS.items():
            row = QHBoxLayout()
            pick = QRadioButton(model.label)
            pick.setChecked(name == chosen)
            pick.toggled.connect(lambda on, n=name: on and self._sm.set("voice.model", n))
            button = QPushButton()
            button.setAccessibleName(f"Download or remove the speech model {model.label}")
            button.clicked.connect(lambda _=False, n=name: self._toggle(n))
            self._buttons[name] = button
            row.addWidget(pick, 1)
            row.addWidget(button)
            rows.addLayout(row)
            note = QLabel(_DETAILS[name])
            note.setWordWrap(True)
            note.setProperty("class", "muted")
            rows.addWidget(note)
        self._status = QLabel()
        self._status.setWordWrap(True)
        rows.addWidget(self._status)
        layout.addWidget(box)

        box = QGroupBox("Language")
        rows = QVBoxLayout(box)
        self._language = QComboBox()
        self._language.setAccessibleName("Spoken language")
        self._language.addItem("Find it automatically", "")
        for name, code in sorted((language_name(c), c) for c in transcriber.LANGUAGES):
            self._language.addItem(name, code)
        self._language.setCurrentIndex(max(0, self._language.findData(settings_manager.get("voice.language", ""))))
        self._language.currentIndexChanged.connect(
            lambda: self._sm.set("voice.language", self._language.currentData()))
        rows.addWidget(self._language)
        note = QLabel("Choosing the language gives better text, above all for short recordings.")
        note.setWordWrap(True)
        note.setProperty("class", "muted")
        rows.addWidget(note)
        layout.addWidget(box)

        box = QGroupBox("Tidy the text")
        rows = QVBoxLayout(box)
        tidy = QCheckBox("Fix and format what I say with my AI model")
        tidy.setChecked(settings_manager.get("voice.tidy", True) is True)
        tidy.toggled.connect(lambda on: self._sm.set("voice.tidy", on))
        rows.addWidget(tidy)
        note = QLabel("Adds punctuation, removes filler words and makes lists. It runs on this PC and needs a chat "
                      "model to be loaded. You can always go back to your exact words.")
        note.setWordWrap(True)
        note.setProperty("class", "muted")
        rows.addWidget(note)
        layout.addWidget(box)
        layout.addStretch()
        if _download:
            self._follow()
        self._show_buttons()

    def _show_buttons(self):
        for name, button in self._buttons.items():
            button.setText("Remove" if transcriber.is_downloaded(name)
                           else f"Download ({transcriber.MODELS[name].size_mb} MB)")
            button.setEnabled(_download is None)

    def _toggle(self, name: str):
        if transcriber.is_downloaded(name):
            transcriber.remove(name)
            self._status.setText("")
            self._show_buttons()
            return
        global _download
        _download = _SpeechDownload(name)
        self._follow()
        _download.start()
        self._show_buttons()

    def _follow(self):
        _download.finished.connect(self._on_done)
        self._show_progress()
        self._watch.start()

    def _show_progress(self):
        if _download is None:
            return
        model = transcriber.MODELS[_download.name]
        self._status.setText(f"Downloading from huggingface.co: {transcriber.downloaded_mb(_download.name)} "
                             f"of {model.size_mb} MB")

    def _on_done(self):
        global _download
        self._watch.stop()
        error = self.sender().error
        _download = None
        self._status.setText(f"The download failed: {error}" if error else "Ready. It now works without internet.")
        self._show_buttons()
