"""Side-by-side model comparison view — two models answer the same prompt simultaneously."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QSplitter,
    QLabel, QTextEdit, QScrollArea, QPushButton, QFrame,
)

from backend.model_manager import ModelManager, InferenceWorker


class _ModelPane(QWidget):
    """Single column showing one model's response."""

    def __init__(self, label: str, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        header = QHBoxLayout()
        self._model_label = QLabel(label)
        self._model_label.setStyleSheet("font-weight: bold; color: #a1a1aa;")
        header.addWidget(self._model_label)
        header.addStretch()
        self._stats_label = QLabel("")
        self._stats_label.setStyleSheet("color: #71717a; font-size: 11px;")
        header.addWidget(self._stats_label)
        layout.addLayout(header)

        self._output = QTextEdit()
        self._output.setReadOnly(True)
        self._output.setStyleSheet(
            "background: #18181b; color: #f4f4f5; border: 1px solid #3f3f46;"
            "border-radius: 6px; padding: 8px;"
        )
        layout.addWidget(self._output)

        self._spinner = QLabel("Generating…")
        self._spinner.setStyleSheet("color: #71717a; font-size: 11px;")
        self._spinner.setVisible(False)
        layout.addWidget(self._spinner)

    def set_model_name(self, name: str):
        self._model_label.setText(name)

    def start(self):
        self._output.clear()
        self._spinner.setVisible(True)
        self._t0 = QTimer()
        self._tokens = 0
        self._start_ms = 0
        from PySide6.QtCore import QDateTime
        self._start_ms = QDateTime.currentMSecsSinceEpoch()

    def append_token(self, tok: str):
        self._tokens += 1
        cursor = self._output.textCursor()
        cursor.movePosition(cursor.End)
        cursor.insertText(tok)
        self._output.setTextCursor(cursor)

    def finish(self):
        self._spinner.setVisible(False)
        from PySide6.QtCore import QDateTime
        elapsed = (QDateTime.currentMSecsSinceEpoch() - self._start_ms) / 1000.0
        if elapsed > 0:
            tps = self._tokens / elapsed
            self._stats_label.setText(f"{self._tokens} tokens · {tps:.1f} t/s")


class ComparisonView(QWidget):
    """Split view running two models on the same input simultaneously."""

    def __init__(self, settings_manager, parent=None):
        super().__init__(parent)
        self._sm = settings_manager
        self._worker_a: InferenceWorker | None = None
        self._worker_b: InferenceWorker | None = None
        self._mm_a: ModelManager | None = None
        self._mm_b: ModelManager | None = None
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # top bar
        top = QHBoxLayout()
        top.addWidget(QLabel("Compare two models side by side:"))
        top.addStretch()
        close_btn = QPushButton("Close")
        close_btn.setFixedWidth(60)
        close_btn.clicked.connect(self.hide)
        top.addWidget(close_btn)
        layout.addLayout(top)

        splitter = QSplitter(Qt.Horizontal)
        self._pane_a = _ModelPane("Model A")
        self._pane_b = _ModelPane("Model B")
        splitter.addWidget(self._pane_a)
        splitter.addWidget(self._pane_b)
        splitter.setSizes([500, 500])
        layout.addWidget(splitter, 1)

        # Input row
        input_frame = QFrame()
        input_frame.setStyleSheet("background: #27272a; border-radius: 6px;")
        input_layout = QHBoxLayout(input_frame)
        input_layout.setContentsMargins(8, 6, 8, 6)
        self._input = QTextEdit()
        self._input.setFixedHeight(60)
        self._input.setPlaceholderText("Type a prompt to send to both models…")
        self._input.setStyleSheet("background: #3f3f46; color: #f4f4f5; border: none;")
        input_layout.addWidget(self._input, 1)
        self._send_btn = QPushButton("Send")
        self._send_btn.setFixedWidth(60)
        self._send_btn.clicked.connect(self._on_send)
        input_layout.addWidget(self._send_btn)
        layout.addWidget(input_frame)

        # VRAM warning
        self._warn_label = QLabel("")
        self._warn_label.setStyleSheet("color: #f59e0b; font-size: 11px;")
        self._warn_label.setVisible(False)
        layout.addWidget(self._warn_label)

    def set_managers(self, mm_a: ModelManager, mm_b: ModelManager):
        """Attach two model managers (may be the same instance with different loaded models)."""
        self._mm_a = mm_a
        self._mm_b = mm_b
        name_a = mm_a.current_path() or "Model A"
        name_b = mm_b.current_path() or "Model B"
        self._pane_a.set_model_name(Path(name_a).name if name_a else "Model A")
        self._pane_b.set_model_name(Path(name_b).name if name_b else "Model B")

    def _on_send(self):
        text = self._input.toPlainText().strip()
        if not text:
            return
        self._send_btn.setEnabled(False)
        messages = [{"role": "user", "content": text}]
        gen = self._sm.get("generation", {})

        if self._mm_a and self._mm_a.is_loaded():
            self._pane_a.start()
            self._worker_a = InferenceWorker(self._mm_a.model, messages, gen)
            self._worker_a.token_ready.connect(self._pane_a.append_token)
            self._worker_a.finished.connect(lambda _: self._pane_a.finish())
            self._worker_a.finished.connect(self._check_both_done)
            self._worker_a.start()

        if self._mm_b and self._mm_b.is_loaded():
            self._pane_b.start()
            self._worker_b = InferenceWorker(self._mm_b.model, messages, gen)
            self._worker_b.token_ready.connect(self._pane_b.append_token)
            self._worker_b.finished.connect(lambda _: self._pane_b.finish())
            self._worker_b.finished.connect(self._check_both_done)
            self._worker_b.start()

        if not (self._mm_a and self._mm_a.is_loaded()) or \
           not (self._mm_b and self._mm_b.is_loaded()):
            self._warn_label.setText(
                "One or both models are not loaded. Load models in Settings first."
            )
            self._warn_label.setVisible(True)
            self._send_btn.setEnabled(True)

    def _check_both_done(self, _=None):
        a_done = not (self._worker_a and self._worker_a.isRunning())
        b_done = not (self._worker_b and self._worker_b.isRunning())
        if a_done and b_done:
            self._send_btn.setEnabled(True)


# resolve Path import used in set_managers
from pathlib import Path  # noqa: E402
