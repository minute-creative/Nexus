"""Compare two models on one question, one model at a time."""
from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from backend.auto_tuner import auto_tune
from backend.hardware_detector import detect_system
from backend.model_manager import ThinkSplitter

_UPDATE_SECONDS = 0.05


class CompareWorker(QThread):
    """Loads each model in turn, answers, then puts the chat's own model back.

    Two models rarely fit in memory together, so they never run side by side.
    """

    status = Signal(int, str)
    text = Signal(int, str)

    def __init__(self, model_manager, paths: list[str], messages: list[dict], gen: dict, parent=None):
        super().__init__(parent)
        self._mm = model_manager
        self._paths = paths
        self._messages = messages
        self._gen = gen
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        chat_model = dict(self._mm.last_load) if self._mm.is_loaded() else {}
        try:
            hardware = detect_system()
            for pane, path in enumerate(self._paths):
                if self._stop:
                    self.status.emit(pane, "Stopped")
                    continue
                try:
                    self._answer(pane, path, hardware)
                except Exception as e:
                    self.status.emit(pane, f"Failed: {e}")
        finally:
            self._restore(chat_model)

    def _answer(self, pane: int, path: str, hardware):
        self.status.emit(pane, "Loading...")
        tuned = auto_tune(hardware, model_name=Path(path).stem, model_path=path)
        self._mm.load(
            path, n_ctx=tuned.n_ctx, n_threads=tuned.n_threads,
            n_threads_batch=tuned.n_threads_batch, n_batch=tuned.n_batch,
            n_gpu_layers=tuned.n_gpu_layers, flash_attn=tuned.flash_attn,
            type_k=tuned.type_k, type_v=tuned.type_v,
            use_mmap=tuned.use_mmap, shared_gpu=tuned.shared_gpu,
        )
        self.status.emit(pane, "Reading the question...")
        asked = time.monotonic()
        started = None
        first_word = None
        count = 0
        held: list[str] = []
        sent = asked
        splitter = ThinkSplitter()

        def show(parts: list[tuple]):
            nonlocal first_word
            for thinking, text in parts:
                if thinking or not (first_word or text.strip()):
                    continue
                if first_word is None:
                    first_word = time.monotonic()
                    self.status.emit(pane, "Writing...")
                    text = text.lstrip()
                held.append(text)

        for chunk in self._mm.stream(self._messages, self._gen):
            if started is None:
                started = time.monotonic()
                self.status.emit(pane, "Thinking...")
            count += 1
            show(splitter.feed(chunk))
            if held and time.monotonic() - sent >= _UPDATE_SECONDS:
                self.text.emit(pane, "".join(held))
                held.clear()
                sent = time.monotonic()
            if self._stop:
                break
        show(splitter.flush())
        if held:
            self.text.emit(pane, "".join(held))
        if first_word is None:
            self.status.emit(pane, "Stopped" if self._stop else "The model wrote no answer")
            return
        writing = time.monotonic() - started
        speed = f", {(count - 1) / writing:.1f} tokens/s" if count > 5 and writing > 0 else ""
        state = "Stopped" if self._stop else "Done"
        self.status.emit(pane, f"{state}: answer began after {first_word - asked:.1f} s{speed}")

    def _restore(self, chat_model: dict):
        try:
            if chat_model:
                self._mm.load(**chat_model)
            else:
                self._mm.unload()
        except Exception as e:
            self.status.emit(len(self._paths) - 1, f"Could not reload the chat model: {e}")


class _ModelPane(QWidget):
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        header = QHBoxLayout()
        header.addWidget(QLabel(title))
        self.combo = QComboBox()
        self.combo.setMinimumWidth(180)
        self.combo.setAccessibleName(title)
        header.addWidget(self.combo, 1)
        layout.addLayout(header)
        self.status = QLabel("Ready")
        self.status.setProperty("class", "muted")
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setAccessibleName(f"{title} answer")
        layout.addWidget(self.output)

    def set_models(self, paths: list[str], default: int):
        chosen = self.combo.currentData()
        self.combo.clear()
        for p in paths:
            self.combo.addItem(Path(p).stem, str(p))
        index = self.combo.findData(chosen) if chosen else -1
        self.combo.setCurrentIndex(index if index >= 0 else min(default, len(paths) - 1))

    def append(self, text: str):
        bar = self.output.verticalScrollBar()
        follow = bar.value() >= bar.maximum() - 4
        cursor = QTextCursor(self.output.document())
        cursor.movePosition(QTextCursor.End)
        cursor.insertText(text)
        if follow:
            bar.setValue(bar.maximum())


class CompareWindow(QMainWindow):
    # True while the models are swapped, so the chat can wait.
    running_changed = Signal(bool)

    def __init__(self, model_manager, available_model_paths: list[str], parent=None,
                 settings_manager=None):
        super().__init__(parent)
        self.setWindowTitle("Compare Models - MiniKeep.ai")
        self.resize(1100, 680)
        self._mm = model_manager
        self._sm = settings_manager
        self._worker: CompareWorker | None = None
        self._paths: list[str] = []
        self._setup_ui()
        self.set_models(available_model_paths)

    def _setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        title = QLabel("Ask two models the same question")
        title.setProperty("class", "subheading")
        root.addWidget(title)
        self._hint = QLabel()
        self._hint.setProperty("class", "muted")
        self._hint.setWordWrap(True)
        root.addWidget(self._hint)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self._panes = [_ModelPane("Model A"), _ModelPane("Model B")]
        for pane in self._panes:
            splitter.addWidget(pane)
        root.addWidget(splitter, 1)

        bar = QHBoxLayout()
        self._input = QLineEdit()
        self._input.setPlaceholderText("Type a question for both models")
        self._input.setMinimumHeight(36)
        self._input.returnPressed.connect(self._send)
        self._send_btn = QPushButton("Compare")
        self._send_btn.setProperty("class", "primary")
        self._send_btn.setFixedHeight(36)
        self._send_btn.clicked.connect(self._send)
        self._stop_btn = QPushButton("Stop")
        self._stop_btn.setProperty("class", "danger")
        self._stop_btn.setFixedHeight(36)
        self._stop_btn.setVisible(False)
        self._stop_btn.clicked.connect(self.stop)
        bar.addWidget(self._input)
        bar.addWidget(self._send_btn)
        bar.addWidget(self._stop_btn)
        root.addLayout(bar)

    def set_models(self, paths: list[str]):
        if self.is_running():
            return
        self._paths = [str(p) for p in paths]
        for i, pane in enumerate(self._panes):
            pane.set_models(self._paths, default=i)
        enough = len(self._paths) >= 2
        self._send_btn.setEnabled(enough)
        self._hint.setText(
            "The models answer one after the other. Your chat model is put back at the end."
            if enough else "You need two downloaded models to compare. Download another one first.")

    def is_running(self) -> bool:
        return self._worker is not None

    def _send(self):
        question = self._input.text().strip()
        if not question or self.is_running() or not self._send_btn.isEnabled():
            return
        if self._mm.is_busy():
            self._hint.setText("The chat is still using the model. Try again when it has finished.")
            return
        for pane in self._panes:
            pane.output.clear()
            pane.status.setText("Waiting")
        s = self._sm.get("model", {}) if self._sm else {}
        gen = {k: s[k] for k in ("max_tokens", "temperature", "top_p", "top_k", "repeat_penalty") if k in s}
        self._worker = CompareWorker(
            self._mm, [p.combo.currentData() for p in self._panes],
            [{"role": "user", "content": question}], gen, self)
        self._worker.status.connect(lambda i, text: self._panes[i].status.setText(text))
        self._worker.text.connect(lambda i, text: self._panes[i].append(text))
        self._worker.finished.connect(self._on_done)
        self._set_running(True)
        self._worker.start()

    def stop(self):
        if self._worker:
            self._worker.stop()
            self._stop_btn.setEnabled(False)

    def wait(self, ms: int = 30_000):
        """Stop and wait, for when the app closes."""
        if self._worker:
            self._worker.stop()
            self._worker.wait(ms)

    def _on_done(self):
        self._worker = None
        self._set_running(False)

    def _set_running(self, running: bool):
        self._send_btn.setVisible(not running)
        self._stop_btn.setVisible(running)
        self._stop_btn.setEnabled(True)
        self._input.setEnabled(not running)
        for pane in self._panes:
            pane.combo.setEnabled(not running)
        self.running_changed.emit(running)

    def closeEvent(self, event):
        self.stop()
        super().closeEvent(event)
