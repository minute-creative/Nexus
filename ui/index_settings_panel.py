"""Index Settings Panel — manage document index folders and re-index."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class IndexSettingsPanel(QWidget):
    index_started  = Signal(str)   # folder path
    index_cleared  = Signal()

    def __init__(self, indexer, parent=None):
        super().__init__(parent)
        self._indexer = indexer
        self._worker  = None
        self._setup_ui()
        self._refresh_stats()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        # ── Stats ────────────────────────────────────────────────────────────
        stats_group = QGroupBox("Index Stats")
        stats_layout = QHBoxLayout(stats_group)
        self._stats_label = QLabel("Loading…")
        stats_layout.addWidget(self._stats_label)
        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.clicked.connect(self._refresh_stats)
        stats_layout.addWidget(self._refresh_btn)
        layout.addWidget(stats_group)

        # ── Folders ──────────────────────────────────────────────────────────
        folders_group = QGroupBox("Indexed Folders")
        folders_layout = QVBoxLayout(folders_group)
        self._folders = QListWidget()
        self._folders.setMaximumHeight(130)
        folders_layout.addWidget(self._folders)
        btn_row = QHBoxLayout()
        self._add_btn = QPushButton("Add Folder…")
        self._add_btn.clicked.connect(self._add_folder)
        self._remove_btn = QPushButton("Remove Selected")
        self._remove_btn.clicked.connect(self._remove_folder)
        btn_row.addWidget(self._add_btn)
        btn_row.addWidget(self._remove_btn)
        folders_layout.addLayout(btn_row)
        layout.addWidget(folders_group)

        # ── Indexing ─────────────────────────────────────────────────────────
        index_group = QGroupBox("Index Actions")
        index_layout = QVBoxLayout(index_group)
        self._progress = QProgressBar()
        self._progress.setVisible(False)
        self._progress_label = QLabel("")
        self._progress_label.setVisible(False)
        index_layout.addWidget(self._progress)
        index_layout.addWidget(self._progress_label)
        action_row = QHBoxLayout()
        self._index_btn = QPushButton("Re-index All")
        self._index_btn.clicked.connect(self._start_index)
        self._stop_btn = QPushButton("Stop")
        self._stop_btn.setEnabled(False)
        self._stop_btn.clicked.connect(self._stop_index)
        clear_btn = QPushButton("Clear Index")
        clear_btn.clicked.connect(self._clear_index)
        action_row.addWidget(self._index_btn)
        action_row.addWidget(self._stop_btn)
        action_row.addWidget(clear_btn)
        index_layout.addLayout(action_row)
        layout.addWidget(index_group)

        layout.addStretch()

    def _refresh_stats(self):
        stats = self._indexer.stats()
        self._stats_label.setText(
            f"{stats['documents']} documents  •  "
            f"{stats['chunks']} chunks  •  "
            f"{stats['indexed_files']} files"
        )

    def _add_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Add Folder to Index")
        if folder:
            self._folders.addItem(folder)

    def _remove_folder(self):
        row = self._folders.currentRow()
        if row >= 0:
            self._folders.takeItem(row)

    def _start_index(self):
        folders = [
            self._folders.item(i).text()
            for i in range(self._folders.count())
        ]
        if not folders:
            QMessageBox.information(self, "Index", "Add at least one folder first.")
            return
        # Index the first folder (extend for multiple as needed)
        folder = Path(folders[0])
        self.index_started.emit(str(folder))
        self._run_index_worker(folder)

    def _run_index_worker(self, folder: Path):
        try:
            from backend.document_indexer import IndexWorker
            self._worker = IndexWorker(self._indexer, folder, self)
            self._worker.progress.connect(self._on_progress)
            self._worker.finished.connect(self._on_finished)
            self._worker.error.connect(self._on_error)
            self._worker.start()
            self._progress.setVisible(True)
            self._progress_label.setVisible(True)
            self._progress.setValue(0)
            self._index_btn.setEnabled(False)
            self._stop_btn.setEnabled(True)
        except Exception as e:
            QMessageBox.critical(self, "Index Error", str(e))

    def _stop_index(self):
        if self._worker:
            self._worker.stop()

    def _clear_index(self):
        reply = QMessageBox.question(
            self, "Clear Index",
            "Delete all indexed data? This cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._indexer.clear_index()
            self._refresh_stats()
            self.index_cleared.emit()

    def _on_progress(self, current: int, total: int, name: str):
        if total > 0:
            self._progress.setMaximum(total)
            self._progress.setValue(current)
        self._progress_label.setText(f"Indexing: {name}")

    def _on_finished(self, stats: dict):
        self._progress.setVisible(False)
        self._progress_label.setVisible(False)
        self._index_btn.setEnabled(True)
        self._stop_btn.setEnabled(False)
        self._refresh_stats()
        QMessageBox.information(
            self, "Index Complete",
            f"Added {stats['added']} files, skipped {stats['skipped']}, "
            f"failed {stats['failed']}."
        )

    def _on_error(self, msg: str):
        self._progress.setVisible(False)
        self._progress_label.setVisible(False)
        self._index_btn.setEnabled(True)
        self._stop_btn.setEnabled(False)
        QMessageBox.critical(self, "Index Error", msg)
