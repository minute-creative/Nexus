"""Batch file processor panel."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QPlainTextEdit, QProgressBar, QScrollArea, QFileDialog,
    QFrame, QMessageBox,
)
from PySide6.QtCore import Qt

from backend.batch_runner import BatchWorker, SUPPORTED_EXTENSIONS, _PLACEHOLDER_HELP


class BatchResultItem(QFrame):
    def __init__(self, filename: str, response: str, parent=None):
        super().__init__(parent)
        self.setStyleSheet(
            "QFrame{background:#18181b;border:1px solid #27272a;"
            "border-radius:6px;margin:2px 0}"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(4)
        name_lbl = QLabel(filename)
        name_lbl.setStyleSheet("font-weight:600;color:#a78bfa;font-size:12px")
        layout.addWidget(name_lbl)
        resp = QPlainTextEdit(response)
        resp.setReadOnly(True)
        resp.setMaximumHeight(120)
        resp.setStyleSheet(
            "background:#0d0d0f;border:none;color:#d4d4d8;"
            "font-size:12px;border-radius:4px"
        )
        layout.addWidget(resp)


class BatchPanel(QWidget):
    def __init__(self, model_manager, parent=None):
        super().__init__(parent)
        self._mm = model_manager
        self._files: list[Path] = []
        self._worker = None
        self._results: dict[str, str] = {}
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        layout.addWidget(QLabel("<b style='font-size:16px'>Batch File Processor</b>"))
        desc = QLabel(
            "Process multiple files with a single prompt template. "
            "Drop files or select a folder."
        )
        desc.setWordWrap(True)
        layout.addWidget(desc)

        # File selection
        file_row = QHBoxLayout()
        self._files_label = QLabel("No files selected")
        self._files_label.setStyleSheet("color:#71717a;font-size:12px")
        file_row.addWidget(self._files_label, 1)
        btn_files = QPushButton("Select Files…")
        btn_files.clicked.connect(self._pick_files)
        file_row.addWidget(btn_files)
        btn_folder = QPushButton("Select Folder…")
        btn_folder.clicked.connect(self._pick_folder)
        file_row.addWidget(btn_folder)
        layout.addLayout(file_row)

        # Template
        layout.addWidget(QLabel("Prompt template:"))
        self._template = QPlainTextEdit()
        self._template.setPlaceholderText(_PLACEHOLDER_HELP)
        self._template.setPlainText("Summarise this file in 3 bullet points:\n\n{content}")
        self._template.setMaximumHeight(100)
        layout.addWidget(self._template)

        # Controls
        ctrl_row = QHBoxLayout()
        self._btn_run = QPushButton("▶  Run Batch")
        self._btn_run.setStyleSheet(
            "background:#2563eb;color:#fff;border:none;border-radius:6px;"
            "font-weight:600;padding:0 16px;height:36px"
        )
        self._btn_run.setFixedHeight(36)
        self._btn_run.clicked.connect(self._run)
        ctrl_row.addWidget(self._btn_run)
        self._btn_stop = QPushButton("■  Stop")
        self._btn_stop.setVisible(False)
        self._btn_stop.clicked.connect(self._stop)
        ctrl_row.addWidget(self._btn_stop)
        self._btn_export = QPushButton("Export Results…")
        self._btn_export.setEnabled(False)
        self._btn_export.clicked.connect(self._export)
        ctrl_row.addWidget(self._btn_export)
        ctrl_row.addStretch()
        layout.addLayout(ctrl_row)

        # Progress
        self._progress = QProgressBar()
        self._progress.setFixedHeight(6)
        self._progress.setTextVisible(False)
        self._progress.setStyleSheet(
            "QProgressBar{background:#27272a;border:none;border-radius:3px}"
            "QProgressBar::chunk{background:#2563eb;border-radius:3px}"
        )
        self._progress.setVisible(False)
        layout.addWidget(self._progress)
        self._status = QLabel("")
        self._status.setStyleSheet("font-size:11px;color:#71717a")
        layout.addWidget(self._status)

        # Results scroll
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("border:none")
        self._results_widget = QWidget()
        self._results_layout = QVBoxLayout(self._results_widget)
        self._results_layout.setContentsMargins(0, 0, 0, 0)
        self._results_layout.addStretch()
        scroll.setWidget(self._results_widget)
        layout.addWidget(scroll, 1)

    def _pick_files(self):
        exts = " ".join(f"*{e}" for e in sorted(SUPPORTED_EXTENSIONS))
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Select Files", "",
            f"Text files ({exts});;All files (*)"
        )
        if paths:
            self._files = [Path(p) for p in paths]
            self._files_label.setText(f"{len(self._files)} file(s) selected")

    def _pick_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Folder")
        if folder:
            self._files = [
                p for p in Path(folder).rglob("*")
                if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
            ]
            self._files_label.setText(f"{len(self._files)} files found in folder")

    def _run(self):
        if not self._files:
            QMessageBox.warning(self, "No files", "Select files or a folder first.")
            return
        if not self._mm.is_loaded():
            QMessageBox.warning(self, "No model", "Load a model before running batch.")
            return
        template = self._template.toPlainText().strip()
        if not template:
            QMessageBox.warning(self, "No template", "Enter a prompt template first.")
            return

        # Clear previous results
        while self._results_layout.count() > 1:
            item = self._results_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._results.clear()

        self._progress.setMaximum(len(self._files))
        self._progress.setValue(0)
        self._progress.setVisible(True)
        self._btn_run.setVisible(False)
        self._btn_stop.setVisible(True)
        self._btn_export.setEnabled(False)

        self._worker = BatchWorker(self._mm, self._files, template, parent=self)
        self._worker.progress.connect(self._on_progress)
        self._worker.result_ready.connect(self._on_result)
        self._worker.file_error.connect(self._on_error)
        self._worker.finished.connect(self._on_finished)
        self._worker.start()

    def _stop(self):
        if self._worker:
            self._worker.stop()

    def _on_progress(self, current: int, total: int, filename: str):
        self._progress.setValue(current)
        self._status.setText(f"Processing {filename}… ({current}/{total})")

    def _on_result(self, filename: str, response: str):
        self._results[filename] = response
        item = BatchResultItem(filename, response)
        self._results_layout.insertWidget(self._results_layout.count() - 1, item)

    def _on_error(self, filename: str, error: str):
        self._results[filename] = f"ERROR: {error}"

    def _on_finished(self):
        self._btn_run.setVisible(True)
        self._btn_stop.setVisible(False)
        self._btn_export.setEnabled(bool(self._results))
        self._status.setText(f"Done — {len(self._results)} file(s) processed.")

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Results", "batch_results.md",
            "Markdown (*.md);;Text (*.txt)"
        )
        if not path:
            return
        lines = [f"## {fn}\n\n{resp}\n" for fn, resp in self._results.items()]
        Path(path).write_text("\n---\n\n".join(lines), encoding="utf-8")
        self._status.setText(f"Exported to {path}")
