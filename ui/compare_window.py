from __future__ import annotations

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QSplitter,
    QTextEdit, QLineEdit, QPushButton, QLabel, QComboBox,
    QScrollArea, QFrame, QMainWindow
)
from PySide6.QtGui import QFont


class _PaneWorker(QThread):
    token = Signal(str)
    finished = Signal()

    def __init__(self, mm, model_path: str, messages: list[dict], parent=None):
        super().__init__(parent)
        self._mm = mm
        self._model_path = model_path
        self._messages = messages

    def run(self):
        try:
            result = self._mm.complete(self._messages, model_path=self._model_path)
            for char in result:
                self.token.emit(char)
        except Exception as e:
            self.token.emit(f"\n\n[Error: {e}]")
        self.finished.emit()


class _ModelPane(QWidget):
    def __init__(self, model_manager, parent=None):
        super().__init__(parent)
        self._mm = model_manager
        self._worker: _PaneWorker | None = None
        self._messages: list[dict] = []
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        header = QHBoxLayout()
        self._model_combo = QComboBox()
        self._model_combo.setMinimumWidth(180)
        self._status_label = QLabel("Ready")
        self._status_label.setStyleSheet("color:#a1a1aa;font-size:11px")
        header.addWidget(QLabel("Model:"))
        header.addWidget(self._model_combo)
        header.addStretch()
        header.addWidget(self._status_label)
        layout.addLayout(header)

        self._output = QTextEdit()
        self._output.setReadOnly(True)
        self._output.setFont(QFont("Consolas", 11))
        self._output.setStyleSheet(
            "background:#1a1a2e;color:#e2e8f0;border:1px solid #334155;"
            "border-radius:6px;padding:8px"
        )
        layout.addWidget(self._output)

    def populate_models(self, paths: list[str]):
        self._model_combo.clear()
        for p in paths:
            name = p.split("/")[-1].split("\\")[-1]
            self._model_combo.addItem(name, p)

    def run_query(self, messages: list[dict]):
        if self._worker and self._worker.isRunning():
            return
        self._messages = messages
        model_path = self._model_combo.currentData()
        if not model_path:
            self._output.setPlainText("[No model selected]")
            return
        self._output.clear()
        self._status_label.setText("Generating…")
        self._worker = _PaneWorker(self._mm, model_path, messages, self)
        self._worker.token.connect(self._on_token)
        self._worker.finished.connect(self._on_finished)
        self._worker.start()

    def _on_token(self, tok: str):
        cursor = self._output.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertText(tok)
        self._output.setTextCursor(cursor)
        self._output.ensureCursorVisible()

    def _on_finished(self):
        self._status_label.setText("Done")

    def clear(self):
        self._output.clear()
        self._status_label.setText("Ready")


class CompareWindow(QMainWindow):
    def __init__(self, model_manager, available_model_paths: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Compare Models — Nexus")
        self.resize(1100, 680)
        self._mm = model_manager
        self._paths = available_model_paths
        self._setup_ui()

    def _setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        title = QLabel("<b>Model Comparison</b> — same prompt, two models side by side")
        title.setStyleSheet("font-size:13px;color:#94a3b8")
        root.addWidget(title)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self._pane_a = _ModelPane(self._mm)
        self._pane_b = _ModelPane(self._mm)
        splitter.addWidget(self._pane_a)
        splitter.addWidget(self._pane_b)
        splitter.setSizes([500, 500])
        root.addWidget(splitter, 1)

        for pane in (self._pane_a, self._pane_b):
            pane.populate_models(self._paths)

        # input bar
        bar = QHBoxLayout()
        self._input = QLineEdit()
        self._input.setPlaceholderText("Type a prompt and press Enter or click Send…")
        self._input.setMinimumHeight(36)
        self._input.returnPressed.connect(self._send)
        self._send_btn = QPushButton("Send")
        self._send_btn.setFixedHeight(36)
        self._send_btn.clicked.connect(self._send)
        self._clear_btn = QPushButton("Clear")
        self._clear_btn.setFixedHeight(36)
        self._clear_btn.clicked.connect(self._clear)
        bar.addWidget(self._input)
        bar.addWidget(self._send_btn)
        bar.addWidget(self._clear_btn)
        root.addLayout(bar)

    def _send(self):
        text = self._input.text().strip()
        if not text:
            return
        messages = [{"role": "user", "content": text}]
        self._pane_a.run_query(messages)
        self._pane_b.run_query(messages)

    def _clear(self):
        self._input.clear()
        self._pane_a.clear()
        self._pane_b.clear()
