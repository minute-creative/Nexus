"""Code generator panel — UI for the self-development module."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Slot
from PySide6.QtGui import QFont, QSyntaxHighlighter, QTextCharFormat, QColor
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from backend.code_generator import (
    CodeGenWorker,
    save_generated_module,
    validate_generated_code,
)


class _PythonHighlighter(QSyntaxHighlighter):
    """Minimal Python syntax highlighter for the code preview."""

    _KEYWORDS = (
        "class", "def", "return", "if", "elif", "else", "for", "while",
        "import", "from", "as", "try", "except", "finally", "raise", "with",
        "yield", "lambda", "pass", "break", "continue", "and", "or", "not",
        "in", "is", "None", "True", "False", "self",
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rules: list[tuple] = []

        kw_fmt = QTextCharFormat()
        kw_fmt.setForeground(QColor("#c084fc"))
        kw_fmt.setFontWeight(QFont.Weight.Bold)
        for kw in self._KEYWORDS:
            self._rules.append((re.compile(rf"\b{kw}\b"), kw_fmt))

        str_fmt = QTextCharFormat()
        str_fmt.setForeground(QColor("#86efac"))
        self._rules.append((re.compile(r'""".*?"""', re.DOTALL), str_fmt))
        self._rules.append((re.compile(r"'''.*?'''", re.DOTALL), str_fmt))
        self._rules.append((re.compile(r'"[^"\\]*(?:\\.[^"\\]*)*"'), str_fmt))
        self._rules.append((re.compile(r"'[^'\\]*(?:\\.[^'\\]*)*'"), str_fmt))

        comment_fmt = QTextCharFormat()
        comment_fmt.setForeground(QColor("#71717a"))
        self._rules.append((re.compile(r"#[^\n]*"), comment_fmt))

        func_fmt = QTextCharFormat()
        func_fmt.setForeground(QColor("#60a5fa"))
        self._rules.append((re.compile(r"\bdef\s+(\w+)"), func_fmt))
        self._rules.append((re.compile(r"\bclass\s+(\w+)"), func_fmt))

    def highlightBlock(self, text: str):
        for regex, fmt in self._rules:
            for m in regex.finditer(text):
                start = m.start()
                length = m.end() - m.start()
                self.setFormat(start, length, fmt)


class CodeGenPanel(QWidget):
    """Panel where the user describes a module and the loaded model generates it."""

    def __init__(self, model_manager, parent=None):
        super().__init__(parent)
        self._mm = model_manager
        self._worker: CodeGenWorker | None = None
        self._generated_code = ""
        self._token_buffer: list[str] = []
        self._flush_timer = QTimer(self)
        self._flush_timer.setInterval(50)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.timeout.connect(self._flush_tokens)
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        header = QLabel("Nexus Self-Dev")
        header.setStyleSheet("font-size: 16px; font-weight: bold; color: #f4f4f5;")
        layout.addWidget(header)

        sub = QLabel("Generate Nexus modules using the loaded model")
        sub.setStyleSheet("color: #a1a1aa; font-size: 12px;")
        layout.addWidget(sub)

        # Category selector
        cat_row = QHBoxLayout()
        cat_label = QLabel("Category:")
        cat_label.setStyleSheet("color: #d4d4d8;")
        self._category = QComboBox()
        self._category.addItems(["backend", "ui", "tool", "plugin"])
        self._category.setStyleSheet(
            "QComboBox { background: #18181b; color: #f4f4f5; border: 1px solid #27272a; "
            "border-radius: 4px; padding: 4px 8px; }"
        )
        cat_row.addWidget(cat_label)
        cat_row.addWidget(self._category, 1)
        layout.addLayout(cat_row)

        # Filename
        fn_row = QHBoxLayout()
        fn_label = QLabel("Filename:")
        fn_label.setStyleSheet("color: #d4d4d8;")
        self._filename = QPlainTextEdit()
        self._filename.setMaximumHeight(28)
        self._filename.setPlaceholderText("my_module.py")
        self._filename.setStyleSheet(
            "background: #18181b; color: #f4f4f5; border: 1px solid #27272a; "
            "border-radius: 4px; padding: 2px 6px; font-family: 'Cascadia Code', Consolas, monospace;"
        )
        fn_row.addWidget(fn_label)
        fn_row.addWidget(self._filename, 1)
        layout.addLayout(fn_row)

        # Description input
        desc_label = QLabel("Describe what this module should do:")
        desc_label.setStyleSheet("color: #d4d4d8;")
        layout.addWidget(desc_label)

        self._description = QPlainTextEdit()
        self._description.setMaximumHeight(100)
        self._description.setPlaceholderText(
            "e.g. A backend module that monitors system temperature and throttles "
            "inference when the CPU exceeds 85C. Should run on a QThread and emit "
            "signals when throttling starts/stops."
        )
        self._description.setStyleSheet(
            "background: #18181b; color: #f4f4f5; border: 1px solid #27272a; "
            "border-radius: 4px; padding: 6px; font-size: 13px;"
        )
        layout.addWidget(self._description)

        # Buttons
        btn_row = QHBoxLayout()
        self._generate_btn = QPushButton("Generate")
        self._generate_btn.setStyleSheet(
            "QPushButton { background: #2563eb; color: white; border: none; "
            "border-radius: 4px; padding: 6px 16px; font-weight: bold; }"
            "QPushButton:hover { background: #3b82f6; }"
            "QPushButton:disabled { background: #3f3f46; color: #71717a; }"
        )
        self._generate_btn.clicked.connect(self._on_generate)

        self._stop_btn = QPushButton("Stop")
        self._stop_btn.setEnabled(False)
        self._stop_btn.setStyleSheet(
            "QPushButton { background: #dc2626; color: white; border: none; "
            "border-radius: 4px; padding: 6px 16px; }"
            "QPushButton:hover { background: #ef4444; }"
            "QPushButton:disabled { background: #3f3f46; color: #71717a; }"
        )
        self._stop_btn.clicked.connect(self._on_stop)

        self._save_btn = QPushButton("Save to Project")
        self._save_btn.setEnabled(False)
        self._save_btn.setStyleSheet(
            "QPushButton { background: #16a34a; color: white; border: none; "
            "border-radius: 4px; padding: 6px 16px; }"
            "QPushButton:hover { background: #22c55e; }"
            "QPushButton:disabled { background: #3f3f46; color: #71717a; }"
        )
        self._save_btn.clicked.connect(self._on_save)

        btn_row.addWidget(self._generate_btn)
        btn_row.addWidget(self._stop_btn)
        btn_row.addStretch()
        btn_row.addWidget(self._save_btn)
        layout.addLayout(btn_row)

        # Status
        self._status = QLabel("")
        self._status.setStyleSheet("color: #a1a1aa; font-size: 11px;")
        layout.addWidget(self._status)

        # Code preview
        self._preview = QTextEdit()
        self._preview.setReadOnly(False)
        self._preview.setStyleSheet(
            "background: #09090b; color: #e4e4e7; border: 1px solid #27272a; "
            "border-radius: 4px; padding: 8px; "
            "font-family: 'Cascadia Code', Consolas, monospace; font-size: 12px;"
        )
        self._highlighter = _PythonHighlighter(self._preview.document())
        layout.addWidget(self._preview, 1)

        # Validation output
        self._validation = QLabel("")
        self._validation.setWordWrap(True)
        self._validation.setStyleSheet("color: #a1a1aa; font-size: 11px;")
        layout.addWidget(self._validation)

    @Slot()
    def _on_generate(self):
        desc = self._description.toPlainText().strip()
        if not desc:
            self._status.setText("Enter a description first.")
            return
        if not self._mm.is_loaded():
            self._status.setText("Load a model first (Qwen 3B recommended).")
            return

        self._preview.clear()
        self._generated_code = ""
        self._validation.setText("")
        self._generate_btn.setEnabled(False)
        self._stop_btn.setEnabled(True)
        self._save_btn.setEnabled(False)

        self._worker = CodeGenWorker(
            self._mm,
            desc,
            self._category.currentText(),
        )
        self._worker.token_received.connect(self._on_token)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    @Slot()
    def _on_stop(self):
        if self._worker:
            self._worker.stop()
        self._status.setText("Stopped.")
        self._generate_btn.setEnabled(True)
        self._stop_btn.setEnabled(False)

    @Slot(str)
    def _on_token(self, token: str):
        self._token_buffer.append(token)
        if not self._flush_timer.isActive():
            self._flush_timer.start()

    @Slot()
    def _flush_tokens(self):
        if not self._token_buffer:
            return
        text = "".join(self._token_buffer)
        self._token_buffer.clear()
        cursor = self._preview.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertText(text)

    @Slot(str)
    def _on_progress(self, msg: str):
        self._status.setText(msg)

    @Slot(str)
    def _on_finished(self, code: str):
        self._flush_tokens()
        self._generated_code = code
        self._preview.setPlainText(code)
        self._generate_btn.setEnabled(True)
        self._stop_btn.setEnabled(False)
        self._save_btn.setEnabled(True)
        self._status.setText(f"Done — {len(code.splitlines())} lines generated")

        result = validate_generated_code(code)
        if result["issues"]:
            self._validation.setText(
                "Warnings: " + "; ".join(result["issues"][:5])
            )
            self._validation.setStyleSheet("color: #fbbf24; font-size: 11px;")
        else:
            self._validation.setText("All checks passed")
            self._validation.setStyleSheet("color: #4ade80; font-size: 11px;")

    @Slot(str)
    def _on_error(self, msg: str):
        self._status.setText(f"Error: {msg[:200]}")
        self._status.setStyleSheet("color: #f87171; font-size: 11px;")
        self._generate_btn.setEnabled(True)
        self._stop_btn.setEnabled(False)

    @Slot()
    def _on_save(self):
        code = self._preview.toPlainText().strip()
        if not code:
            return
        filename = self._filename.toPlainText().strip() or "generated_module.py"
        category = self._category.currentText()

        result = validate_generated_code(code)
        if not result["valid"]:
            self._status.setText("Cannot save — code has syntax errors. Fix in the editor above.")
            return

        try:
            path = save_generated_module(code, filename, category)
        except FileExistsError:
            self._status.setText(f"File '{filename}' already exists. Rename to avoid overwriting.")
            self._status.setStyleSheet("color: #f87171; font-size: 11px;")
            return
        except ValueError as e:
            self._status.setText(str(e))
            self._status.setStyleSheet("color: #f87171; font-size: 11px;")
            return
        self._status.setText(f"Saved to {path}")
        self._status.setStyleSheet("color: #4ade80; font-size: 11px;")
